# DangerFile Policy Tests
# See ./Dangerfile for more details

###############################################################################
# Methods: Policy
###############################################################################

### Missing Policy-specific Github PR labels
# Verify that the pull request has appropriate labels for the policy template
def policy_missing_github_labels?(github, file, file_parsed, file_metadata, is_new_file = true)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether PR is labelled appropriately for Policy Template..."

  fail_message = ""

  published = true
  published = false if file_parsed.parsed_info && file_parsed.parsed_info[:publish] && file_parsed.parsed_info[:publish].downcase == "false"

  if !github.pr_labels.include?("NEW POLICY TEMPLATE") && !file_metadata && published && is_new_file
    fail_message += "[[Info](https://github.com/flexera-public/policy_templates/blob/master/CONTRIBUTING.md#4-make-a-pull-request)] Policy Template is new but Pull Request is missing `NEW POLICY TEMPLATE` label. Please add this label to the Pull Request.\n\n"
  elsif file_parsed.parsed_info && file_parsed.parsed_info[:version] && file_metadata && file_metadata["version"]
    major_version = file_parsed.parsed_info[:version].split('.')[0]
    minor_version = file_parsed.parsed_info[:version].split('.')[0] + "." + file_parsed.parsed_info[:version].split('.')[1]

    current_major_version = file_metadata["version"].split('.')[0]
    current_minor_version = file_metadata["version"].split('.')[0] + "." + file_metadata["version"].split('.')[1]

    if major_version != current_major_version
      fail_message += "[[Info](https://github.com/flexera-public/policy_templates/blob/master/CONTRIBUTING.md#4-make-a-pull-request)] Policy Template has changed major versions but Pull Request is missing `MAJOR UPDATE` label. Please add this label to the Pull Request.\n\n" if !github.pr_labels.include?("MAJOR UPDATE")
    elsif minor_version != current_minor_version
      fail_message += "[[Info](https://github.com/flexera-public/policy_templates/blob/master/CONTRIBUTING.md#4-make-a-pull-request)] Policy Template has changed minor versions but Pull Request is missing `MINOR UPDATE` label. Please add this label to the Pull Request.\n\n" if !github.pr_labels.include?("MINOR UPDATE")
    end
  end

  if !published && !github.pr_labels.include?("UNPUBLISHED")
    fail_message += "[[Info](https://github.com/flexera-public/policy_templates/blob/master/CONTRIBUTING.md#4-make-a-pull-request)] Policy Template is unpublished but Pull Request is missing `UNPUBLISHED` label. Please add this label to the Pull Request.\n\n"
  end

  fail_message.empty? ? false : fail_message.strip
end

### Deprecated test
# Utility method. Returns true if policy template is deprecated and false if it isn't
def policy_deprecated?(file, file_parsed)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file is deprecated..."
  info = file_parsed.parsed_info
  info && !info[:deprecated].nil? && info[:deprecated].downcase == "true"
end

### Missing Info Block test
# Returns false if an info() block exists in the policy template
def policy_missing_info_block?(file, file_parsed)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file has required info() block..."
  return "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#metadata)] Policy Template file is missing the required info() block. Please add this block to the policy template and include `version` metadata at minimum." if file_parsed.parsed_info.nil?
  false
end

### Missing Deprecated Info Flag test
# Returns true if policy template is described as deprecated in short_description
# but lacks deprecated field in info() block
def policy_missing_deprecated_field?(file, file_parsed)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file is deprecated but lacks appropriate setting in info() block..."

  info = file_parsed.parsed_info
  short_description = file_parsed.parsed_short_description

  fail_message = ""

  if short_description.downcase.include?("deprecated: this policy")
    if info[:deprecated].nil?
      fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#metadata)] Policy is deprecated but has no `deprecated` field in the info() block. Please add the following line to the info() block: deprecated: \"true\""
    elsif info[:deprecated].downcase != "true"
      fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#metadata)] Policy is deprecated but `deprecated` field in the info() block is not set to `true`. Please set this field to `true`."
    end
  else
    if !info[:deprecated].nil?
      if info[:deprecated].downcase == "true"
        fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#metadata)] Policy is deprecated does not mention this in the `short_description`. Please add the following to the `short_description`:\n\n`**Deprecated: This policy template is no longer being updated.**`"
      end
    end
  end

  fail_message.empty? ? false : fail_message.strip
end

### Deprecated README Section test
# Return false if deprecated policy template has a ## Deprecated section in the README
def policy_readme_missing_deprecated_section?(file, file_parsed)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether deprecated Policy Template file has a Deprecated section in the README..."

  fail_message = ""

  info = file_parsed.parsed_info

  if !info[:deprecated].nil? && info[:deprecated].downcase == "true"
    readme_path = File.join(File.dirname(file), "README.md")

    if File.exist?(readme_path)
      readme_lines = File.readlines(readme_path, encoding: "UTF-8").map(&:chomp)
      has_deprecated_section = readme_lines.any? { |line| line.start_with?("## Deprecated") }
      fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#deprecating-a-policy-template)] Policy template is marked as deprecated but the README is missing a `## Deprecated` section. Please add a `## Deprecated` section immediately after the title heading that explains why the template is deprecated and points users to alternatives." unless has_deprecated_section
    end
  end

  fail_message.empty? ? false : fail_message.strip
end

### Nested Directory test
# Return false if policy is correctly sorted within the directory structure
def policy_bad_directory?(file)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file is in the correct location..."

  fail_message = ""
  parts = file.split('/')

  valid_base_dirs = ["automation", "compliance", "cost", "operational", "saas", "security", "tools"]

  if !valid_base_dirs.include?(parts[0])
    fail_message += "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#file-names--directory-structure)] Policy is not located in a valid base directory. All policies should be in one of the following directories: " + valid_base_dirs.join(', ') + "\n\n"
  end

  if (parts[1].include?('.pt') || parts[2].include?('.pt')) && parts[0] != "tools"
    fail_message += "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#file-names--directory-structure)] Policy is not located within a subdirectory specific to the cloud provider or service it is applicable for. For example, AWS cost policies should be in the `/cost/aws` subdirectory, Azure operational policies in the `/operational/azure` subdirectory, etc.\n\n"
  end

  if (parts[1] == 'flexera' && parts[3].include?('.pt')) && parts[0] != "tools" && parts[0] != "automation"
    fail_message += "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#file-names--directory-structure)] Flexera policy is not contained in a subdirectory specific to the Flexera service it is for. For example, Flexera CCO cost policies should be in the `/cost/flexera/cco` subdirectory.\n\n"
  end

  fail_message.empty? ? false : fail_message.strip
end

### Wrong Category for Directory test
# Verify that the category field matches the top-level directory the policy is in
def policy_wrong_category_for_directory?(file, file_parsed)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template category matches its directory..."

  fail_message = ""

  dir_to_category = {
    "compliance"  => "Compliance",
    "cost"        => "Cost",
    "operational" => "Operational",
    "security"    => "Security",
    "saas"        => "SaaS Management"
  }

  base_dir = file.split('/')[0]

  if dir_to_category.key?(base_dir)
    expected_category = dir_to_category[base_dir]
    actual_category = file_parsed.parsed_category

    if actual_category && actual_category != expected_category
      fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#metadata)] Policy Template category `#{actual_category}` does not match its directory. Policies in the `#{base_dir}/` directory should have `category \"#{expected_category}\"`."
    end
  end

  return fail_message.strip if !fail_message.empty?
  return false
end

### README Name Match test
# Verify that the policy template name field matches first line of README
def policy_readme_correct_name?(file, file_parsed)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template name matches first line of README.md..."

  fail_message = ""

  # Get policy template name from parsed data
  template_name = file_parsed.parsed_name

  # Get file path for readme file
  file_sections = file.split('/')
  file_sections.pop
  readme_file_path = file_sections.join('/') + "/README.md"

  # Get first line of README.md and remove #
  readme_name = File.read(readme_file_path).split("\n")[0].split("# ")[1].strip()

  if (template_name != readme_name)
    fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#readmemd)] Policy Template name `" + template_name + "` does not match the first line of the README.md file. Please ensure that README.md has the correct policy template name on the first line."
  end

  fail_message.empty? ? false : fail_message.strip
end

### Unmodified README test
# Verify that .pt file also has an updated README
def policy_unmodified_readme?(file, changed_readme_files)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file has an updated README file..."

  fail_message = ""

  # Get file path for readme file
  file_sections = file.split('/')
  file_sections.pop
  readme_file_path = file_sections.join('/') + "/README.md"

  if !File.exist?(readme_file_path)
    fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#file-names--directory-structure)] Policy template has no README.md file. Please create this file and document the policy's functionality within."
  elsif !changed_readme_files.include?(readme_file_path)
    fail_message = "Policy template updated but associated README.md file has not been. Please verify that any necessary changes have been made to the README."
  end

  fail_message.empty? ? false : fail_message.strip
end

### Unmodified CHANGELOG test
# Verify that .pt file also has an updated CHANGELOG
def policy_unmodified_changelog?(file, changed_changelog_files)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file has an updated CHANGELOG file..."

  fail_message = ""

  # Get file path for changelog file
  file_sections = file.split('/')
  file_sections.pop
  changelog_file_path = file_sections.join('/') + "/CHANGELOG.md"

  if !File.exist?(changelog_file_path)
    fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#file-names--directory-structure)] Policy template has no CHANGELOG.md file. Please create this file and document the policy's version changes within."
  elsif !changed_changelog_files.include?(changelog_file_path)
    fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#changelogmd)] Policy template updated but associated CHANGELOG.md file has not been. Please increment version number and update CHANGELOG.md accordingly."
  end

  fail_message.empty? ? false : fail_message.strip
end

### Flexera Policy Template validation helpers
# Syntax checking is done with the Flexera Policy API (Policy Template validate) using a service account.
# Required environment variables:
#   FLEXERA_SERVICE_ACCOUNT_CLIENT_ID, FLEXERA_SERVICE_ACCOUNT_CLIENT_SECRET - service account credentials
#   FLEXERA_ORG_ID, FLEXERA_PROJECT_ID - org and project the template is validated against
# Optional: FLEXERA_ZONE - Flexera zone: com (default), eu, or au
# The service account needs the policy_designer role (governance:policy_template:compile permission).
POLICY_VALIDATE_RETRY_CODES = ['429', '500', '502', '503', '504'].freeze
POLICY_VALIDATE_MAX_ATTEMPTS = 3
POLICY_VALIDATE_MAX_ERRORS_SHOWN = 10
POLICY_FLEXERA_TOKEN_CACHE = {}

# Return a service account access token, requesting a new one when none is cached or it is about to expire.
def policy_flexera_access_token(zone)
  if POLICY_FLEXERA_TOKEN_CACHE[:token] && POLICY_FLEXERA_TOKEN_CACHE[:expires_at] > Time.now + 60
    return POLICY_FLEXERA_TOKEN_CACHE[:token]
  end

  response = Net::HTTP.post_form(
    URI("https://login.flexera.#{zone}/oidc/token"),
    "grant_type" => "client_credentials",
    "client_id" => ENV["FLEXERA_SERVICE_ACCOUNT_CLIENT_ID"],
    "client_secret" => ENV["FLEXERA_SERVICE_ACCOUNT_CLIENT_SECRET"]
  )

  unless response.code == "200"
    message = (JSON.parse(response.body.to_s)["message"] rescue response.body.to_s[0, 200])
    raise "Flexera login failed with HTTP #{response.code} (#{message}). Check the FLEXERA_SERVICE_ACCOUNT_CLIENT_ID and FLEXERA_SERVICE_ACCOUNT_CLIENT_SECRET secrets and the FLEXERA_ZONE variable."
  end

  token = JSON.parse(response.body)
  POLICY_FLEXERA_TOKEN_CACHE[:token] = token["access_token"]
  POLICY_FLEXERA_TOKEN_CACHE[:expires_at] = Time.now + (token["expires_in"] || 3600).to_i
  POLICY_FLEXERA_TOKEN_CACHE[:token]
