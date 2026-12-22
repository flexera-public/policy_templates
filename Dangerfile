# DangerFile
# https://danger.systems/reference.html
# Tests located in .dangerfile directory

POLICY_CATEGORY_DIRS = %w[automation/ compliance/ cost/ operational/ saas/ security/].freeze

###############################################################################
# Required Libraries
###############################################################################

require 'uri'
require 'yaml'
require 'open-uri'
require 'json'
require 'net/http'

###############################################################################
# Required External Files
###############################################################################

require_relative '.dangerfile/policy_parser'
require_relative '.dangerfile/github_tests'
require_relative '.dangerfile/general_tests'
require_relative '.dangerfile/code_tests'
require_relative '.dangerfile/readme_tests'
require_relative '.dangerfile/changelog_tests'
require_relative '.dangerfile/policy_tests'

###############################################################################
# Helpers
###############################################################################

def emit_results(file, failures, warnings, messages)
  fail "### **#{file}**\n\n#{failures.join("\n\n---\n\n")}" unless failures.empty?
  warn "### **#{file}**\n\n#{warnings.join("\n\n---\n\n")}" unless warnings.empty?
  message "### **#{file}**\n\n#{messages.join("\n\n---\n\n")}" unless messages.empty?
end

###############################################################################
# File Sorting
###############################################################################

puts Time.now.strftime("%H:%M:%S.%L") + " * Sorting files for testing..."

# Create lists of files based on specific attributes for testing
# Renamed Files.
renamed_files = git.renamed_files.collect{ |r| r[:before] }
# Changed Files. Ignores renamed files to prevent errors on files that don't exist
changed_files = git.added_files + git.modified_files - renamed_files
# Changed Dangerfile
changed_dangerfiles = changed_files.select{ |file| file == "Dangerfile" || file.start_with?(".dangerfile/") }
# Changed Dot Files
changed_dot_files = changed_files.select{ |file| file.start_with?(".") && !file.start_with?(".dangerfile/") }
# Changed Config Files
config_files = ["Gemfile", "Gemfile.lock", "Rakefile", "package.json", "package-lock.json"]
changed_config_files = changed_files.select{ |file| config_files.include?(file) }
# Changed Ruby files.
changed_rb_files = changed_files.select{ |file| file.end_with?(".rb") || file == "Dangerfile" || file == "Rakefile" }
# Changed Python files.
changed_py_files = changed_files.select{ |file| file.end_with?(".py") }
# Changed Policy Template files. Ignore meta policy files.
changed_pt_files = changed_files.select{ |file| file.end_with?(".pt") && !file.include?("_meta_parent") }
# Changed Meta Policy Template files.
changed_meta_pt_files = changed_files.select{ |file| file.end_with?(".pt") && file.include?("_meta_parent") }
# When a large number of policy template files have changed in a single PR, skip the "readme not updated"
# warning since it is likely a bulk/cross-cutting change (e.g. formatting, boilerplate updates) rather than
# a change requiring individual README review.
skip_unmodified_readme_check = changed_pt_files.length > 15
# Changed README files.
changed_readme_files = changed_files.select{ |file| file.end_with?("/README.md") && POLICY_CATEGORY_DIRS.any? { |dir| file.start_with?(dir) } }
# Changed Changelog files.
changed_changelog_files = changed_files.select{ |file| file.end_with?("/CHANGELOG.md") }
# Changed MD files other than the above.
changed_misc_md_files = changed_files.select{ |file| file.end_with?(".md") && !file.end_with?("/CHANGELOG.md") && !file.end_with?("HEADER.md") && !file.end_with?("FOOTER.md") && !file.start_with?("HISTORY.md") && !(file.end_with?("/README.md") && POLICY_CATEGORY_DIRS.any? { |dir| file.start_with?(dir) }) }
# Changed JSON files.
changed_json_files = changed_files.select{ |file| file.end_with?(".json") }
# Changed YAML files.
changed_yaml_files = changed_files.select{ |file| file.end_with?(".yaml") || file.end_with?(".yml") }
# New Policy Template files. Ignore meta policy files.
new_pt_files = git.added_files.select{ |file| file.end_with?(".pt") && !file.include?("_meta_parent") }

###############################################################################
# File Loading
###############################################################################

