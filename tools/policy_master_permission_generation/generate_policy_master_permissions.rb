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

# Code for generating HTML for a PDF
def generate_pdf_html(values)
  html_content = +""

  values.sort_by { |v| v["name"] }.each do |value|
    next unless value[:providers]

    html_content << "<h3>#{value["name"]} <span style=\"font-size:70%;font-weight:normal;\">#{value["version"]}</span></h3>"

    value[:providers].sort_by { |v| v[:name] }.each do |provider|
      provider_name = ""

      case provider[:name]
      when "aws"
        provider_name = "AWS"
      when "azure_rm"
        provider_name = "Azure Resource Manager"
      when "azure_storage"
        provider_name = "Azure Storage"
      when "azure_ea_china"
        provider_name = "Azure China Enterprise Agreement"
      when "azure_graph"
        provider_name = "Microsoft Graph"
      when "gce"
        provider_name = "Google Cloud"
      when "flexera"
        provider_name = "Flexera"
      when "turbonomic"
        provider_name = "Turbonomic"
      when "github"
        provider_name = "GitHub"
      when "servicenow"
        provider_name = "ServiceNow"
      when "okta"
        provider_name = "Okta"
      end

      required = provider[:permissions].select { |p| p["required"] }
      not_required = provider[:permissions].select { |p| !p["required"] }

      if required.length > 0
        html_content << "<p><b>#{provider_name} Required Permissions:</b><br>"

        required.sort_by { |v| v["name"] }.each do |permission|
          read_only = permission["read_only"] ? "<i><span style=\"color:green;font-size:65%;\">Read Only</span></i>" : "<i><span style=\"color:red;font-size:65%;\">Write</span></i>"
          html_content << "#{permission["name"]}  #{read_only}<br>"
        end
      end

      if not_required.length > 0
        html_content << "<p><b>#{provider_name} Optional Permissions:</b><br>"

        not_required.sort_by { |v| v["name"] }.each do |permission|
          read_only = permission["read_only"] ? "<i><span style=\"color:green;font-size:65%;\">Read Only</span></i>" : "<i><span style=\"color:red;font-size:65%;\">Write</span></i>"
          html_content << "#{permission["name"]}  #{read_only}<br>"
        end
      end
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
      <li>Permissions with a green <i><span style="color:green;font-size:65%;">Read Only</span></i> label are read-only, while those with a red <i><span style="color:red;font-size:65%;">Write</span></i> label can potentially make changes to your cloud environment.</li>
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