end

# Validate a policy template with the Flexera Policy API. Returns a hash with :status (HTTP code) and :body (parsed JSON).
def policy_flexera_validate(file)
  zone = ENV["FLEXERA_ZONE"].to_s.empty? ? "com" : ENV["FLEXERA_ZONE"]
  uri = URI("https://api.flexera.#{zone}/policy/v1/orgs/#{ENV['FLEXERA_ORG_ID']}/projects/#{ENV['FLEXERA_PROJECT_ID']}/policy-templates/validate")
  payload = { "filename" => File.basename(file), "source" => File.read(file) }.to_json
  response = nil

  POLICY_VALIDATE_MAX_ATTEMPTS.times do |attempt|
    request = Net::HTTP::Post.new(uri)
    request["Authorization"] = "Bearer #{policy_flexera_access_token(zone)}"
    request["Content-Type"] = "application/json"
    request.body = payload

    response = Net::HTTP.start(uri.host, uri.port, use_ssl: true) { |http| http.request(request) }
    break unless POLICY_VALIDATE_RETRY_CODES.include?(response.code)
    sleep(2 * (attempt + 1)) if attempt < POLICY_VALIDATE_MAX_ATTEMPTS - 1
  end

  body = begin
    JSON.parse(response.body.to_s)
  rescue JSON::ParserError
    {}
  end

  { status: response.code, body: body }
end

### Clean up the list of compilation errors returned by the Flexera Policy API.
# The API often reports one mistake several times or as a chain of follow-on errors, so this removes
# exact duplicates and the follow-on errors that add no information, and sorts the rest by line number.
def policy_clean_compile_errors(errors)
  errors = errors.uniq { |e| [e["origin"], e["problem"], e["summary"]] }
  line_of = lambda { |e| e["origin"].to_s[/line: (\d+)/, 1].to_i }

  errors = errors.reject do |error|
    line = line_of.call(error)
    case error["problem"]
    when "Missing datasource fields", "Request missing host"
      # Reported alongside an invalid run_script on the following line
      errors.any? { |o| o["problem"] == "Invalid field value" && line_of.call(o) == line + 1 }
    when "Declaration is missing a required field"
      # A script whose code is invalid JavaScript is also reported as having no code
      error["summary"].to_s.include?("'code' field") && errors.any? { |o| o["problem"] == "Invalid JavaScript" && (line_of.call(o) - line).between?(0, 5) }
    else
      false
    end
  end

  errors.each_with_index.sort_by { |e, i| [line_of.call(e), i] }.map(&:first)
end