puts Time.now.strftime("%H:%M:%S.%L") + " * Loading file-based assets..."

permissions_yaml = YAML.load_file('tools/policy_master_permission_generation/validated_policy_templates.yaml')

active_policy_url = 'https://raw.githubusercontent.com/flexera-public/policy_templates/refs/heads/master/data/active_policy_list/active_policy_list.json'
active_policy_list = JSON.parse(URI.open(active_policy_url).read)["policies"]

###############################################################################
# Github Pull Request Testing
###############################################################################

puts Time.now.strftime("%H:%M:%S.%L") + " * Testing Github pull request..."

test = github_pr_bad_title?(github); warn test if test
test = github_pr_missing_summary?(github); fail test if test
test = github_pr_missing_labels?(github); fail test if test
test = github_pr_missing_ready_label?(github); message test if test

###############################################################################
# Modified Important Files Testing
###############################################################################

puts Time.now.strftime("%H:%M:%S.%L") + " * Testing if important files were modified..."

modified_important_files = (changed_dangerfiles + changed_dot_files + changed_config_files).select{ |file| git.modified_files.include?(file) }
modified_important_files = modified_important_files.join("\n")

# Consolidate changed files into a single warning to save space
warn "### **Important Files Modified**\n\nPlease make sure these modifications were intentional and have been tested. These files are necessary for configuring the Github repository and managing automation.\n\n" + modified_important_files.strip unless modified_important_files.empty?

###############################################################################
# All Files Testing
###############################################################################

puts Time.now.strftime("%H:%M:%S.%L") + " * Testing all changed files..."

changed_files.each do |file|
  puts Time.now.strftime("%H:%M:%S.%L") + " ** Testing " + file + "..."

  warnings = []
  failures = []
  messages = []

  # Perform a basic text lint on all changed files
  # Disabled temporarily due to issues with URLs rejecting requests from Github
  # test = general_textlint?(file); warnings << test if test

  # Output final list of failures and warnings
  emit_results(file, failures, warnings, messages)
end

###############################################################################
# Ruby File Testing
###############################################################################

puts Time.now.strftime("%H:%M:%S.%L") + " * Testing all changed Ruby files..."

# Perform a lint check on changed Ruby files
changed_rb_files.each do |file|
  puts Time.now.strftime("%H:%M:%S.%L") + " ** Testing " + file + "..."

  warnings = []
  failures = []
  messages = []

  # Preread file to avoid reading it multiple times for each method
  file_lines = File.readlines(file)

  # Raise warning if outdated terminology found
  test = general_outdated_terminology?(file, file_lines); warnings << test if test

  # Raise error if code errors found
  test = code_ruby_errors?(file); failures << test if test

  # Rubocop linting currently disabled. It is *very* verbose.
  #test = code_rubocop_problems?(file); warn test if test

  # Output final list of failures and warnings
  emit_results(file, failures, warnings, messages)
end

###############################################################################
# Python File Testing
###############################################################################

puts Time.now.strftime("%H:%M:%S.%L") + " * Testing all changed Python files..."

# Perform a lint check on changed Python files
changed_py_files.each do |file|
  puts Time.now.strftime("%H:%M:%S.%L") + " ** Testing " + file + "..."

  warnings = []
  failures = []
  messages = []

  # Preread file to avoid reading it multiple times for each method
  file_lines = File.readlines(file)

  # Raise warning if outdated terminology found
  test = general_outdated_terminology?(file, file_lines); warnings << test if test

  # Raise error if code errors found
  test = code_python_errors?(file); failures << test if test

  # Output final list of failures and warnings
  emit_results(file, failures, warnings, messages)
end

###############################################################################
# JSON/YAML File Testing
###############################################################################

puts Time.now.strftime("%H:%M:%S.%L") + " * Testing all changed JSON files..."

changed_json_files.each do |file|
  puts Time.now.strftime("%H:%M:%S.%L") + " ** Testing " + file + "..."

  warnings = []
  failures = []
  messages = []

  # Preread file to avoid reading it multiple times for each method
  file_lines = File.readlines(file)

  # Raise warning if outdated terminology found
  test = general_outdated_terminology?(file, file_lines); warnings << test if test

  # Look for out of place JSON files
  test = code_json_bad_location?(file); failures << test if test

  # Lint test JSON files
  test = code_json_errors?(file); failures << test if test

  # Output final list of failures and warnings
  emit_results(file, failures, warnings, messages)
