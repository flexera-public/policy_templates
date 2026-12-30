# frozen_string_literal: true
# encoding: UTF-8
# Parses validated policy templates to extract credential permissions from their READMEs,
# then generates JSON, YAML, CSV, and PDF permission documents in data/policy_permissions_list/.

require 'json'
require 'fileutils'
require 'yaml'
require 'csv'
require 'base64'
require 'open3'
require 'tmpdir'

# Locates a Chromium-based browser used to render HTML to PDF.
# Set the CHROME_BIN environment variable to override auto-detection.
def find_chrome
  candidates = [ENV['CHROME_BIN']].compact.reject(&:empty?)
  candidates += %w[google-chrome google-chrome-stable chromium chromium-browser chrome]

  candidates.each do |candidate|
    if candidate.include?('/')
      return candidate if File.executable?(candidate)
    else
      ENV['PATH'].to_s.split(File::PATH_SEPARATOR).each do |dir|
        path = File.join(dir, candidate)
        return path if File.file?(path) && File.executable?(path)
      end
    end
  end

  abort "ERROR: No Chromium-based browser found. Install Chromium or Google Chrome, or set CHROME_BIN to its path."
end

# Renders an HTML string to a PDF file using headless Chromium
def html_to_pdf(html, pdf_path)
  chrome = find_chrome

  Dir.mktmpdir('policy_permissions_pdf') do |tmp_dir|
    html_path = File.join(tmp_dir, 'document.html')
    File.write(html_path, html)

    output, status = Open3.capture2e(
      chrome,
      '--headless',
      '--disable-gpu',
      '--no-sandbox', # Required when running as root or inside containers such as CI runners
      '--disable-dev-shm-usage',
      '--no-pdf-header-footer',
      "--user-data-dir=#{File.join(tmp_dir, 'profile')}",
      "--print-to-pdf=#{File.expand_path(pdf_path)}",
      "file://#{html_path}"
    )

    unless status.success? && File.exist?(pdf_path)
      abort "ERROR: Failed to generate #{pdf_path} with #{chrome}:\n#{output}"
    end
  end
end

# Display names for credential providers, used in the PDF and CSV documents
PROVIDER_NAMES = {
  "aws" => "AWS",
  "azure_rm" => "Azure Resource Manager",
  "azure_storage" => "Azure Storage",
  "azure_ea_china" => "Azure China Enterprise Agreement",
  "azure_graph" => "Microsoft Graph",
  "gce" => "Google Cloud",
  "flexera" => "Flexera",
  "turbonomic" => "Turbonomic",
  "github" => "GitHub",
  "servicenow" => "ServiceNow",
  "okta" => "Okta"
}.freeze

READ_ONLY_BADGE = "<i><span style=\"color:green;font-size:65%;\">Read Only</span></i>"
WRITE_BADGE = "<i><span style=\"color:red;font-size:65%;\">Write</span></i>"

# Code for generating the HTML list of permissions of one kind (Required/Optional) for a provider
def permission_list_html(provider_name, kind, permissions)
  return "" if permissions.empty?

  html = +"<p><b>#{provider_name} #{kind} Permissions:</b><br>"

  permissions.sort_by { |v| v["name"] }.each do |permission|
    html << "#{permission["name"]}  #{permission["read_only"] ? READ_ONLY_BADGE : WRITE_BADGE}<br>"
  end

  html
end

# Code for generating HTML for a PDF
def generate_pdf_html(values)
  html_content = +""

  values.sort_by { |v| v["name"] }.each do |value|
    next unless value[:providers]

    html_content << "<h3>#{value["name"]} <span style=\"font-size:70%;font-weight:normal;\">#{value["version"]}</span></h3>"

    value[:providers].sort_by { |v| v[:name] }.each do |provider|
      # Oracle is intentionally absent from the PDF provider names, so its headings have no provider prefix
      provider_name = PROVIDER_NAMES.fetch(provider[:name], "")
      required, not_required = provider[:permissions].partition { |p| p["required"] }

      html_content << permission_list_html(provider_name, "Required", required)
      html_content << permission_list_html(provider_name, "Optional", not_required)
    end

    html_content << "<hr>"
  end

  return html_content
end