### Format a single compilation error returned by the Flexera Policy API as readable Markdown.
# Ruby syntax errors in the template header arrive as one long cascading message; only the first
# flagged line is shown (the rest is usually caused by it), along with a few lines of context.
def policy_format_compile_error(error, index, total, source_lines = [])
  summary = error["summary"].to_s
  line = error["origin"].to_s[/line: (\d+)/, 1]
  title = "**Error #{index} of #{total}: #{error['problem']}#{line ? " (line #{line})" : ''}**"
  body = []

  snippet_match = summary.match(/\A(?:An error ocurred on line \d+, the error was ')?(?:SyntaxError: )?[^\n]*syntax errors? found:?\n(.*?)'?\.?\z/m)
  js_match = summary.match(/\AField 'code' contains invalid JavaScript with the following error\(s\):\n(.*)\z/m)

  if snippet_match
    snippet = snippet_match[1].split("\n")
    first = snippet.index { |l| l.start_with?(">") }

    if first
      before = snippet[0...first].select { |l| l.match?(/^\s*\d+ \|/) }.last(2)
      carets = snippet[(first + 1)..-1].take_while { |l| l.match?(/^\s+\|\s+\^/) }
      flagged = snippet[(first + 1)..-1].count { |l| l.start_with?(">") }
      body << "```text\n#{(before + [snippet[first]] + carets).join("\n")}\n```"
      body << "#{flagged == 1 ? '1 more line was' : "#{flagged} more lines were"} flagged after this one; most likely caused by the error above." if flagged > 0
    else
      body << "```text\n#{snippet.join("\n").strip}\n```"
    end
  elsif js_match
    # Line numbers are relative to the whole template file
    js_errors = js_match[1].split("\n").map { |l| l.sub(/\A[^:\s]+\.pt: /, "").strip }.reject(&:empty?).uniq
    first_error = js_errors.first.to_s.match(/\ALine (\d+):(\d+) (.*)\z/)
    body << "The JavaScript in this script block is invalid. The first problem is most likely the cause of the others."

    if first_error && source_lines[first_error[1].to_i - 1]
      number = first_error[1]
      source = source_lines[first_error[1].to_i - 1].chomp
      body << "```text\n#{number} | #{source}\n#{' ' * number.size} | #{' ' * (first_error[2].to_i - 1)}^ #{first_error[3]}\n```"
      js_errors.shift
    end

    unless js_errors.empty?
      body << "Other JavaScript errors reported:" if first_error
      body << "```text\n#{js_errors.first(8).join("\n")}\n```"
      body << "#{js_errors.size - 8} more JavaScript errors not shown." if js_errors.size > 8
    end
  elsif summary.include?("\n")
    body << "```text\n#{summary.strip}\n```"
  else
    body << summary unless summary.empty?
    # A nil in an argument list means a referenced script or datasource does not exist
    if error["problem"] == "Invalid field value" && summary.match?(/actually '\[[^\]]*\bnil\b/)
      body << "A `nil` in this list usually means a script (`$js_...`) or datasource (`$ds_...`) referenced here is not declared. Check the spelling of each reference."
    end
  end

  body << "**Resolution:** #{error['resolution']}" unless error["resolution"].to_s.empty?
  "#{title}\n\n#{body.join("\n\n")}"
end

### Policy syntax error test
# Return false if no syntax errors are found using the Flexera Policy API.
def policy_syntax_error?(file, meta_policy = "child")
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing Policy Template file for syntax errors with the Flexera Policy API..."

  required_env = %w[FLEXERA_SERVICE_ACCOUNT_CLIENT_ID FLEXERA_SERVICE_ACCOUNT_CLIENT_SECRET FLEXERA_ORG_ID FLEXERA_PROJECT_ID]
  missing_env = required_env.select { |name| ENV[name].to_s.empty? }

  # Secrets are not available to pull requests from forks, so skip rather than fail.
  unless missing_env.empty?
    puts "Skipping syntax check; missing environment variables: #{missing_env.join(', ')}"
    return false
  end

  begin
    result = policy_flexera_validate(file)
  rescue StandardError => e
    return "Unable to check policy template syntax with the Flexera Policy API.\n\n#{e.message}"
  end

  case result[:status]
  when "200"
    return false
  when "422"
    errors = policy_clean_compile_errors(result[:body]["errors"] || [])
    shown_errors = errors.first(POLICY_VALIDATE_MAX_ERRORS_SHOWN)
    details = shown_errors.each_with_index.map { |error, index| policy_format_compile_error(error, index + 1, errors.size, File.readlines(file)) }
    details = ["`#{result[:body]['message']}`"] if details.empty?
    details << "#{errors.size - shown_errors.size} more errors not shown. Fix the errors above and push again." if errors.size > shown_errors.size
    count = errors.size == 1 ? "1 syntax error" : "#{errors.size} syntax errors"

    if meta_policy == "meta"
      "The Flexera Policy API found #{count} in this meta policy template. Please fix the issues in the child policy or in the meta policy generation tools that are causing these errors.\n\n#{details.join("\n\n")}"
    else
      "The Flexera Policy API found #{count} in this policy template.\n\n#{details.join("\n\n")}"
    end
  else
    message = "Unable to check policy template syntax: the Flexera Policy API returned HTTP #{result[:status]}"
    message += "\n\n```text\n#{result[:body]['message']}\n```" unless result[:body]["message"].to_s.empty?
    message += "\n\nThe service account needs the `policy_designer` role in the org and project set by FLEXERA_ORG_ID and FLEXERA_PROJECT_ID." if %w[401 403].include?(result[:status])
    message
  end
end

### Filename Casing test
# Verify that the filename is in lowercase
def policy_bad_filename_casing?(file)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file name is in lowercase..."

  fail_message = ""

  if file.match?(/[A-Z]/)
    fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#file-names--directory-structure)] Policy template name and file path should be in lowercase. Please remove any uppercase [A-Z] characters."
  end

  fail_message.empty? ? false : fail_message.strip
end

### README Link test
# Verify that the readme in the short_description is valid
def policy_bad_readme_link?(file, file_parsed)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file has valid link to README in short_description..."

  fail_message = ""

  short_description = file_parsed.parsed_short_description
  doc_link = file_parsed.parsed_doc_link

  file_path = file.split('/')
  file_path.pop
  file_url = "https://github.com/flexera-public/policy_templates/tree/master/" + file_path.join('/')

  url_regex = /https:\/\/[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+(?:\/[^\s]*[^\s)])?/
  url_list = short_description.scan(url_regex)

  url_list << doc_link if doc_link

  good_urls = 0
  bad_urls = 0

  url_list.each do |url|
    if url.include?("github.com")
      bad_urls += 1 if url != file_url && url != file_url + "/"
      good_urls += 1 unless url != file_url && url != file_url + "/"
    end
  end

  if bad_urls > 0 || good_urls == 0
    fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#metadata)] Policy template `short_description` or `doc_link` is missing a valid link to the README. Please ensure that the following link is present in both the `short_description` and `doc_link`:\n\n#{file_url}/"
  end

  fail_message.empty? ? false : fail_message.strip
end

### Short Description Docs Link test
# Return false if short_description contains a link to docs.flexera.com
def policy_short_description_missing_docs_link?(file, file_parsed)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file short_description contains a link to docs.flexera.com..."

  fail_message = ""

  short_description = file_parsed.parsed_short_description

  if short_description && !short_description.empty?
    fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#metadata)] Policy template `short_description` is missing a link to the Flexera documentation. Please add a link to `docs.flexera.com` in the `short_description`, for example:\n\n`...and [docs.flexera.com/flexera/EN/Automation](https://docs.flexera.com/flexera-one/automation/) to learn more.`" unless short_description.match?(%r{https?://docs\.flexera\.com(/|\z)})
  end

  fail_message.empty? ? false : fail_message.strip
end

### Publish test
# Return false if policy info block is missing publish field or publish is set to a value other than "false"
def policy_unpublished?(file, file_parsed)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file is configured to not be published..."

  info = file_parsed.parsed_info

  fail_message = ""

  if !info[:publish].nil?
    if info[:publish].downcase == "false"
      fail_message = "Policy template will not be published in the public catalog. If this is not the intended behavior, remove the `publish` field from the policy's info metadata block."
    end
  end

  fail_message.empty? ? false : fail_message.strip
end

### Name change test
# Return false if policy's name has not changed
def policy_name_changed?(file, file_diff)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file name has changed..."

  fail_message = ""

  file_diff.patch.each_line do |line|
    if line.start_with?('-name "')
      fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#readmemd)] The Policy Template's name has changed. Please ensure that this is intentional and that the README has been updated accordingly."
      break
    end
  end

  fail_message.empty? ? false : fail_message.strip
end

### Bad Indentation test
# Verify that everything is properly indented
def policy_bad_indentation?(file, file_lines)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file has improper indentation..."

  # Message to return of test fails
  fail_message = ""

  indent_level = 0
  code_block = false
  eos_block = false
  define_block = false

  file_lines.each_with_index do |line, index|
    break if line.strip.start_with?('# Meta Policy [alpha]') # Break out of definition when enounter meta policy code at the bottom
    next if line.strip.start_with?('#') # Skip comment lines

    line_number = index + 1
    indentation = line.match(/\A\s*/).to_s.length

    # Skip blocks of EOS/EOF text and define blocks, since these contain arbitrarily spaced code/text
    code_block = false if code_block && line.strip == "EOS" || line.strip == "EOF"
    eos_block = false if eos_block && line.strip == "EOS" || line.strip == "EOF"
    define_block = false if define_block && line.start_with?("end")

    if !code_block && !define_block && !eos_block
      indent_level -= 2 if line.strip == "end" || line.strip == ")"

      if indentation != indent_level && !line.strip.empty? && line.strip != "EOS" && line.strip != "EOF"
        fail_message += "Line #{line_number}: Expected indentation of #{indent_level} spaces but found #{indentation} spaces.\n"
      end

      indent_level += 2 if line.strip.end_with?(" do") || line.start_with?("info(")

      # We only check EOS blocks if they are for the code field
      code_block = true if line.include?("<<-") && line.include?("code")
      eos_block = true if line.include?("<<-") && !line.include?("code")
      define_block = true if line.start_with?("define ") && line.strip.end_with?(" do")

    # If we're within one of these blocks, at least make sure we're 2 spaces indented
    elsif (code_block || define_block) && indentation < 2 && !line.strip.empty?
      fail_message += "Line #{line_number}: Expected indentation of at least two spaces within code/text block.\n"
    end
  end

  fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#general-conventions)] Policy Template has indentation issues. Code should be indented with 2 spaces inside each do/end block, info() block, and EOS block, with additional spacing for nested blocks as appropriate:\n\n" + fail_message if !fail_message.empty?

  fail_message.empty? ? false : fail_message.strip
end

### Consecutive Empty Lines test
# Verify that the policy does not have multiple blank lines in a row
def policy_consecutive_empty_lines?(file, file_lines)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file has consecutive empty lines..."

  # Message to return of test fails
  fail_message = ""

  blank_lines_count = 0
  blank_line_number = nil

  file_lines.each_with_index do |line, index|
    line_number = index + 1

    blank_lines_count += 1 if line.strip.empty?
    blank_line_number = line_number if line.strip.empty? && blank_lines_count == 1

    fail_message += "Line #{blank_line_number}\n" if !line.strip.empty? && blank_lines_count > 1

    blank_lines_count = 0 if !line.strip.empty?
    blank_line_number = nil if !line.strip.empty?
  end

  fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#general-conventions)] Policy Template has consecutive empty lines. Code blocks and other code constructs should never be separated by more than one empty line:\n\n" + fail_message if !fail_message.empty?

  fail_message.empty? ? false : fail_message.strip
end

### Metadata test
# Return false if policy metadata has missing or problematic field
def policy_bad_metadata?(file, file_parsed, field_name)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing Policy Template file metadata configuration..."

  # Valid values
  # https://docs.flexera.com/flexera/EN/Automation/PoliciesList.htm
  categories = [ 'cost', 'compliance', 'operational', 'saas management', 'security' ]
  frequencies = [ '15 minutes', 'hourly', 'daily', 'weekly', 'monthly' ]
  severities = [ 'low', 'medium', 'high', 'critical' ]

  name = file_parsed.parsed_name
  short_description = file_parsed.parsed_short_description
  long_description = file_parsed.parsed_long_description
  doc_link = file_parsed.parsed_doc_link
  category = file_parsed.parsed_category
  default_frequency = file_parsed.parsed_default_frequency
  severity = file_parsed.parsed_severity
  info = file_parsed.parsed_info

  fail_message = ""

  if field_name == "name"
    fail_message += "Please add a name field.\n\n" if !name
    fail_message += "Please add a value other than an empty string to the name field.\n\n" if name && name == ""
  end

  if field_name == "short_description"
    fail_message += "Please add a short_description field.\n\n" if !short_description
    fail_message += "Please add a value other than an empty string to the short_description field.\n\n" if short_description && short_description == ""
  end

  if field_name == "long_description"
    fail_message += "Please add a long_description field with an empty string as its value.\n\n" if !long_description
    fail_message += "Please make the long_description field an empty string.\n\n" if long_description && long_description != ""
  end

  if field_name == "doc_link"
    fail_message += "Please add a doc_link field with a valid URL.\n\n" if !doc_link
    fail_message += "Please add a valid URL to the doc_link field.\n\n" if doc_link && doc_link == ""
    fail_message += "The `doc_link` field should be a link to the policy template on GitHub. Please set it to the URL of the policy template's directory on `github.com`.\n\n" if doc_link && !doc_link.empty? && !doc_link.match?(%r{https?://github\.com(/|\z)})
  end

  if field_name == "category"
    fail_message += "Please add a category field.\n\n" if !category
    fail_message += "The Category is not valid: #{category}. Valid Categories include #{categories.join(', ')}\n\n" if category && !categories.include?(category.downcase)
    fail_message += "The First letter of Category is not capitalized: #{category}.\n\n" if category !~ /^[A-Z]/
  end

  if field_name == "default_frequency"
    fail_message += "Please add a default_frequency field.\n\n" if !default_frequency
    fail_message += "The default_frequency is not valid: #{default_frequency}. Valid frequencies include #{frequencies.join(', ')}\n\n" if default_frequency && !frequencies.include?(default_frequency)
  end

  if field_name == "severity"
    fail_message += ".md#metadata)] Please add a severity field.\n\n" if !severity
    fail_message += "The severity is not valid: #{severity}. Valid severities include #{severities.join(', ')}\n\n" if severity && !severities.include?(severity)
  end

  if field_name == "info"
    fail_message += "Please add an info field.\n\n" if info.nil?
  end

  fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#metadata)] Bad #{field_name} metadata found:\n\n" + fail_message if !fail_message.empty?

  fail_message.empty? ? false : fail_message.strip
end

### Defunct Metadata test
# Return false if no defunct policy metadata has been found
def policy_defunct_metadata?(file, file_lines)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing Policy Template for defunct metadata fields..."

  fail_message = ""

  tenancy_regex = /^tenancy ["']/

  file_lines.each_with_index do |line, index|
    line_number = index + 1

    if tenancy_regex.match?(line)
      fail_message += "Line #{line_number}: #{line}\n"
    end
  end

  fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#metadata)] Deprecated metadata fields found. Please remove the following deprecated fields as they are no longer useful or needed:\n\n" + fail_message if !fail_message.empty?

  fail_message.empty? ? false : fail_message.strip
end

### Info block test
# Return false if policy info block has missing or problematic fields
def policy_missing_info_field?(file, file_parsed, field_name)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing Policy Template file info() block configuration..."

  info = file_parsed.parsed_info

  fail_message = ""

  if info.nil?
    fail_message += "Please add the info field.\n\n" if info.nil?
  else
    if field_name == "version"
      fail_message += "Please add version to the info field.\n\n" if info[:version].nil?
    end

    if field_name == "provider"
      fail_message += "Please add provider to the info field.\n\n" if info[:provider].nil?
    end

    if field_name == "service"
      fail_message += "Should this include service in the info field?\n\n" if info[:service].nil?
    end

    if field_name == "policy_set"
      fail_message += "Should this include policy_set in the info field?\n\n" if info[:policy_set].nil?
    end

    if field_name == "hide_skip_approvals"
      fail_message += "Should this include hide_skip_approvals in the info field?\n\n" if info[:hide_skip_approvals].nil?
    end
  end

  fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#metadata)] Bad #{field_name} info metadata field found:\n\n" + fail_message if !fail_message.empty?

  fail_message.empty? ? false : fail_message.strip
end

### Abbreviated info field test
# Return false if no fields in the info block have known invalid abbreviations
def policy_abbreviated_info_field?(file, file_parsed)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing Policy Template file info() block for abbreviated fields..."

  info = file_parsed.parsed_info

  fail_message = ""

  unless info.nil?
    unless info[:service].nil?
      fail_message += "Please change service field in info() block to \"Identity & Access Management\".\n\n" if info[:service] == "IAM"
      fail_message += "Please change service field in info() block to \"Cloud Cost Optimization\".\n\n" if info[:service] == "CCO"
      fail_message += "Please change service field in info() block to \"Cloud Cost Optimization\".\n\n" if info[:service] == "Optima"
    end

    unless info[:policy_set].nil?
      fail_message += "Please change policy_set field in info() block to \"Identity & Access Management\".\n\n" if info[:policy_set] == "IAM"
      fail_message += "Please change policy_set field in info() block to \"Managed Service Provider\".\n\n" if info[:policy_set] == "MSP"
      fail_message += "Please change policy_set field in info() block to \"Hybrid Use Benefit\".\n\n" if info[:policy_set] == "AHUB"
    end
  end

  fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#metadata)] Invalidly abbreviated metadata fields found:\n\n" + fail_message if !fail_message.empty?

  fail_message.empty? ? false : fail_message.strip
end

### Semantic Version Test
# Return false if policy's version number is compliant with semantic versioning
def policy_nonsemantic_version?(file, file_parsed)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template has valid version number..."

  fail_message = ""

  semantic_regex = /^\d+\.\d+\.\d+$/

  policy_version = file_parsed.parsed_info[:version] if file_parsed.parsed_info

  if !policy_version.match?(semantic_regex)
    fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#versioning)] Policy template version number is not compliant with semantic versioning. Please update the version number accordingly."
  end

  fail_message.empty? ? false : fail_message.strip
end

### Changelog Version Test
# Return false if policy's version number matches the latest entry in the CHANGELOG
def policy_changelog_mismatch?(file, file_parsed)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file version number matches CHANGELOG..."

  fail_message = ""

  # Derive path to CHANGELOG file from file name/path
  file_parts = file.split('/')
  file_parts.pop
  changelog_file = file_parts.join('/') + "/CHANGELOG.md"

  # Store contents of file for direct analysis
  changelog_text = File.read(changelog_file)

  # Get version number from policy
  policy_version = nil
  policy_version = file_parsed.parsed_info[:version] if file_parsed.parsed_info

  # Get version number from changelog
  changelog_version = nil

  if changelog_text && changelog_text.split("\n")[2].start_with?("## v")
    changelog_version = changelog_text.split("\n")[2].split('v')[1].strip
  end

  # We ignore situations where one of the values is missing.
  # Other tests will catch that.
  if policy_version && changelog_version && policy_version != changelog_version
    fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#changelogmd)] Version number in policy template does not match latest version number in `CHANGELOG.md`. Please review both files to make sure they are correct and aligned with each other."
  end

  fail_message.empty? ? false : fail_message.strip
end

### README Credential Test
# Return false if policy's README has documentation for all of the credentials in the policy itself
def policy_readme_missing_credentials?(file, file_lines)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file's README is missing required credentials..."

  fail_message = ""

  # Derive path to CHANGELOG file from file name/path
  file_parts = file.split('/')
  file_parts.pop
  readme_file = file_parts.join('/') + "/README.md"

  # Store contents of files for direct analysis
  readme_text = File.readlines(readme_file)

  # Find out which providers have credentials in the policy
  pol_flexera_credential = false
  pol_aws_credential = false
  pol_azure_credential = false
  pol_google_credential = false
  pol_oracle_credential = false

  file_lines.each_with_index do |line, index|
    line_number = index + 1

    if line.start_with?("credentials ")
      pol_flexera_credential = true if line.include?("flexera")
      pol_aws_credential = true if line.include?("aws") || line.include?("amazon") || line.include?("alibaba")
      pol_azure_credential = true if line.include?("azure") && !line.include?("china") && !line.include?("graph")
      pol_google_credential = true if line.include?("google") || line.include?("gcp") || line.include?("gce")
      pol_oracle_credential = true if line.include?("oracle") || line.include?("oci")
    end
  end

  # Find out which providers have credentials in the README
  readme_flexera_credential = false
  readme_aws_credential = false
  readme_azure_credential = false
  readme_google_credential = false
  readme_oracle_credential = false

  flexera_regex = /(?i)(?=.*flexera)(?=.*credential)(?=.*provider=flexera).*/
  aws_regex = /(?i)(?=.*aws)(?=.*credential)(?=.*provider=aws).*/
  azure_regex = /(?i)(?=.*azure)(?=.*credential)(?=.*provider=azure_rm).*/
  azure_storage_regex = /(?i)(?=.*azure)(?=.*credential)(?=.*provider=azure_storage).*/
  google_regex = /(?i)(?=.*google)(?=.*credential)(?=.*provider=gce).*/
  oracle_regex = /(?i)(?=.*oracle)(?=.*credential)(?=.*provider=oracle).*/

  readme_text.each_with_index do |line, index|
    line_number = index + 1

    readme_flexera_credential = true if line.strip.match?(flexera_regex)
    readme_aws_credential = true if line.strip.match?(aws_regex)
    readme_azure_credential = true if (line.strip.match?(azure_regex) || line.strip.match?(azure_storage_regex)) && !line.include?("Azure China")
    readme_google_credential = true if line.strip.match?(google_regex)
    readme_oracle_credential = true if line.strip.match?(oracle_regex)
  end

  # Check for mismatches between policy and README.md
  if pol_flexera_credential && !readme_flexera_credential && !file.start_with?("saas/fsm/")
    fail_message += "Policy contains Flexera credential but this credential either missing from or incorrectly formatted in the associated `README.md` file.\n\n"
  end

  if pol_aws_credential && !readme_aws_credential
    fail_message += "Policy contains AWS credential but this credential either missing from or incorrectly formatted in the associated `README.md` file.\n\n"
  end

  if pol_azure_credential && !readme_azure_credential
    fail_message += "Policy contains Azure credential but this credential either missing from or incorrectly formatted in the associated `README.md` file.\n\n"
  end

  if pol_google_credential && !readme_google_credential
    fail_message += "Policy contains Google credential but this credential either missing from or incorrectly formatted in the associated `README.md` file.\n\n"
  end

  if pol_oracle_credential && !readme_oracle_credential
    fail_message += "Policy contains Oracle credential but this credential either missing from or incorrectly formatted in the associated `README.md` file.\n\n"
  end

  if !pol_flexera_credential && readme_flexera_credential && !file.start_with?("saas/fsm/")
    fail_message += "Policy's `README.md` file contains documentation for a Flexera credential that does not exist or is incorrectly named in the policy.\n\n"
  end

  if !pol_aws_credential && readme_aws_credential
    fail_message += "Policy's `README.md` file contains documentation for an AWS credential that does not exist or is incorrectly named in the policy.\n\n"
  end

  if !pol_azure_credential && readme_azure_credential
    fail_message += "Policy's `README.md` file contains documentation for an Azure credential that does not exist or is incorrectly named in the policy.\n\n"
  end

  if !pol_google_credential && readme_google_credential
    fail_message += "Policy's `README.md` file contains documentation for a Google credential that does not exist or is incorrectly named in the policy.\n\n"
  end

  if !pol_oracle_credential && readme_oracle_credential
    fail_message += "Policy's `README.md` file contains documentation for an Oracle credential that does not exist or is incorrectly named in the policy.\n\n"
  end

  fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#prerequisites)] Policy Template's credentials and `README.md` documentation do not match:\n\n" + fail_message if !fail_message.empty?

  fail_message.empty? ? false : fail_message.strip
end

### Section order test
# Return false if policy sections are in the correct order.
def policy_sections_out_of_order?(file, file_lines)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file sections are in correct order..."

  # Message to return of test fails
  fail_message = ""

  # Report back 'true' if policy sections are not properly ordered based on blocks
  found_metadata = false
  found_parameters = false
  found_credentials = false
  found_pagination = false
  found_datasources = false
  found_policy = false
  found_escalations = false
  found_cwf = false

  # Ensure that each type of error is only reported once
  metadata_fail = false
  parameters_fail = false
  credentials_fail = false
  datasources_fail = false
  policy_fail = false
  escalations_fail = false

  # Record whether certain policy blocks exist at all
  metadata_exists = false
  parameters_exists = false
  credentials_exists = false
  pagination_exists = false
  datasources_exists = false
  policy_exists = false
  escalations_exists = false
  cwf_exists = false

  file_lines.each_with_index do |line, index|
    metadata_exists = true if line.start_with?('name ')
    parameters_exists = true if line.strip.start_with?('parameter ') && line.strip.end_with?('do')
    credentials_exists = true if line.strip.start_with?('credentials ') && line.strip.end_with?('do')
    pagination_exists = true if line.strip.start_with?('pagination ') && line.strip.end_with?('do')
    datasources_exists = true if line.strip.start_with?('datasource ') && line.strip.end_with?('do')
    policy_exists = true if line.strip.start_with?('policy ') && line.strip.end_with?('do')
    escalations_exists = true if line.strip.start_with?('escalation ') && line.strip.end_with?('do')
    cwf_exists = true if line.strip.start_with?('define ') && line.strip.end_with?('do')

    break if line.strip.start_with?('# Meta Policy [alpha]')
  end

  # Failsafe for meta policy code which won't be in the correct order by design
  found_meta = false

  file_lines.each_with_index do |line, index|
    line_number = index + 1

    found_meta = true if line.strip.start_with?('# Meta Policy [alpha]')

    if !found_meta
      found_metadata = true if line.start_with?('name ')
      found_parameters = true if line.strip.start_with?('parameter ') && line.strip.end_with?('do')
      found_credentials = true if line.strip.start_with?('credentials ') && line.strip.end_with?('do')
      found_pagination = true if line.strip.start_with?('pagination ') && line.strip.end_with?('do')
      found_datasources = true if line.strip.start_with?('datasource ') && line.strip.end_with?('do')
      found_policy = true if line.strip.start_with?('policy ') && line.strip.end_with?('do')
      found_escalations = true if line.strip.start_with?('escalation ') && line.strip.end_with?('do')
      found_cwf = true if line.strip.start_with?('define ') && line.strip.end_with?('do')

      if metadata_exists && !metadata_fail && !found_metadata && (found_parameters || found_credentials || found_pagination || found_datasources || found_policy || found_escalations || found_cwf)
        fail_message += "Line #{line_number}: Invalid blocks found before metadata\n\n"
        metadata_fail = true
      end

      if parameters_exists && !parameters_fail && !found_parameters && (found_credentials || found_pagination || found_datasources || found_policy || found_escalations || found_cwf)
        fail_message += "Line #{line_number}: Invalid blocks found before parameter\n\n"
        parameters_fail = true
      end

      if credentials_exists && !credentials_fail && !found_credentials && (found_pagination || found_datasources || found_policy || found_escalations || found_cwf)
        fail_message += "Line #{line_number}: Invalid blocks found before credentials\n\n"
        credentials_fail = true
      end

      if datasources_exists && !datasources_fail && !found_datasources && (found_policy || found_escalations || found_cwf)
        fail_message += "Line #{line_number}: Invalid blocks found before datasources\n\n"
        datasources_fail = true
      end

      if policy_exists && !policy_fail && !found_policy && (found_escalations || found_cwf)
        fail_message += "Line #{line_number}: Invalid blocks found before policy block\n\n"
        policy_fail = true
      end

      if escalations_exists && !escalations_fail && !found_escalations && (found_cwf)
        fail_message += "Line #{line_number}: Invalid blocks found before escalations\n\n"
        escalations_fail = true
      end
    end
  end

  fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#basic-structure)] Policy Template does not have code blocks in the correct order.\nCode blocks should be in the following order: Metadata, Parameters, Credentials, Pagination, Datasources & Scripts, Policy, Escalations, Cloud Workflow, Meta Policy\n\n" + fail_message if !fail_message.empty?

  fail_message.empty? ? false : fail_message.strip
end

### Orphaned block test
# Return false if code blocks of the specified block_name are all referenced elsewhere in the policy
def policy_orphaned_blocks?(file, file_lines, block_name)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file has unused " + block_name + " code blocks..."

  # Store failure message
  fail_message = ""

  # Get a full list of names for all of the blocks of the specified type
  block_list = []

  file_lines.each_with_index do |line, index|
    if line.start_with?(block_name + " ")
      block_list << line.split('"')[1] if block_name != "define"
      block_list << line.split("(")[0].split(" ")[1] if block_name == "define"
    end
  end

  block_list.each do |block|
    reference_found = false

    file_lines.each_with_index do |line, index|
      if !line.start_with?(block_name + " ") && line.include?(block)
        reference_found = true
        break
      end
    end

    fail_message += "#{block}\n" if !reference_found
  end

  fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#basic-structure)] Orphaned `#{block_name}` code blocks found. Blocks that are not used anywhere in the policy should be removed:\n\n" + fail_message if !fail_message.empty?

  fail_message.empty? ? false : fail_message.strip
end

### Block grouping test
# Return false if code blocks are all grouped together by type.
def policy_blocks_ungrouped?(file, file_lines)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file code blocks are properly grouped together..."

  # Store failure message
  fail_message = ""

  # Report back 'true' if specific block types are not organized together in the policy
  block_names = [
    'parameter ', 'credentials ', 'pagination ',
    'datasource ', 'policy ', 'escalation ', 'define '
  ]

  block_names.each do |block|
    found_block = false
    found_other_blocks = false

    # Failsafe for meta policy code which won't be in the correct order by design
    found_meta = false

    file_lines.each_with_index do |line, index|
      line_number = index + 1

      found_meta = true if line.strip.start_with?('# Meta Policy [alpha]')

      if !found_meta
        # If we've found the block we're testing, and then other blocks,
        # and then found the block we're testing again, return error
        if line.start_with?(block) && line.strip.end_with?('do') && found_other_blocks
          fail_message += "Line #{line_number}: Unsorted #{block.strip} code block found\n"
          found_block = false
          found_other_blocks = false
        end

        # Once we've found the block we're testing, start looking for other blocks
        if found_block
          block_names.each do |other_block|
            if other_block != block
              found_other_blocks = true if line.start_with?(other_block) && line.strip.end_with?('do')
            end
          end
        end

        found_block = true if line.start_with?(block) && line.strip.end_with?('do')
      end
    end
  end

  fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#basic-structure)] Ungrouped code blocks found. Code blocks should be grouped together in sections by type e.g. all parameter blocks should be next to each other, all credentials blocks should be next to each other, etc. with the exception of Meta Policy code:\n\n" + fail_message if !fail_message.empty?

  fail_message.empty? ? false : fail_message.strip
end

### Section comment test
# Return false if all required policy section comments are present.
def policy_missing_section_comments?(file, file_text, section_name)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file has required " + section_name + " section comment..."

  fail_message = ""

  # Set values based on which section we're checking.
  # block_regex: Test for presence of block
  # comment_regex: Test for presence of section comment for that block
  # pretty_name: Name as it should appear in section comment
  case section_name
  when "parameter"
    block_regex = /^parameter\s+"[^"]*"\s+do$/
    comment_regex = /^\#{79}\n# Parameters\n\#{79}$/
    pretty_name = "Parameters"
  when "credentials"
    block_regex = /^credentials\s+"[^"]*"\s+do$/
    comment_regex = /^\#{79}\n# Authentication\n\#{79}$/
    pretty_name = "Authentication"
  when "pagination"
    block_regex = /^pagination\s+"[^"]*"\s+do$/
    comment_regex = /^\#{79}\n# Pagination\n\#{79}$/
    pretty_name = "Pagination"
  when "datasource"
    block_regex = /^datasource\s+"[^"]*"\s+do$/
    comment_regex = /^\#{79}\n# Datasources & Scripts\n\#{79}$/
    pretty_name = "Datasources & Scripts"
  when "policy"
    block_regex = /^policy\s+"[^"]*"\s+do$/
    comment_regex = /^\#{79}\n# Policy\n\#{79}$/
    pretty_name = "Policy"
  when "escalation"
    block_regex = /^escalation\s+"[^"]*"\s+do$/
    comment_regex = /^\#{79}\n# Escalations\n\#{79}$/
    pretty_name = "Escalations"
  when "cwf"
    block_regex = /^define\s+\w+\(\s*([$]\w+\s*,\s*)*([$]\w+\s*)?\)\s*(return\s+([$]\w+\s*,\s*)*([$]\w+\s*)?)?do$/
    comment_regex = /^\#{79}\n# Cloud Workflow\n\#{79}$/
    pretty_name = "Cloud Workflow"
  else
    block_regex = /.*/
    comment_regex = /.*/
    pretty_name = ""
  end

  # Failure message to return if problem is detected
  if block_regex.match?(file_text) && !comment_regex.match?(file_text)
    hash_string = "###############################################################################"
    fail_message += "Policy Template does **not** have a comment indicating where the #{pretty_name} section begins. Please add a comment like the below before the parameters blocks:\n\n#{hash_string}<br>\# #{pretty_name}<br>#{hash_string}\n\n"
  end

  fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#basic-structure)] Missing policy section comments:\n\n" + fail_message if !fail_message.empty?

  fail_message.empty? ? false : fail_message.strip