end

puts Time.now.strftime("%H:%M:%S.%L") + " * Testing all changed YAML files..."

changed_yaml_files.each do |file|
  puts Time.now.strftime("%H:%M:%S.%L") + " ** Testing " + file + "..."

  warnings = []
  failures = []
  messages = []

  # Preread file to avoid reading it multiple times for each method
  file_lines = File.readlines(file)

  # Raise warning if outdated terminology found
  test = general_outdated_terminology?(file, file_lines); warnings << test if test

  # Look for out of place YAML files
  test = code_yaml_bad_location?(file); failures << test if test

  # Lint test YAML files
  test = code_yaml_errors?(file); failures << test if test

  # Output final list of failures and warnings
  emit_results(file, failures, warnings, messages)
end

###############################################################################
# README Testing
###############################################################################

puts Time.now.strftime("%H:%M:%S.%L") + " * Testing all changed README.md files..."

# Check README.md for issues for each file
changed_readme_files.each do |file|
  puts Time.now.strftime("%H:%M:%S.%L") + " ** Testing " + file + "..."

  warnings = []
  failures = []
  messages = []

  # Preread file to avoid reading it multiple times for each method
  file_lines = File.readlines(file)
  file_diff = git.diff_for_file(file)

  # Don't run tests against deprecated READMEs
  unless readme_deprecated?(file, file_lines)
    # Run aspell spell check on file
    test = general_spellcheck?(file); warnings << test if test

    # Raise warning if outdated terminology found
    test = general_outdated_terminology?(file, file_lines); warnings << test if test

    # Raise error if the file contains any bad urls
    test = general_bad_urls?(file, file_diff); failures << test if test

    # Raise error if improper markdown is found via linter
    test = general_bad_markdown?(file); failures << test if test

    # Raise error if README is missing required sections
    test = readme_missing_sections?(file, file_lines); failures << test if test

    # Raise error if README sections are out of order
    test = readme_sections_out_of_order?(file, file_lines); failures << test if test

    # Raise error if README credentials are formatted incorrectly
    test = readme_invalid_credentials?(file, file_lines); failures << test if test

    # Raise warning if README permissions may not match policy template API calls
    test = readme_api_permission_mismatch?(file, file_lines); warnings << test if test
  end

  # Output final list of failures and warnings
  emit_results(file, failures, warnings, messages)
end

###############################################################################
# CHANGELOG Testing
###############################################################################

puts Time.now.strftime("%H:%M:%S.%L") + " * Testing all changed CHANGELOG.md files..."

# Check CHANGELOG.md for issues for each file
changed_changelog_files.each do |file|
  puts Time.now.strftime("%H:%M:%S.%L") + " ** Testing " + file + "..."

  warnings = []
  failures = []
  messages = []

  # Preread file to avoid reading it multiple times for each method
  file_lines = File.readlines(file)
  file_diff = git.diff_for_file(file)

  # Don't run tests against deprecated CHANGELOGs
  unless changelog_deprecated?(file, file_lines)
    # Raise error if the file contains any bad urls
    test = general_bad_urls?(file, file_diff); failures << test if test

    # Raise error if improper markdown is found via linter
    test = general_bad_markdown?(file); failures << test if test

    # Raise error if CHANGELOG is incorrectly formatted
    test = changelog_bad_formatting?(file, file_lines); failures << test if test
  end

  # Output final list of failures and warnings
  emit_results(file, failures, warnings, messages)
end

###############################################################################
# Misc. Markdown Testing
###############################################################################

puts Time.now.strftime("%H:%M:%S.%L") + " * Testing all changed misc MD files..."

# Check Markdown files for issues for each file
changed_misc_md_files.each do |file|
  puts Time.now.strftime("%H:%M:%S.%L") + " ** Testing " + file + "..."

  warnings = []
  failures = []
  messages = []

  # Preread file to avoid reading it multiple times for each method
  file_lines = File.readlines(file)
  file_diff = git.diff_for_file(file)

  # Run aspell spell check on file
  test = general_spellcheck?(file); warnings << test if test

  # Raise warning if outdated terminology found
  test = general_outdated_terminology?(file, file_lines); warnings << test if test

  # Raise error if the file contains any bad urls
  test = general_bad_urls?(file, file_diff); failures << test if test

  # Raise error if improper markdown is found via linter
  test = general_bad_markdown?(file); failures << test if test

  # Output final list of failures and warnings
  emit_results(file, failures, warnings, messages)