# Code for generating a PDF
def generate_pdf(data, cloud_provider, filename, permissions_list_dir, logo_svg)
  template_type = ""
  template_type = cloud_provider + " " if cloud_provider != "Master"

  html_header = <<~EOS
<html>
  <head>
    <meta charset='utf-8'>
    <title>Flexera Cloud Cost Optimization - #{cloud_provider} Policy Permissions List</title>
    <style>
      @page {
        margin: 0.6in;
      }
      body {
        font-family: Arial, 'Liberation Sans', Helvetica, sans-serif;
        font-size: 14px;
        -webkit-print-color-adjust: exact;
        print-color-adjust: exact;
      }
      h1 {
        font-size: 24px;
      }
      h3 {
        break-after: avoid;
      }
    </style>
  </head>
  <body>
    <center><img src="data:image/svg+xml;base64,#{logo_svg}" width="50%"></center>
    <h1><center>Policy Catalog #{cloud_provider} Permissions List</center></h1>
    <p>This document contains a list of cloud provider permissions required by each #{template_type}policy template in the Flexera Cloud Cost Optimization Policy Catalog.<br>
    <ul>
      <li>Required permissions may change as policy templates in the catalog are updated. An up-to-date version of this PDF file is <a href="https://raw.githubusercontent.com/flexera-public/policy_templates/refs/heads/master/data/policy_permissions_list/#{filename}.pdf">available in the Flexera Policy Template Github Repository</a>.</li>
      <li><i>Required</i> permissions are required for the policy template in question to work correctly; <i>optional</i> permissions enable additional functionality.</li>
      <li>Permissions with a green #{READ_ONLY_BADGE} label are read-only, while those with a red #{WRITE_BADGE} label can potentially make changes to your cloud environment.</li>
    </ul>
    <hr>
EOS

  html_footer = <<~EOS
  </body>
</html>
EOS

  html_to_pdf(html_header + generate_pdf_html(data) + html_footer, "#{permissions_list_dir}/#{filename}.pdf")
end

class Readme
  attr_accessor :path, :credentials

  def initialize(path, credentials: [])
    @path = path
    @credentials = credentials
  end
end

class PolicyTemplate
  attr_accessor :name, :path, :version

  def initialize(name, path, version)
    @name = name
    @path = path
    @version = version
  end
end

# README credential section headings, in lookup order, and the provider each one maps to
CREDENTIAL_SECTIONS = {
  "[**AWS Credentials**]" => "aws",
  "[**AWS Credential**]" => "aws",
  "[**Azure Resource Manager Credential**]" => "azure_rm",
  "[**Azure Storage Credential**]" => "azure_storage",
  "[**Azure China Enterprise Agreement Credential**]" => "azure_ea_china",
  "[**Microsoft Graph Credential**]" => "azure_graph",
  "[**Google Cloud Credential**]" => "gce",
  "[**Oracle Credential**]" => "oracle",
  "[**Flexera Credential**]" => "flexera",
  "[**Turbonomic Credential**]" => "turbonomic",
  "[**GitHub Credential**]" => "github",
  "[**ServiceNow Credential**]" => "servicenow",
  "[**Okta Credential**]" => "okta"
}.freeze

# Footnote markers (as they appear at the start of a README line) mapped to the symbol used after a permission
NOTE_MARKERS = {
  "\\*" => "*",
  "\u2020" => "\u2020",
  "\u2021" => "\u2021",
  "\u00a7" => "\u00a7",
  "\u2016" => "\u2016",
  "\u00b6" => "\u00b6"
}.freeze