end

### Block name single quotes test
# Return false if no block names contained in single quotes are found
def policy_block_name_single_quotes?(file, file_lines, block_name)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file has " + block_name + " code blocks whose name is in single quotes..."

  fail_message = ""

  # Set values based on which section we're checking.
  # block_regex: Test for presence of block with invalid single quotes
  case block_name
  when "parameter"
    block_regex = /^parameter\s+'[^']+'\s+do$/
  when "credentials"
    block_regex = /^credentials\s+'[^']+'\s+do$/
  when "pagination"
    block_regex = /^pagination\s+'[^']+'\s+do$/
  when "datasource"
    block_regex = /^datasource\s+'[^']+'\s+do$/
  when "script"
    block_regex = /^script\s+'([^']+)',\s+type:\s+'javascript'\s+do$/
  when "policy"
    block_regex = /^policy\s+'[^']+'\s+do$/
  when "escalation"
    block_regex = /^escalation\s+'[^']+'\s+do$/
  else
    block_regex = /.*/
  end

  file_lines.each_with_index do |line, index|
    line_number = index + 1
    fail_message += "Line #{line_number}: #{line}\n" if block_regex.match?(line)
  end

  fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#block-naming-conventions)] Invalidly quoted #{block_name} blocks. Please ensure all #{block_name} blocks have names encapsulated in double quotes (\") instead of single quotes ('):\n\n" + fail_message if !fail_message.empty?

  fail_message.empty? ? false : fail_message.strip