# Process README files
def extract_permissions_from_readme(readme_content)
  policy_credentials = []

  # Identify Sections to look for Permissions, Roles, APIs
  sections = [
    "[**AWS Credentials**]",
    "[**AWS Credential**]",
    "[**Azure Resource Manager Credential**]",
    "[**Azure Storage Credential**]",
    "[**Azure China Enterprise Agreement Credential**]",
    "[**Microsoft Graph Credential**]",
    "[**Google Cloud Credential**]",
    "[**Oracle Credential**]",
    "[**Flexera Credential**]",
    "[**Turbonomic Credential**]",
    "[**GitHub Credential**]",
    "[**ServiceNow Credential**]",
    "[**Okta Credential**]"
  ]

  sections.each do |section|
    case section
    when "[**AWS Credentials**]", "[**AWS Credential**]"
      provider = "aws"
    when "[**Azure Resource Manager Credential**]"
      provider = "azure_rm"
    when "[**Azure Storage Credential**]"
      provider = "azure_storage"
    when "[**Azure China Enterprise Agreement Credential**]"
      provider = "azure_ea_china"
    when "[**Microsoft Graph Credential**]"
      provider = "azure_graph"
    when "[**Google Cloud Credential**]"
      provider = "gce"
    when "[**Oracle Credential**]"
      provider = "oracle"
    when "[**Flexera Credential**]"
      provider = "flexera"
    when "[**Turbonomic Credential**]"
      provider = "turbonomic"
    when "[**GitHub Credential**]"
      provider = "github"
    when "[**ServiceNow Credential**]"
      provider = "servicenow"
    when "[**Okta Credential**]"
      provider = "okta"
    end

    # If the Credential Section exists...
    if section_start = readme_content.index(section)
      # Extract the text from this section
      section_text = readme_content[section_start..-1]

      # Find the line starting with '/*', '†', '‡', '§', '‖' or '¶' to get any specific notes around permissions from the README
      list_of_notes = []

      section_text.each_line do |line|
        break if line.strip.start_with?( "##", "###", "- [**") && !line.strip.start_with?(section)

        if line.strip.start_with?("\\*")
          asterisk_note = line.strip.sub(/^\\\*\s*/, '')
          list_of_notes << { symbol: "*", detail: asterisk_note }
        elsif line.strip.start_with?("\u2020")
          dagger_note = line.strip.sub(/^\†\s*/, '')
          list_of_notes << { symbol: "†", detail: dagger_note }
        elsif line.strip.start_with?("\u2021")
          cross_dagger_note = line.strip.sub(/^\‡\s*/, '')
          list_of_notes << { symbol: "‡", detail: cross_dagger_note }
        elsif line.strip.start_with?("\u00a7")
          section_note = line.strip.sub(/^\§\s*/, '')
          list_of_notes << { symbol: "§", detail: section_note }
        elsif line.strip.start_with?("\u2016")
          vertical_bar_note = line.strip.sub(/^\‖\s*/, '')
          list_of_notes << { symbol: "‖", detail: vertical_bar_note }
        elsif line.strip.start_with?("\u00b6")
          pilcrow_note = line.strip.sub(/^\¶\s*/, '')
          list_of_notes << { symbol: "¶", detail: pilcrow_note }
        end
      end

      # For each line within the Section get the list of permissions and roles and push to 'policy_credentials' object
      credentials_section = ""

      section_text.each_line do |line|
        break if line.strip.start_with?( "##", "###", "- [**") && !line.strip.start_with?(section)

        if line.strip == "- Roles" || line.strip == "- Role"
          credentials_section = "roles"
        elsif line.strip == "- Permissions" || line.strip == "Permission"
          credentials_section = "permissions"
        else
          line.scan(/-\s*`([^`]+)`([\*†‡§‖¶]*)/) do |match|
            permission = match[0]
            trailing_symbols = match[1]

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

              if note[:detail].include?("taking action")
                read_only_permission = false
              end

              if note[:detail].include?("These permissions enable taking actions against cloud resources.")
                required = true
              end

              if note[:detail].include?("does not support more granular permissions")
                required = true
              end

              # Only use the first note with a detail for required/read_only logic
              break
            end

            # Failsafe to ensure that write permissions are not marked as read-only due to README errors
            if permission.downcase().include?("write") || permission.downcase().include?("create") || permission.downcase().include?("delete") || permission.downcase().include?("start") || permission.downcase().include?("stop") || permission.downcase().include?("modify") || permission.downcase().include?("update") || permission.downcase().include?("change")
              read_only_permission = false
            end

            if credentials_section == "roles"
              entry = { role: permission, provider: provider, read_only: read_only_permission, required: required }
              entry[:description] = description if description
              policy_credentials << entry
            elsif credentials_section == "permissions"
              entry = { permission: permission, provider: provider, read_only: read_only_permission, required: required }
              entry[:description] = description if description
              policy_credentials << entry
            else
              entry = { permission: permission, provider: provider, read_only: read_only_permission, required: required }
              entry[:description] = description if description
              policy_credentials << entry
            end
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
      readme_content = File.read(path)
      # ignore non-UTF-8 characters in readmes
      # readme_content.force_encoding('ISO-8859-1')
      readme_content.force_encoding('utf-8')
      readme_content.encode('utf-8', replace: nil)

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

  readmes.each do |readme|
    # Match READMEs with Policy Templates based on paths
    matching_template = policy_templates.find { |template| readme.path.gsub("/README.md", "") == File.dirname(template.path) }

    if matching_template
      policy_template_details = {
        "id" => matching_template.path,
        "name" => matching_template.name,
        "version" => matching_template.version
      }

      if readme.credentials
        cred_providers = []

        readme.credentials.each do |cred|
          cred_providers.push({ name: cred[:provider] })
        end

        cred_providers = cred_providers.uniq

        cred_providers.each do |provider|
          cred_values = readme.credentials.select { |cred| cred[:provider] == provider[:name] }

          cred_permissions = []
          cred_roles = []
          cred_apis = []

          cred_values.each do |credential|
            if credential[:permission]

              permission_list = {
                "name" => credential[:permission],
                "read_only" => credential[:read_only],
                "required" => credential[:required]
              }

              permission_list["description"] = credential[:description] if credential[:description]

              cred_permissions.push(permission_list)
            elsif credential[:role]
              role_list = {
                "name" => credential[:role],
                "read_only" => credential[:read_only],
                "required" => credential[:required]
              }

              role_list["description"] = credential[:description] if credential[:description]

              cred_roles.push(role_list)
            end
          end

          provider[:permissions] = cred_permissions if cred_permissions.any?
          provider[:roles] = cred_roles if cred_roles.any?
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

  # Read existing JSON file to determine if we need to update assets.
  # Exit the script if we do not need to generate new assets.
  # Needed because the PDFs will always be "different" even if permissions have not changed.
  existing_json_path = "./data/policy_permissions_list/master_policy_permissions_list.json"

  if File.exist?(existing_json_path)
    existing_json = File.read(existing_json_path)

    if existing_json == JSON.pretty_generate(master_policy_permissions_doc)
      puts "\nNo changes detected in policy permissions. Files not generated."
      exit
    end
  end

  # Create '.data/policy_permissions_list' directory
  # permissions_list_dir = "./dist"
  permissions_list_dir = "./data/policy_permissions_list"
  FileUtils.mkdir_p(permissions_list_dir) unless Dir.exist?(permissions_list_dir)

  # Create JSON document in '.data/policy_permissions_list' directory
  File.open("#{permissions_list_dir}/master_policy_permissions_list.json", "w") do |f|
    f.write(JSON.pretty_generate(master_policy_permissions_doc))
  end

  # Create YAML document in '.data/policy_permissions_list' directory
  File.open("#{permissions_list_dir}/master_policy_permissions_list.yaml", "w") do |f|
    # Write YAML document
    f.write(master_policy_permissions_doc.to_yaml)
  end

  # Create CSV document in '.data/policy_permissions_list' directory
  CSV.open("#{permissions_list_dir}/master_policy_permissions_list.csv", "w") do |f|
    # Write CSV headers
    f << [ "Name", "Version", "Provider", "Permission/Role", "Required", "Read Only" ]

    # Write CSV rows
    values.sort_by { |v| v["name"] }.each do |value|
      next unless value[:providers]

      # Iterate through each provider and permission to create rows
      value[:providers].each do |provider|
        provider_name = ""

        case provider[:name]
        when "aws"
          provider_name = "AWS"
        when "azure_rm"
          provider_name = "Azure Resource Manager"
        when "azure_storage"
          provider_name = "Azure Storage"
        when "azure_ea_china"
          provider_name = "Azure China Enterprise Agreement"
        when "azure_graph"
          provider_name = "Microsoft Graph"
        when "gce"
          provider_name = "Google Cloud"
        when "oracle"
          provider_name = "Oracle Cloud"
        when "flexera"
          provider_name = "Flexera"
        when "turbonomic"
          provider_name = "Turbonomic"
        when "github"
          provider_name = "GitHub"
        when "servicenow"
          provider_name = "ServiceNow"
        when "okta"
          provider_name = "Okta"
        end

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