PERMISSION_PATTERN = /-\s*`([^`]+)`([\*†‡§‖¶]*)/
WRITE_PERMISSION_PATTERN = /write|create|delete|start|stop|modify|update|change/i

# Process README files
def extract_permissions_from_readme(readme_content)
  policy_credentials = []

  # Identify Sections to look for Permissions, Roles, APIs
  CREDENTIAL_SECTIONS.each do |section, provider|
    # If the Credential Section exists...
    if section_start = readme_content.index(section)
      # Extract the lines of this section, which ends at the next heading or credential entry
      section_lines = readme_content[section_start..-1].each_line.take_while do |line|
        stripped = line.strip
        !(stripped.start_with?("##", "###", "- [**") && !stripped.start_with?(section))
      end

      # Find the lines starting with a footnote marker to get any specific notes around permissions from the README
      list_of_notes = []

      section_lines.each do |line|
        stripped = line.strip
        marker, symbol = NOTE_MARKERS.find { |m, _| stripped.start_with?(m) }
        next unless marker

        list_of_notes << { symbol: symbol, detail: stripped.sub(/\A#{Regexp.escape(marker)}\s*/, '') }
      end

      # For each line within the Section get the list of permissions and roles and push to 'policy_credentials' object
      credentials_section = ""

      section_lines.each do |line|
        stripped = line.strip

        if stripped == "- Roles" || stripped == "- Role"
          credentials_section = "roles"
        elsif stripped == "- Permissions" || stripped == "Permission"
          credentials_section = "permissions"
        else
          line.scan(PERMISSION_PATTERN) do |permission, trailing_symbols|
            read_only_permission = true
            required = true

            # Gather all notes for trailing symbols, in order
            notes_for_symbols = trailing_symbols.chars.map { |sym| list_of_notes.find { |note| note[:symbol] == sym } }.compact

            # If there are any notes, process them in order (first note with detail wins for required/read_only logic)
            description = nil
            notes_for_symbols.each do |note|
              next if note[:detail].strip.empty?

              description = note[:detail]
              required = false

              read_only_permission = false if note[:detail].include?("taking action")

              if note[:detail].include?("These permissions enable taking actions against cloud resources.") ||
                 note[:detail].include?("does not support more granular permissions")
                required = true
              end

              # Only use the first note with a detail for required/read_only logic
              break
            end

            # Failsafe to ensure that write permissions are not marked as read-only due to README errors
            read_only_permission = false if permission.match?(WRITE_PERMISSION_PATTERN)

            # Roles are stored under :role; everything else is stored under :permission
            entry = { (credentials_section == "roles" ? :role : :permission) => permission, provider: provider, read_only: read_only_permission, required: required }
            entry[:description] = description if description
            policy_credentials << entry
          end
        end
      end
    end
  end

  policy_credentials
end

if $PROGRAM_NAME == __FILE__
  # List of Policy Templates
  # Open YAML and parse validated_policy_templates[] array
  pt_files_yaml = YAML.load_file("./tools/policy_master_permission_generation/validated_policy_templates.yaml")
  pt_files = pt_files_yaml["validated_policy_templates"]

  readme_files = []

  pt_files.each do |pt|
    # Get the README file for each Policy Template
    readme_files += Dir.glob("#{File.dirname(pt)}/[Rr][Ee][Aa][Dd][Mm][Ee]*")
  end

  # Initialize arrays to store README array of objects and Policy Template array of objects
  policy_templates = []
  readmes = []

  # Process Policy Template files
  pt_files.each do |file|
    pt_content = File.read(file)
    pt_name = pt_content.match(/name "([^"]+)"/)&.captures&.first

    pt_version_match = pt_content.match(/version:\s*\"([^\"]+)\"/)
    pt_version = pt_version_match[1] if pt_version_match

    policy_templates << PolicyTemplate.new(pt_name, file, pt_version) if pt_name
  end

  readme_files.each do |path|
    begin
      # Force UTF-8 so READMEs with unexpected encodings do not break parsing
      readme_content = File.read(path).force_encoding('utf-8')
      policy_credentials = extract_permissions_from_readme(readme_content)

      readmes << Readme.new(path, credentials: policy_credentials)
    rescue => e
      puts "Error processing file: #{path}"
      puts e.message
    end
  end

  # Create JSON structure for Master Policy Permissions Document
  master_policy_permissions_doc = {}
  values = []

  # Policy Templates keyed by directory, so READMEs can be matched to them by path
  templates_by_dir = {}
  policy_templates.each { |template| templates_by_dir[File.dirname(template.path)] ||= template }

  readmes.each do |readme|
    # Match READMEs with Policy Templates based on paths
    matching_template = templates_by_dir[readme.path.gsub("/README.md", "")]

    if matching_template
      policy_template_details = {
        "id" => matching_template.path,
        "name" => matching_template.name,
        "version" => matching_template.version
      }

      if readme.credentials
        cred_providers = readme.credentials.group_by { |cred| cred[:provider] }.map do |provider_name, cred_values|
          provider = { name: provider_name }
          cred_permissions = []
          cred_roles = []

          cred_values.each do |credential|
            item_name = credential[:permission] || credential[:role]
            next unless item_name

            item = {
              "name" => item_name,
              "read_only" => credential[:read_only],
              "required" => credential[:required]
            }

            item["description"] = credential[:description] if credential[:description]

            (credential[:permission] ? cred_permissions : cred_roles).push(item)
          end

          provider[:permissions] = cred_permissions if cred_permissions.any?
          provider[:roles] = cred_roles if cred_roles.any?
          provider
        end

        policy_template_details[:providers] = cred_providers if cred_providers.any?
      end

      # Push each policy template permission details to the 'values' array
      values.push(policy_template_details)
    end
  end

  # Sort values by id
  # Opted for id over name, because sometimes the name of a PT does change but the filename (id) very rarely changes
  values.sort_by! { |value| value["id"] }

  master_policy_permissions_doc[:values] = values
  puts values

  json_output = JSON.pretty_generate(master_policy_permissions_doc)

  # Read existing JSON file to determine if we need to update assets.
  # Exit the script if we do not need to generate new assets.
  # Needed because the PDFs will always be "different" even if permissions have not changed.
  existing_json_path = "./data/policy_permissions_list/master_policy_permissions_list.json"

  if File.exist?(existing_json_path) && File.read(existing_json_path) == json_output
    puts "\nNo changes detected in policy permissions. Files not generated."
    exit
  end

  # Create '.data/policy_permissions_list' directory
  # permissions_list_dir = "./dist"
  permissions_list_dir = "./data/policy_permissions_list"
  FileUtils.mkdir_p(permissions_list_dir)

  # Create JSON document in '.data/policy_permissions_list' directory
  File.write("#{permissions_list_dir}/master_policy_permissions_list.json", json_output)

  # Create YAML document in '.data/policy_permissions_list' directory
  File.write("#{permissions_list_dir}/master_policy_permissions_list.yaml", master_policy_permissions_doc.to_yaml)

  # Create CSV document in '.data/policy_permissions_list' directory
  csv_provider_names = PROVIDER_NAMES.merge("oracle" => "Oracle Cloud")

  CSV.open("#{permissions_list_dir}/master_policy_permissions_list.csv", "w") do |f|
    # Write CSV headers
    f << [ "Name", "Version", "Provider", "Permission/Role", "Required", "Read Only" ]

    # Write CSV rows
    values.sort_by { |v| v["name"] }.each do |value|
      next unless value[:providers]

      # Iterate through each provider and permission to create rows
      value[:providers].each do |provider|
        provider_name = csv_provider_names.fetch(provider[:name], "")

        provider[:permissions].each do |permission|
          f << [value["name"], value["version"], provider_name, permission["name"], permission["required"], permission["read_only"]]
        end
      end
    end
  end

  # Create PDF documents in '.data/policy_permissions_list' directory
  logo_svg = Base64.strict_encode64(File.read('tools/policy_master_permission_generation/flexera_logo.svg'))

  aws_values = values.select { |v| v["name"].include?("AWS") || v["name"].include?("Amazon") }
  azure_values = values.select { |v| v["name"].include?("Azure") || v["name"].include?("AKS") || v["name"].include?("Microsoft") }
  google_values = values.select { |v| v["name"].include?("Google") || v["name"].include?("GCP") || v["name"].include?("GCE") }
  oracle_values = values.select { |v| v["name"].include?("Oracle") || v["name"].include?("OCI") }

  generate_pdf(values, "Master", "master_policy_permissions_list", permissions_list_dir, logo_svg)
  generate_pdf(aws_values, "AWS", "master_policy_permissions_list_aws", permissions_list_dir, logo_svg)
  generate_pdf(azure_values, "Azure", "master_policy_permissions_list_azure", permissions_list_dir, logo_svg)
  generate_pdf(google_values, "Google", "master_policy_permissions_list_google", permissions_list_dir, logo_svg)
  generate_pdf(oracle_values, "Oracle", "master_policy_permissions_list_oracle", permissions_list_dir, logo_svg)
end