end

###############################################################################
# Policy Testing
###############################################################################

puts Time.now.strftime("%H:%M:%S.%L") + " * Testing all changed Policy Template files..."

# Check policies for issues for each file
changed_pt_files.each do |file|
  puts Time.now.strftime("%H:%M:%S.%L") + " ** Testing " + file + "..."

  # Run policy through various methods that test for problems.
  # These methods will return false if no problems are found.
  # Otherwise, they return the warning, error, or message that should be raised.
  warnings = []
  failures = []
  messages = []

  # Preread file to avoid reading it multiple times for each method
  file_parsed = PolicyParser.new
  begin
    file_parsed.parse(file)
  rescue SyntaxError, StandardError => e
    # The header is parsed as Ruby; a syntax error there would otherwise crash Danger with an unreadable message.
    # Report the Flexera Policy API result instead, since it explains the problem in context.
    api_result = policy_syntax_error?(file)
    failures << (api_result || "Unable to parse the policy template header:\n\n```text\n#{e.message.lines.first(15).join.strip}\n```")
    emit_results(file, failures, warnings, messages)
    next
  end
  file_text = File.read(file)
  file_lines = File.readlines(file)
  file_diff = git.diff_for_file(file)
  file_metadata = active_policy_list.find { |policy| policy["name"] == file_parsed.parsed_name }

  # Raise error if pull request is missing required labels for this policy template
  # Pass whether this file is genuinely new (added) vs. just modified.
  # A modified .pt file whose 'name' field was changed would otherwise appear new
  # because it won't match any entry in the active_policy_list by name.
  test = policy_missing_github_labels?(github, file, file_parsed, file_metadata, new_pt_files.include?(file)); failures << test if test

  # Raise error if policy template is missing info() block
  test = policy_missing_info_block?(file, file_parsed); failures << test if test

  # Raise error if policy template is deprecated but missing deprecated field in info() block
  test = policy_missing_deprecated_field?(file, file_parsed); failures << test if test

  # Raise warning if deprecated policy template is missing ## Deprecated section in README
  test = policy_readme_missing_deprecated_section?(file, file_parsed); warnings << test if test

  # Raise error if policy template changed but changelog has not been
  test = policy_unmodified_changelog?(file, changed_changelog_files); failures << test if test

  # Raise error if policy template and changelog do not have matching version numbers
  test = policy_changelog_mismatch?(file, file_parsed); failures << test if test

  # Check policy template syntax using the Flexera Policy API. Only raise error if there is a syntax error.
  test = policy_syntax_error?(file); failures << test if test

  # Don't run remaining tests against deprecated policy templates
  unless policy_deprecated?(file, file_parsed)
    # Raise error if policy is not in a valid directory within the repo directory structure
    test = policy_bad_directory?(file); failures << test if test

    # Raise warning if policy changed but readme has not been.
    # Skipped when > 15 policy template files have changed in the PR (see skip_unmodified_readme_check above).
    rd_test = skip_unmodified_readme_check ? nil : policy_unmodified_readme?(file, changed_readme_files); warnings << rd_test if rd_test

    # Raise error if policy template name does not match name in README file
    test = policy_readme_correct_name?(file, file_parsed); failures << test if test

    # Raise error if policy template is not in the master permissions file.
    # Raise warning if policy template is in this file, but datasources have been added.
    # Only raise the above warning if the more general warning about updating the README doesn't exist.
    test = policy_missing_master_permissions?(file, file_parsed, permissions_yaml); failures << test if test

    # Skip the new datasource test if this is a new policy template
    unless new_pt_files.include?(file)
      ds_test = policy_new_datasource?(file, file_diff, permissions_yaml); warnings << ds_test if ds_test && !test && !rd_test
    end

    # Raise error if policy template filename/path contains any uppercase letters
    test = policy_bad_filename_casing?(file); failures << test if test

    # Raise error if policy template short_description is missing valid README link
    test = policy_bad_readme_link?(file, file_parsed); failures << test if test

    # Raise warning if policy template short_description is missing a link to docs.flexera.com
    test = policy_short_description_missing_docs_link?(file, file_parsed); warnings << test if test

    # Raise message if policy template won't be published.
    # Skipped when > 15 policy template files have changed in the PR (see skip_unmodified_readme_check above).
    test = skip_unmodified_readme_check ? nil : policy_unpublished?(file, file_parsed); messages << test if test

    # Raise warning if policy template's name has changed
    test = policy_name_changed?(file, file_diff); warnings << test if test

    # Raise warning if outdated terminology found
    test = general_outdated_terminology?(file, file_lines); warnings << test if test

    # Raise error if the file contains any bad urls
    test = general_bad_urls?(file, file_diff); failures << test if test

    # Raise warning if policy template contains invalid indentation
    test = policy_bad_indentation?(file, file_lines); warnings << test if test

    # Raise error if policy template contains multiple blank lines
    test = policy_consecutive_empty_lines?(file, file_lines); failures << test if test

    # Raise errors or warnings if defunct metadata is found
    test = policy_defunct_metadata?(file, file_lines); failures << test if test

    # Raise errors or warnings if bad metadata is found
    %w[name short_description long_description doc_link category default_frequency severity].each do |field|
      test = policy_bad_metadata?(file, file_parsed, field); failures << test if test
    end
    info_metadata_bad = policy_bad_metadata?(file, file_parsed, "info")
    failures << info_metadata_bad if info_metadata_bad

    # Raise errors if policy category is wrong
    test = policy_wrong_category_for_directory?(file, file_parsed); failures << test if test

    # Raise errors or warnings if bad info block metadata is found
    unless info_metadata_bad
      # Test for missing fields
      info_test = policy_missing_info_field?(file, file_parsed, "version"); failures << info_test if info_test
      info_test = policy_missing_info_field?(file, file_parsed, "provider"); failures << info_test if info_test
      info_test = policy_missing_info_field?(file, file_parsed, "service"); warnings << info_test if info_test
      info_test = policy_missing_info_field?(file, file_parsed, "policy_set"); warnings << info_test if info_test
      info_test = policy_missing_info_field?(file, file_parsed, "hide_skip_approvals"); warnings << info_test if info_test

      # Test for invalidly abbreviated fields
      info_test = policy_abbreviated_info_field?(file, file_parsed); failures << info_test if info_test
    end

    # Raise error if policy template version number does not use semantic versioning
    test = policy_nonsemantic_version?(file, file_parsed); failures << test if test

    # Raise error if there is a mismatch between the policy template's credentials and the README
    test = policy_readme_missing_credentials?(file, file_lines); failures << test if test

    # Raise error if policy template sections are out of order
    test = policy_sections_out_of_order?(file, file_lines); failures << test if test

    # Raise error of code blocks exist in policy template that aren't used anywhere
    %w[parameter credentials pagination datasource script escalation define].each do |block_type|
      test = policy_orphaned_blocks?(file, file_lines, block_type); failures << test if test
    end

    # Raise error if policy template blocks are not grouped together by type
    test = policy_blocks_ungrouped?(file, file_lines); failures << test if test

    # Report on missing policy template section comments
    %w[parameter credentials pagination datasource policy escalation cwf].each do |section|
      test = policy_missing_section_comments?(file, file_text, section); failures << test if test
    end

    # Report on code blocks with their names in single quotes, bad names, and incorrect field order
    %w[parameter credentials pagination datasource script policy escalation].each do |block_type|
      test = policy_block_name_single_quotes?(file, file_lines, block_type); failures << test if test
      test = policy_bad_block_name?(file, file_lines, block_type); failures << test if test
      test = policy_block_fields_incorrect_order?(file, file_lines, block_type); failures << test if test
    end

    # Report on invalid/deprecated code blocks
    test = policy_deprecated_code_blocks?(file, file_lines, "permission"); warnings << test if test
    test = policy_deprecated_code_blocks?(file, file_lines, "resources"); warnings << test if test

    # Report on missing fields in code blocks
    fields_to_check = [
      { block: "parameter", fields: ["type", "category", "label", "description"] },
      { block: "credentials", fields: ["schemes", "tags", "label", "description"] },
      { block: "escalation", fields: ["automatic", "label", "description"] }
    ]

    fields_to_check.each do |item|
      item[:fields].each do |field|
        test = policy_block_missing_field?(file, file_lines, item[:block], field); failures << test if test
      end
    end

    # Raise warning, not error, if parameter block is missing a default field.
    # This is because there are occasionally legitimate reasons to not have a default
    test = policy_block_missing_field?(file, file_lines, "parameter", "default")

    if test
      warnings << test + "\n\nWhile not required, it is recommended that every parameter have a default value unless user input for that parameter is required and too specific for any default value to make sense"
    end

    # Raise warning, not error, if a datasource and the script it calls have mismatched names.
    # Warning because there are occasionally legitimate reasons to do this.
    test = policy_ds_js_name_mismatch?(file, file_lines); warnings << test if test

    # Raise error if run_script statements with incorrect parameter ordering are found
    test = policy_run_script_incorrect_order?(file, file_lines); failures << test if test

    # Raise error if recommendation policy template is missing required export fields
    test = policy_missing_recommendation_fields?(file, file_lines, file_parsed, "required"); failures << test if test

    # Raise warning if recommendation policy template is missing recommended export fields
    test = policy_missing_recommendation_fields?(file, file_lines, file_parsed, "recommended"); warnings << test if test

    # Raise warning if recommendation policy template is missing required hash_exclude fields
    test = policy_missing_hash_excludes?(file, file_lines, file_parsed); warnings << test if test

    # Raise error if policy template has outdated links
    test = policy_outdated_links?(file, file_lines, changed_files); failures << test if test

    # Raise warning if policy template has any datasources using http instead of https
    test = policy_http_connections?(file, file_lines); warnings << test if test

    # Raise warning if improper spacing between comma-separated items found
    test = policy_bad_comma_spacing?(file, file_lines); warnings << test if test

    # Raise warning if parameter categories are in the wrong order
    test = policy_bad_param_category_order?(file, file_lines); warnings << test if test

    # Raise warning if summary_template is missing {{ .policy_name }} when ds_applied_policy is present
    test = policy_summary_template_missing_policy_name?(file, file_lines, file_parsed); warnings << test if test

    # Raise warning if heredoc or escape characters are found in policy summary_template field
    test = policy_summary_escape_character?(file, file_lines); warnings << test if test

    # Raise error if policy template has console.log() statements
    test = policy_console_log?(file, file_lines); failures << test if test

    # Raise error if policy template has verb "GET" statements
    test = policy_verb_get?(file, file_lines); failures << test if test

    # Raise error if policy template has invalid heredoc syntax or escape sequences
    test = policy_invalid_heredoc_syntax?(file, file_lines); failures << test if test

    # Raise error if policy template has a "Content-Type" header that is not cased correctly
    test = policy_bad_content_type_casing?(file, file_lines); failures << test if test

    # Raise warning if the README permissions may not match policy template API calls.
    # Only run if the README for this policy template is not itself being tested to avoid duplicate warnings.
    pt_readme_file = File.join(File.dirname(file), "README.md")
    if File.exist?(pt_readme_file) && !changed_readme_files.include?(pt_readme_file)
      pt_readme_lines = File.readlines(pt_readme_file)
      test = readme_api_permission_mismatch?(pt_readme_file, pt_readme_lines); warnings << test if test
    end
  end

  # Output final list of failures and warnings
  emit_results(file, failures, warnings, messages)
end

###############################################################################
# Meta Policy Testing
###############################################################################

puts Time.now.strftime("%H:%M:%S.%L") + " * Testing all changed Meta Parent Policy Template files..."

# Check meta policy templates for issues for each file
changed_meta_pt_files.each do |file|
  puts Time.now.strftime("%H:%M:%S.%L") + " ** Testing " + file + "..."

  # Run meta policy template through various methods that test for problems.
  # These methods will return false if no problems are found.
  # Otherwise, they return the warning or error message that should be raised.
  warnings = []
  failures = []
  messages = []

  # Check meta policy template syntax using the Flexera Policy API. Only raise error if there is a syntax error.
  test = policy_syntax_error?(file, "meta"); failures << test if test

  # Output final list of failures and warnings
  emit_results(file, failures, warnings, messages)
end