end

### Bad block name test
# Return false if no invalidly named code blocks are found.
def policy_bad_block_name?(file, file_lines, block_name)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file has invalidly named " + block_name + " code blocks..."

  fail_message = ""

  # Set values based on which section we're checking.
  # proper_name: Correct prefix that block name ought to have
  # block_regex: Test for presence of block with an invalid name
  case block_name
  when "parameter"
    proper_name = "param_"
    block_regex = /^parameter\s+(["'])(?!param_[^"']+\1)[^"']*\1\s+do$/
  when "credentials"
    proper_name = "auth_"
    block_regex = /^credentials\s+(["'])(?!auth_[^"']+\1)[^"']*\1\s+do$/
  when "pagination"
    proper_name = "pagination_"
    block_regex = /^pagination\s+(["'])(?!pagination_[^"']+\1)[^"']*\1\s+do$/
  when "datasource"
    proper_name = "ds_"
    block_regex = /^datasource\s+(["'])(?!ds_[^"']+\1)[^"']*\1\s+do$/
  when "script"
    proper_name = "js_"
    block_regex = /^script\s+(["'])(?!js_[^"']+\1)([^"']*)\1,\s+type:\s+(["'])javascript\3\s+do$/
  when "policy"
    proper_name = "pol_"
    block_regex = /^policy\s+(["'])(?!pol_[^"']+\1)[^"']*\1\s+do$/
  when "escalation"
    proper_name = "esc_"
    block_regex = /^escalation\s+(["'])(?!esc_[^"']+\1)[^"']*\1\s+do$/
  else
    proper_name = ""
    block_regex = /.*/
  end

  file_lines.each_with_index do |line, index|
    line_number = index + 1
    fail_message += "Line #{line_number}: #{line}\n" if block_regex.match?(line)
  end

  fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#block-naming-conventions)] Invalidly named #{block_name} blocks. Please ensure all #{block_name} blocks have names that begin with `#{proper_name}`:\n\n" + fail_message if !fail_message.empty?

  fail_message.empty? ? false : fail_message.strip
end

### Deprecated block test
# Return false if no deprecated blocks are found.
def policy_deprecated_code_blocks?(file, file_lines, block_name)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file has deprecated " + block_name + " code blocks..."

  permission_regex = /^permission\s+"[^"]*"\s+do$/
  resources_regex = /^resources\s+"[^"]*",\s+type:\s+"[^"]*"\s+do$/

  fail_message = ""

  file_lines.each_with_index do |line, index|
    line_number = index + 1
    fail_message += "Line #{line_number}: Permission block found\n" if permission_regex.match?(line)
    fail_message += "Line #{line_number}: Resources block found\n" if resources_regex.match?(line)
  end

  fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#deprecated-code-blocks)] Deprecated #{block_name} blocks found. It is recommended that the policy be refactored to no longer use these code blocks:\n\n" + fail_message if !fail_message.empty?

  fail_message.empty? ? false : fail_message.strip
end

### Missing block field test
# Return false if specified field is not missing from any of the specified blocks.
def policy_block_missing_field?(file, file_lines, block_name, field_name)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file has any " + block_name + " code blocks midding the " + field_name + " field..."

  fail_message = ""

  present = false
  line_number = nil

  file_lines.each_with_index do |line, index|
    # Check if we're entering the block
    if line.strip.start_with?(block_name + ' ') && line.strip.end_with?('do')
      present = false
      line_number = index + 1
    end

    # Check for the field if we're in a block
    present = true if line_number && line.strip.start_with?(field_name + ' ')

    # For default field, and default value not present, check for comment declaring no default value
    # This is to avoid false errors for parameters that require user input
    present = true if !present && field_name == "default" && line.strip.start_with?('# No default value, user input required')

    # When we reach the end of a block, check if field was present
    if line.strip == 'end' && line_number
      fail_message += "Line #{line_number}\n" unless present
      line_number = nil
    end
  end

  # After looping through all lines, check if we found any missing fields
  if !fail_message.empty?
    # Construct resulting fail message with block name and line numbers
    fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#parameters)] #{block_name} code blocks with missing `#{field_name}` field found. Please add the `#{field_name}` field to these blocks:\n\n" + fail_message + "\n"
    # If we're checking for default field, add a note about comment `# No default value, user input required`
    if field_name == "default" && !fail_message.empty?
      fail_message += "Optionally, you can add a comment within the #{block_name} code blocks to indicate that the parameter requires user input and avoid this message.\n\n - `# No default value, user input required`"
    end
    # Return resulting fail message
    return fail_message.strip
  else
    # If we didn't find any missing fields, return false
    return false
  end
end

### Datasource/script name matching test
# Return message if datasource and script do not have matching names. Otherwise, return false
def policy_ds_js_name_mismatch?(file, file_lines)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file has any datasources and scripts that do not have matching names..."

  fail_message = ""
  ds_name = nil
  js_name = nil
  line_number = nil
  found_mismatches = []

  file_lines.each_with_index do |line, index|
    # Stop doing the check once we hit the Meta Policy section
    if line.strip.start_with?('# Meta Policy [alpha]')
      break
    # When we find a datasource, store its name
    elsif line.strip.start_with?("datasource ") && line.strip.end_with?('do')
      name_test = line.match(/"([^"]*)"/)
      ds_name = name_test[1] if name_test
      line_number = index + 1
    # When we find a run_script, store its name and compare to datasource
    elsif line.strip.start_with?("run_script ")
      name_test = line.match(/run_script \$([a-zA-Z0-9_]+)/)
      js_name = name_test[1] if name_test

      if ds_name != nil && js_name != nil
        if ds_name[3..-1] != js_name[3..-1]
          found_mismatches << {
            line_number: line_number,
            ds_name: ds_name[3..-1],
            js_name: js_name[3..-1]
          }

          #fail_message += "Line #{line_number}: #{ds_name} / #{js_name}\n"
        end
      end

      # Reset all variables to start the process over for the next datasource we find
      ds_name = nil
      js_name = nil
      line_number = nil
    end
  end

  # Filter out mismatches where the javascript block is referenced by multiple datasources
  js_name_counts = {}
  found_mismatches.each { |item| js_name_counts[item[:js_name]] = 0 }

  found_mismatches.each do |item|
    file_lines.each do |line|
      js_name_counts[item[:js_name]] += 1 if line.include?("js_" + item[:js_name]) && !line.start_with?("script ")
    end
  end

  filtered_mismatches = found_mismatches.reject do |item|
    js_name_counts[item[:js_name]] > 1
  end

  filtered_mismatches.each do |mismatch|
    fail_message += "Line #{mismatch[:line_number]}: ds_#{mismatch[:ds_name]} / js_#{mismatch[:js_name]}\n"
  end

  fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#datasources)] Datasources and scripts with mismatched names found. These names should match; for example, a datasource named ds_currency should be paired with a script named js_currency. This convention should only be ignored when the same script is called by multiple datasources. The following datasource/script pairs have mismatched names:\n\n" + fail_message if !fail_message.empty?

  fail_message.empty? ? false : fail_message.strip
end

### Script parameter order test
# Return message if script parameters are not in the correct order. Otherwise, return false
def policy_run_script_incorrect_order?(file, file_lines)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file has any scripts with parameters in the wrong order..."

  found_calls = []
  ds_name = nil

  file_lines.each_with_index do |line, index|
    line_number = index + 1

    # Stop doing the check if we've reached the meta policy section
    break if line.strip.start_with?('# Meta Policy [alpha]') # Break out of definition when enounter meta policy code at the bottom

    if line.strip.start_with?("datasource ") && line.strip.end_with?('do')
      name_test = line.match(/"([^"]*)"/)
      ds_name = name_test[1] if name_test
    end

    disordered = false
    val_index = -5

    if line.strip.start_with?("run_script")
      # Store a list of all of the parameters for the run_script
      parameters = line.strip.sub('run_script ', '').split(',').map(&:strip)

      # Remove the first item because it's just the name of the script itself
      script_name = parameters.shift

      val_found = false       # Whether we've found a iter_item or val() parameter
      ds_found = false        # Whether we've found a datasource parameter
      param_found = false     # Whether we've found a parameter parameter
      constant_found = false  # Whether we've found a constant, like rs_org_id
      value_found = false     # Whether we've found a raw value, like a number or string

      parameters.each_with_index do |parameter, index|
        if parameter.include?("iter_item") || parameter.include?("val(") || parameter.include?("jq(")
          val_found = true
          val_index = index
          disordered = true if ds_found || param_found || constant_found || value_found
        elsif index == val_index + 1
          # Do nothing, since splitting by , is going to split functions like val() into two entries
        elsif parameter.start_with?('$ds')
          ds_found = true
          disordered = true if param_found || constant_found || value_found
        elsif parameter.start_with?('$param')
          param_found = true
          disordered = true if constant_found || value_found
        elsif /[A-Za-z]/.match(parameter[0]) # If parameter starts with a letter
          constant_found = true
          disordered = true if value_found
        else # Assume a raw value, like a number or string, if none of the above
          value_found = true
          val_index = index if parameter.start_with?("val(")
        end
      end

      found_calls << { line_number: line_number, ds_name: ds_name, script_name: script_name, disordered: disordered }
    end
  end

  # If the same script is invoked more than once, and at least one of those invocations is
  # correctly ordered, treat every invocation of that script as correct. A "disordered"
  # reading on a sibling call in this situation is only an artifact of that call passing a
  # raw value (e.g. a hardcoded lookback of 3 for a baseline comparison) in the same
  # argument slot where another call passes a $param/$ds/constant, not an actual structural
  # reordering bug — the argument's position, and thus the script's interpretation of it,
  # is unchanged between calls.
  calls_by_script = found_calls.group_by { |call| call[:script_name] }

  fail_message = ""
  found_calls.each do |call|
    next unless call[:disordered]
    next if calls_by_script[call[:script_name]].any? { |c| !c[:disordered] }

    fail_message += "Line #{call[:line_number]}: #{call[:ds_name]} / run_script #{call[:script_name]}\n"
  end

  fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#scripts)] run_script statements found whose parameters are not in the correct order. run_script parameters should be in the following order: script, val(iter_item, *string*), datasources, parameters, variables, raw values:\n\n" + fail_message if !fail_message.empty?

  fail_message.empty? ? false : fail_message.strip
end

### Code block field order test
# Return message if fields for the specified code block type are not in the proper order
def policy_block_fields_incorrect_order?(file, file_lines, block_type)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file has any " + block_type + " code blocks with fields in the wrong order..."

  fail_message = ""

  field_list = []
  correct_order = nil
  testing_block = false
  sub_block = false
  export_block = false
  field_block = false
  block_line_number = 0
  validate_line = 0
  block_names = [ block_type ]
  block_id = ""
  policy_id = nil

  case block_type
  when "parameter"
    correct_order = [ "type", "category", "label", "description", "allowed_values", "allowed_pattern", "min_value", "max_value", "default" ]
  when "credentials"
    correct_order = [ "schemes", "label", "description", "tags", "aws_account_number" ]
  when "pagination"
    correct_order = [ "get_page_marker", "set_page_marker" ]
  when "datasource"
    correct_order = [ "auth", "pagination", "verb", "scheme", "host", "path", "query", "header", "body", "body_field", "ignore_status" ]
  when "script"
    correct_order = [ "parameters", "result", "code" ]
  when "policy"
    correct_order = [ "summary_template", "detail_template", "check", "escalate", "hash_include", "hash_exclude", "export" ]
    block_names = [ "policy" ]
  when "escalation"
    correct_order = [ "automatic", "label", "description", "email", "run" ]
  end

  if correct_order
    block_names.each do |block_name|
      file_lines.each_with_index do |line, index|
        line_number = index + 1

        break if line.strip.start_with?('# Meta Policy [alpha]') # Break out of definition when enounter meta policy code at the bottom

        policy_id = line.split('"')[1] if line.start_with?("policy ")

        # Special handling for policy blocks: fields are inside validate/validate_each
        if block_type == "policy"
          # Track when we enter/exit validate or validate_each blocks within a policy
          if testing_block && line.strip.match?(/^\s*validate(_each)?\s+\$\w+\s+do$/)
            # Entering a validate/validate_each block
            sub_block = true
            validate_line = line_number
          elsif testing_block && sub_block && !export_block && !line.strip.start_with?("end") && !line.strip.start_with?("request do") && !line.strip.start_with?("result do")
            # Inside validate/validate_each, collect fields
            if line.strip.end_with?(" do")
              export_block = true if line.strip == "export do"
            elsif !line.include?("<<-")
              field_list << line.strip.split(" ")[0]
            end
          elsif testing_block && sub_block && line.strip == "end" && !export_block
            # Exiting validate/validate_each, check field order
            filtered_list = field_list.select { |item| correct_order.include?(item) }
            order_indices = filtered_list.map { |item| correct_order.index(item) }

            if order_indices != order_indices.sort
              fail_message += "Line #{validate_line}: policy \"#{policy_id}\" validate block\n"
            end

            sub_block = false
            field_list = []
          elsif export_block
            export_block = false if line.strip == "end" && !field_block
            field_block = true if line.strip.start_with?("field") && line.strip.end_with?(" do")
            field_block = false if line.strip  == "end" && field_block
          elsif testing_block && !sub_block && line.strip == "end"
            # Exiting the policy block
            testing_block = false
          end

          if line.start_with?(block_name + " ") && line.strip.end_with?(" do")
            testing_block = true
            sub_block = false
            export_block = false
            field_list = []
            block_line_number = line_number
            block_id = line.split('"')[1]
          end
        else
          # Original logic for non-policy blocks
          if testing_block && !sub_block && !export_block && !line.strip.start_with?("end") && !line.strip.start_with?("request do") && !line.strip.start_with?("result do")
            sub_block = true if line.strip.end_with?(" do") || line.include?("<<-")
            export_block = true if line.strip == "export do"
            field_list << line.strip.split(" ")[0]
          elsif !sub_block && !export_block && line.strip.start_with?("end")
            filtered_list = field_list.select { |item| correct_order.include?(item) }
            order_indices = filtered_list.map { |item| correct_order.index(item) }

            if order_indices != order_indices.sort
              if policy_id && block_type == "policy"
                fail_message += "Line #{block_line_number}: policy \"#{policy_id}\" #{block_name.strip}\n"
              else
                fail_message += "Line #{block_line_number}: #{block_name} \"#{block_id}\"\n"
              end
            end

            testing_block = false
            sub_block = false
            export_block = false
            field_list = []
          elsif sub_block && !export_block && (line.strip == "end" || line.include?("EOS") || line.include?("EOF"))
            sub_block = false
          elsif export_block
            export_block = false if line.strip == "end" && !field_block
            field_block = true if line.strip.start_with?("field") && line.strip.end_with?(" do")
            field_block = false if line.strip  == "end" && field_block
          end

          if line.start_with?(block_name + " ") && line.strip.end_with?(" do")
            testing_block = true
            sub_block = false
            export_block = false
            field_list = []

            block_line_number = line_number
            block_id = line.split('"')[1]
          end
        end
      end
    end
  end

  fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#parameters)] #{block_type} code blocks found with out of order fields.\nFields should be in the following order: " + correct_order.join(", ") + "\n\n" + fail_message if !fail_message.empty?

  fail_message.empty? ? false : fail_message.strip
end

### Recommendation policy export field test
# Return message if required recommendation policy fields are missing
def policy_missing_recommendation_fields?(file, file_lines, file_parsed, field_type)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file has any missing " + field_type + " fields from the incident table..."

  fail_message = ""

  info = file_parsed.parsed_info

  required_fields = []

  if info[:recommendation_type] == "Usage Reduction"
    if field_type == "required"
      required_fields = [ "accountID", "accountName", "resourceID", "recommendationDetails", "service", "savings", "savingsCurrency", "id" ]
    end

    if field_type == "recommended"
      required_fields = [ "resourceName", "region", "tags" ]
    end
  elsif info[:recommendation_type] == "Rate Reduction"
    if field_type == "required"
      required_fields = [ "accountID", "accountName", "service", "savings", "savingsCurrency" ]
    end
  end

  if !required_fields.empty?
    fields_found = []
    export_block = false
    export_line = nil
    field_block = false

    export_info = []

    file_lines.each_with_index do |line, index|
      line_number = index + 1

      if line.strip.start_with?("export do") && !line.strip.include?("# Exclude from recommendation fields test")
        export_block = true
        export_line = line_number
      end

      if export_block && !field_block && line.strip.start_with?("end")
        export_block = false

        export_info << {
          "line": export_line,
          "list": fields_found
        }

        export_line = nil
        fields_found = []
      end

      if export_block && !field_block && line.strip.start_with?("field")
        fields_found << line.strip.split('"')[1]
        field_block = true
      end

      field_block = false if field_block && line.strip.start_with?("end")
    end

    export_info.each do |export|
      missing_fields = []

      required_fields.each do |field|
        missing_fields << field if !export[:list].include?(field)
      end

      if missing_fields.length > 0
        fail_message += "Line #{export[:line]}: " + missing_fields.join(", ") + "\n"
      end
    end
  end

  fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#policy)] Recommendation policy has export that is missing #{field_type} fields. These fields are scraped by the Flexera platform for dashboards:\n\n" + fail_message if !fail_message.empty?

  fail_message.empty? ? false : fail_message.strip
end

### Missing Hash Exclude test
# Return false if recommendation policy template has appropriate hash_exclude fields.
# Volatile fields that change frequently without indicating a meaningful state change
# should be excluded so they don't trigger spurious incident re-opens.
def policy_missing_hash_excludes?(file, file_lines, file_parsed)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether recommendation Policy Template file has appropriate hash_exclude fields..."

  fail_message = ""

  info = file_parsed.parsed_info

  return false if info[:recommendation_type].nil?

  # Savings fields: required in hash_exclude when the export contains savings data
  savings_volatile = ["savings", "savingsCurrency"]

  # Fields required in hash_exclude only when present in the export block.
  # message/total_savings are conventional names but templates may use different names,
  # so only flag them when they explicitly appear as field names or path values in the export.
  conditional_volatile = [
    "message", "total_savings",
    "tags",
    "cpuMaximum", "cpuMinimum", "cpuAverage", "cpuP99", "cpuP95", "cpuP90",
    "memMaximum", "memMinimum", "memAverage", "memP99", "memP95", "memP90"
  ]

  # Collect the line ranges of each validate_each block
  validate_each_blocks = []
  block_start = nil
  depth = 0

  file_lines.each_with_index do |line, index|
    stripped = line.strip

    if block_start.nil? && stripped.match?(/^validate_each\s+/)
      block_start = index
      depth = 0
    end

    unless block_start.nil?
      depth += 1 if stripped.end_with?(" do") || stripped == "do"
      if stripped == "end"
        depth -= 1
        if depth <= 0
          validate_each_blocks << [block_start, index]
          block_start = nil
        end
      end
    end
  end

  problems = []

  validate_each_blocks.each do |start_idx, end_idx|
    block_lines = file_lines[start_idx..end_idx]
    block_start_line = start_idx + 1

    # Skip blocks without an export — they don't carry recommendation data
    next unless block_lines.any? { |l| l.strip.start_with?("export do") }

    # Collect hash_exclude field names from this block
    hash_excludes = []
    block_lines.each do |line|
      hash_excludes += line.strip.scan(/"([^"]+)"/).flatten if line.strip.start_with?("hash_exclude ")
    end

    # Collect export fields with their path values: { field_name => path_value_or_nil }
    # When a field has a 'path' declaration, hash_exclude uses the path value (the underlying
    # data key), not the export field name alias.
    export_field_paths = {}
    in_export = false
    current_field = nil

    block_lines.each do |line|
      stripped = line.strip

      if stripped.start_with?("export ") && stripped.end_with?(" do")
        in_export = true
        current_field = nil
        next
      end

      next unless in_export

      if stripped == "end"
        if current_field
          current_field = nil
        else
          in_export = false
        end
        next
      end

      if stripped.start_with?("field ")
        fname = stripped.split('"')[1]
        if fname
          export_field_paths[fname] = nil
          current_field = stripped.end_with?(" do") ? fname : nil
        end
      elsif current_field && stripped.start_with?("path ")
        path_val = stripped.split('"')[1]
        export_field_paths[current_field] = path_val if path_val
      end
    end

    export_field_names = export_field_paths.keys

    missing = []

    # Check savings fields when this is a savings-bearing block.
    # Use the effective key (path value if set, otherwise field name) to look up in hash_exclude.
    if export_field_names.include?("savings") || export_field_names.include?("savingsCurrency")
      savings_volatile.each do |f|
        effective_key = export_field_paths.key?(f) ? (export_field_paths[f] || f) : f
        missing << f unless hash_excludes.include?(effective_key)
      end
    end

    # Check conditional fields when present in the export.
    # Use the effective key so that aliased fields (e.g. field "cpuMaximum" / path "cpu_maximum")
    # are matched against what actually appears in hash_exclude.
    conditional_volatile.each do |f|
      next unless export_field_names.include?(f)
      effective_key = export_field_paths[f] || f
      missing << f unless hash_excludes.include?(effective_key)
    end

    problems << "Line #{block_start_line}: Missing from hash_exclude: #{missing.join(', ')}" if missing.any?
  end

  if problems.any?
    fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#policy)] Recommendation policy template has `validate_each` blocks with volatile fields not listed in `hash_exclude`. These fields change between runs without indicating a meaningful state change and will cause spurious incident re-triggers if not excluded:\n\n"
    fail_message += problems.join("\n")
  end

  fail_message.empty? ? false : fail_message.strip
end

### Improper Comma Spacing Test
# Return false if all comma separated items have a space between them like so: one, two, three
def policy_bad_comma_spacing?(file, file_lines)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file has improper comma spacing..."

  fail_message = ""
  file_lines.each_with_index do |line, index|
    line_number = index + 1
    line = line.strip

    # Skip image charts stuff
    next if line.include?("chxt=") || line.include?("chxs=") || line.include?("chco=") || line.include?("chdls=") || line.include?("chls=") || line.include?("chma=") || line.include?("chxr=") || line.include?("chg=") || line.include?("chf=")

    # Skip JS regex literals (e.g. /([A-Za-z,]*)/.test(str)) since commas inside character
    # classes and quantifiers are pattern syntax, not natural-language list items.
    next if line.match?(/\/[^\/]*,[^\/]*\/\.(test|match|exec|replace)\(/)

    # Strip content inside quotation marks to avoid false positives from comma-separated
    # API parameter strings (e.g. metricnames, aggregation), Google Chart data strings
    # (e.g. "chd=t:60,40|0,100"), and other string literal values. Both quote styles are
    # stripped unconditionally (rather than picking a single style based on which one(s)
    # appear on the line), so this also handles lines that mix single and double quotes
    # (e.g. ds_x['key'] + "literal,text"), which a previous either/or split-based approach
    # missed, causing commas inside the string to be misread as list separators. Double
    # quotes are stripped first so that an apostrophe inside a double-quoted string (e.g.
    # "here's a comma, and more") doesn't get mistaken for the start of a single-quoted span.
    test_line = line.gsub(/"[^"]*"/, '""').gsub(/'[^']*'/, "''")

    if test_line.include?(",") && !test_line.include?("allowed_pattern") && !test_line.include?('= ","') && !test_line.include?("(',')") && !test_line.include?('(",")') && !test_line.include?("jq(") && !test_line.include?("/,/")
      if test_line.match(/,\s{2,}/) || test_line.match(/\s,/) || test_line.match(/,[^\s]/) && !(test_line.match(/\',\'/) || test_line.match(/\",\"/) || test_line.match(/\`,\`/))
        fail_message += "\n\n" if fail_message.empty?
        fail_message += "Line #{line_number}: `" + line + "`\n\n"
      end
    end
  end

  fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#general-conventions)] Possible invalid spacing between comma-separated items found:\n\n" + fail_message + "\n\nComma separated items should be organized as follows, with a single space following each comma: apple, banana, pear" if !fail_message.empty?

  fail_message.empty? ? false : fail_message.strip
end

### Parameter Category Order Test
# Return message if parameter categories are in the wrong order
# Rules: "Policy Settings" must be first, "Incident Settings" must be last,
#        "Actions" must come after "Filters"
def policy_bad_param_category_order?(file, file_lines)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file has parameter categories in the wrong order..."

  fail_message = ""

  # Collect unique category sequence (in first-appearance order)
  in_param = false
  unique_cats = []
  file_lines.each do |line|
    stripped = line.strip

    if line.match?(/^parameter\s+"/)
      in_param = true
    end

    if in_param
      if stripped == "end"
        in_param = false
      elsif stripped.start_with?("category ")
        m = stripped.match(/category\s+"([^"]+)"/)
        if m
          cat = m[1]
          unique_cats << cat unless unique_cats.include?(cat)
        end
      end
    end
  end

  return false if unique_cats.empty?

  # Rule 1: "Policy Settings" must be first if present
  if unique_cats.include?("Policy Settings") && unique_cats.first != "Policy Settings"
    fail_message += "\"Policy Settings\" should be the first parameter category but appears after: #{unique_cats[0..unique_cats.index('Policy Settings') - 1].join(', ')}\n"
  end

  # Rule 2: "Incident Settings" must be last if present
  if unique_cats.include?("Incident Settings") && unique_cats.last != "Incident Settings"
    after = unique_cats[(unique_cats.rindex("Incident Settings") + 1)..]
    fail_message += "\"Incident Settings\" should be the last parameter category but is followed by: #{after.join(', ')}\n"
  end

  # Rule 3: "Actions" must come after "Filters" if both present
  if unique_cats.include?("Actions") && unique_cats.include?("Filters")
    if unique_cats.index("Actions") < unique_cats.index("Filters")
      fail_message += "\"Actions\" parameter category should come after \"Filters\" but appears before it.\n"
    end
  end

  fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#parameters)] Parameter categories are in the wrong order.\n\n" + fail_message if !fail_message.empty?

  fail_message.empty? ? false : fail_message.strip
end

### Summary Template Policy Name Test
# Return message if summary_template is missing {{ .policy_name }} when ds_applied_policy is present
def policy_summary_template_missing_policy_name?(file, file_lines, file_parsed)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file has a summary_template missing {{ .policy_name }}..."

  # Only applies if ds_applied_policy datasource is present
  return false unless file_lines.any? { |line| line.strip.match?(/^datasource\s+"ds_applied_policy"/) }

  # Check if summary_template uses {{ .policy_name }}
  in_summary = false
  summary_lines = []
  file_lines.each do |line|
    stripped = line.strip
    if stripped.start_with?("summary_template") && !in_summary
      in_summary = true
    end
    summary_lines << stripped if in_summary
    in_summary = false if in_summary && !stripped.start_with?("summary_template") && stripped != ""
  end

  # Simple check: does the file contain {{ .policy_name }} anywhere near summary_template?
  # Also accept {{ data.policy_name }} for templates that store policy_name in a data object
  file_text = file_lines.join("\n")
  return false if file_text.include?("{{ .policy_name }}") || file_text.include?("{{.policy_name}}")
  return false if file_text.include?("{{ data.policy_name }}") || file_text.include?("{{data.policy_name}}")

  fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#policy)] `summary_template` should include `{{ .policy_name }}` when `ds_applied_policy` is present. Example: `\"{{ with index data 0 }}{{ .policy_name }}{{ end }}: {{ len data }} Resources Found\"`"

  fail_message
end

### Outdated Links
# Return false if no outdated links are found
def policy_outdated_links?(file, file_lines, changed_files = [])
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file has any outdated links..."

  fail_message = ""

  within_datasource = false
  github_host = false
  datasource_line = nil

  file_lines.each_with_index do |line, index|
    line_number = index + 1

    if line.include?("https://image-charts.com")
      fail_message += "Line #{line_number}: Direct link to `image-charts.com` found. Please replace `https://image-charts.com/chart?` with `https://api.image-charts-auth.flexeraeng.com/ic-function?rs_org_id={{ rs_org_id }}&rs_project_id={{ rs_project_id }}&`.\n\n"
    end

    if line.start_with?("datasource ")
      within_datasource = true
      datasource_line = line_number
    end

    if within_datasource && line.start_with?("end")
      within_datasource = false
      github_host = false
    end

    if within_datasource
      github_host = true if line.strip.start_with?('host "raw.githubusercontent.com"')

      if github_host && line.strip.start_with?("path ")
        if line.include?("/policy_templates/")
          if !line.include?("/flexera-public/policy_templates/master/")
            fail_message += "Line #{datasource_line}: Datasource has outdated or incorrect Github path. Please update `path` field to point to `/flexera-public/policy_templates/master/`.\n\n"
          else
            file_path = line.split("/master/")[1].split('"')[0]

            if !File.exist?(file_path) && !changed_files.include?(file_path)
              fail_message += "Line #{datasource_line}: Datasource has invalid link to Github asset. The file `#{file_path}` does not appear to exist. Please make sure the `path` field points to a valid file.\n\n"
            end
          end
        end
      end
    end
  end

  fail_message = "Invalid links found:\n\n" + fail_message if !fail_message.empty?

  fail_message.empty? ? false : fail_message.strip
end

### Insecure HTTP Test
# Return false if all datasources use HTTPS instead of HTTP
def policy_http_connections?(file, file_lines)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file has any insecure requests not using HTTPS..."

  fail_message = ""

  within_datasource = false
  within_script = false
  within_cwf = false

  file_lines.each_with_index do |line, index|
    line_number = index + 1

    within_datasource = true if line.start_with?("datasource ")
    within_script = true if line.start_with?("script ")
    within_cwf = true if line.start_with?("define ")

    within_datasource = false if within_datasource && line.strip == "end"
    within_script = false if within_script && (line.strip == "EOS" || line.strip == "EOF")
    within_cwf = false if within_cwf && line.strip == "end"

    if within_datasource
      if line.strip.start_with?("scheme ") && line.strip.split('"')[1] == "http"
        fail_message += "Line #{line_number}: Datasource `scheme` field is configured to use insecure `http` connection instead of `https`. Please consider using `https` instead.\n\n"
      end
    end

    if within_script
      if line.include?("scheme") && line.include?(":") && line.include?("http") && !line.include?("https")
        fail_message += "Line #{line_number}: Script found where `scheme` field may be configured to use insecure `http` connection instead of `https`. Please consider using `https` instead.\n\n"
      end
    end

    if within_cwf
      if line.include?("https") && line.include?(":") && line.include?("false") && !line.include?("true")
        fail_message += "Line #{line_number}: Cloud Workflow found where `https` field may be set to `false`. Please consider using `https` instead.\n\n"
      end
    end
  end

  fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#datasources)] Insecure `http` connections found:\n\n" + fail_message if !fail_message.empty?

  fail_message.empty? ? false : fail_message.strip
end

### Master permissions test
# Return false if master permissions have been recorded for the policy
def policy_missing_master_permissions?(file, file_parsed, permissions_yaml)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file has been included in the verified permissions file..."

  fail_message = ""

  # Ignore policies with an explicit "skip_permissions" statement in their info block()
  info = file_parsed.parsed_info
  skip_permissions = ""
  skip_permissions = info[:skip_permissions] unless info.nil?

  unless skip_permissions == "true"
    # Use regex to look for blocks that have a "datasource", "request", and "auth" sections of the datasource
    # Example String:
    #   "diff --git a/cost/aws/rightsize_ec2_instances/aws_rightsize_ec2_instances.pt b/cost/aws/rightsize_ec2_instances/aws_rightsize_ec2_instances.pt\nindex 14b3236f..bf6a161d 100644\n--- a/cost/aws/rightsize_ec2_instances/aws_rightsize_ec2_instances.pt\n+++ b/cost/aws/rightsize_ec2_instances/aws_rightsize_ec2_instances.pt\n@@ -193,6 +193,16 @@ datasource \"ds_applied_policy\" do\n   end\n end\n \n+datasource \"ds_applied_policy_test_will_be_removed_later\" do\n+  request do\n+    auth $auth_flexera\n+    host rs_governance_host\n+    path join([\"/api/governance/projects/\", rs_project_id, \"/applied_policies/\", policy_id])\n+    header \"Api-Version\", \"1.0\"\n+    header \"Test\", \"True\"\n+  end\n+end\n+\n # Get region-specific Flexera API endpoints\n datasource \"ds_flexera_api_hosts\" do\n   run_script $js_flexera_api_hosts, rs_optima_host"
    regex = /datasource.*do(\s)+.*request.*do(\s)+.*auth.*([\s\S])+end([\s\+])+end/

    # First check if the PT file has been manually validated and enabled for permission generation
    pt_file_enabled = permissions_yaml["validated_policy_templates"].select { |pt| pt.include?(file) }

    if pt_file_enabled.empty? && !file.start_with?("saas/fsm/")
      # If the PT file has not been manually validated, then print an error message which will block the PR from being merged
      # This will help improve coverage as we touch more PT files
      fail_message = "Policy Template file has **not** yet been enabled for automated permission generation. Please help us improve coverage by [following the steps documented in `tools/policy_master_permission_generation/`](https://github.com/flexera-public/policy_templates/tree/master/tools/policy_master_permission_generation) to resolve this. If there are valid reasons not to enable this for this policy template, please add `skip_permissions: \"true\"` to the policy template's info() block."
    end
  end

  fail_message.empty? ? false : fail_message.strip
end

### New datasource test
# Return false if no new datasources are found.
def policy_new_datasource?(file, file_diff, permissions_yaml)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file has new datasources..."

  fail_message = ""

  # Use regex to look for blocks that have a "datasource", "request", and "auth" sections of the datasource
  # Example String:
  #   "diff --git a/cost/aws/rightsize_ec2_instances/aws_rightsize_ec2_instances.pt b/cost/aws/rightsize_ec2_instances/aws_rightsize_ec2_instances.pt\nindex 14b3236f..bf6a161d 100644\n--- a/cost/aws/rightsize_ec2_instances/aws_rightsize_ec2_instances.pt\n+++ b/cost/aws/rightsize_ec2_instances/aws_rightsize_ec2_instances.pt\n@@ -193,6 +193,16 @@ datasource \"ds_applied_policy\" do\n   end\n end\n \n+datasource \"ds_applied_policy_test_will_be_removed_later\" do\n+  request do\n+    auth $auth_flexera\n+    host rs_governance_host\n+    path join([\"/api/governance/projects/\", rs_project_id, \"/applied_policies/\", policy_id])\n+    header \"Api-Version\", \"1.0\"\n+    header \"Test\", \"True\"\n+  end\n+end\n+\n # Get region-specific Flexera API endpoints\n datasource \"ds_flexera_api_hosts\" do\n   run_script $js_flexera_api_hosts, rs_optima_host"
  regex = /datasource.*do(\s)+.*request.*do(\s)+.*auth.*([\s\S])+end([\s\+])+end/

  # First check if the PT file has been manually validated and enabled for permission generation
  pt_file_enabled = permissions_yaml["validated_policy_templates"].select { |pt| pt.include?(file) }

  if file_diff && file_diff.patch =~ regex && !pt_file_enabled.empty?
    # If the PT file has been manually validated, but there are new datasources, then print a warning message
    fail_message = "Detected new request datasource(s) in Policy Template file. Please verify the README.md has any new permissions that may be required."
  end

  fail_message.empty? ? false : fail_message.strip
end

### Console.log test
# Return false if the console.log function is never invoked in the policy template
def policy_console_log?(file, file_lines)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file has any console.log() statements..."

  # Message to return of test fails
  fail_message = ""

  file_lines.each_with_index do |line, index|
    line_number = index + 1
    # Exclude the line if it contains the specific phrase `// Excluded from console.log test.*`
    next if line.include?("// Excluded from console.log test")
    fail_message += "Line #{line_number}\n" if line.include?("console.log")
  end

  fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#scripts)] Policy Template has console.log() statements. These are used for debugging and should not be present in catalog policy templates:\n\n" + fail_message if !fail_message.empty?

  fail_message.empty? ? false : fail_message.strip
end

### verb "GET" test
# Return false if a datasource never specifies "GET" as a verb value
def policy_verb_get?(file, file_lines)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file datasources have any verb \"GET\" statements..."

  # Message to return of test fails
  fail_message = ""

  file_lines.each_with_index do |line, index|
    break if line.strip.start_with?("# Cloud Workflow")

    line_number = index + 1
    fail_message += "Line #{line_number}\n" if line.strip.start_with?("verb \"GET\"") || line.strip.start_with?("verb: \"GET\"") || line.strip.start_with?("verb 'GET'") || line.strip.start_with?("verb: 'GET'")
  end

  fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#datasources)] Policy Template has verb \"GET\" statements. The verb field defaults to this value and should only be specified for other values, such as PATCH or POST:\n\n" + fail_message if !fail_message.empty?

  fail_message.empty? ? false : fail_message.strip
end

### Summary Template Escape Character Test
# Verify that summary_template does not contain invalid escape characters like \b
def policy_summary_escape_character?(file, file_lines)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template summary_template has invalid escape characters..."

  # Message to return of test fails
  fail_message = ""

  file_lines.each_with_index do |line, index|
    break if line.strip.start_with?('# Meta Policy [alpha]') # Break out of definition when enounter meta policy code at the bottom
    next if line.strip.start_with?('#') # Skip comment lines

    line_number = index + 1

    if line.include?("summary_template")
      fail_message += "Line #{line_number}: Heredoc Found\n" if line.include?("<<-")
      fail_message += "Line #{line_number}: \\n Found\n" if line.include?('\n')
      fail_message += "Line #{line_number}: \\t Found\n" if line.include?('\t')
      fail_message += "Line #{line_number}: \\r Found\n" if line.include?('\r')
    end
  end

  fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#policy)] Policy Template summary_template contains line breaks, heredocs, or escape characters. Please remove these to avoid causing incident emails to present as raw HTML instead of as intended:\n\n" + fail_message if !fail_message.empty?

  fail_message.empty? ? false : fail_message.strip
end

### Heredoc Syntax Test
# Verify that heredocs use single quotes (<<-'EOS') instead of no quotes or double quotes
# Also check for incorrect escape sequences like \\n instead of \n
def policy_invalid_heredoc_syntax?(file, file_lines)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file has invalid heredoc syntax or escape sequences..."

  # Message to return of test fails
  fail_message = ""

  file_lines.each_with_index do |line, index|
    break if line.strip.start_with?('# Meta Policy [alpha]') # Break out of definition when enounter meta policy code at the bottom
    next if line.strip.start_with?('#') # Skip comment lines

    line_number = index + 1

    # Heredoc pattern: <<-EOS, <<-'EOS', <<-"EOS", same for EOF
    # We want ONLY <<-'EOS' or <<-'EOF'
    heredoc_regex = /<<-(?<quote>["']?)(?<tag>EOS|EOF)\k<quote>/
    line.scan(heredoc_regex).each do |match|
      quote, tag = match
      # Good form is single quote
      if quote == "'"
        # OK
      elsif quote == '"'
        fail_message += "Line #{line_number}: Heredoc \<\<-\"#{tag}\" should be changed to \<\<-'#{tag}'\n"
      elsif quote == ''
        fail_message += "Line #{line_number}: Heredoc \<\<-#{tag} should be changed to \<\<-'#{tag}'\n"
      end
    end

    # Detect improper double-escaped newlines (\\n). We want to allow single \n and disallow \\n
    # A literal sequence of two backslashes followed by n in the source line appears as \\\\n in Ruby string.
    if line.include?("\\\\n")
      # Match exactly two backslashes before n (avoid flagging triple/quadruple which may be intentional)
      line.scan(/\\\\n/).each do
        fail_message += "Line #{line_number}: Found `\\\\n` which should be `\\n`\n"
      end
    end
  end

  fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#scripts)] Policy Template has invalid heredoc syntax or escape sequences.\n\nHeredocs should use single quotes (e.g., `<<-'EOS'`) to prevent variable interpolation\n\nNewline escapes should use a single backslash (e.g., `\\n` not `\\\\n`)\n\n" + fail_message if !fail_message.empty?

  fail_message.empty? ? false : fail_message.strip
end

### Content-Type Header Casing Test
# Verify that any "Content-Type" header key found within datasources, scripts, or Cloud Workflow
# blocks uses this exact casing. Any other casing (e.g. "content-type", "Content-type",
# "cOnTeNt-TyPe") is flagged, since the policy engine only reliably overrides the default
# Content-Type value when the header key matches this exact casing.
def policy_bad_content_type_casing?(file, file_lines)
  puts Time.now.strftime("%H:%M:%S.%L") + " *** Testing whether Policy Template file has incorrectly cased \"Content-Type\" headers..."

  fail_message = ""

  within_datasource = false
  within_script = false
  within_cwf = false

  # Matches "content-type" (any casing) as a quoted string/hash key, e.g.
  # header "content-type", headers: { "content-type": ... }, "Content-type" => ...
  content_type_regex = /["']content-type["']/i

  file_lines.each_with_index do |line, index|
    line_number = index + 1

    within_datasource = true if line.start_with?("datasource ")
    within_script = true if line.start_with?("script ")
    within_cwf = true if line.start_with?("define ")

    within_datasource = false if within_datasource && line.strip == "end"
    within_script = false if within_script && (line.strip == "EOS" || line.strip == "EOF")
    within_cwf = false if within_cwf && line.strip == "end"

    next unless within_datasource || within_script || within_cwf

    line.scan(content_type_regex).each do |match|
      next if match == '"Content-Type"' || match == "'Content-Type'"
      fail_message += "Line #{line_number}: Found `#{match}` which should be cased exactly as `\"Content-Type\"`\n"
    end
  end

  fail_message = "[[Info](https://github.com/flexera-public/policy_templates/blob/master/STYLE_GUIDE.md#general-conventions)] Policy Template has a `Content-Type` header that is not cased correctly. The header key must be written exactly as `Content-Type`, since the policy engine only reliably overrides its default Content-Type value when the header key matches this exact casing:\n\n" + fail_message if !fail_message.empty?

  fail_message.empty? ? false : fail_message.strip
end
