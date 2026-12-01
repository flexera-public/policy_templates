# Changelog

## v2.0.8

- Updated API requests to use the newer Flexera IAM API instead of the deprecated GRS API. Functionality unchanged.

## v2.0.7

- Fixed an issue where the weekly and monthly spend change percentages could show an invalid value when there was no prior period spend to compare against.

## v2.0.6

- Added input sanitization to trim leading and trailing whitespace from string and list parameter values.
- Added a link to docs.flexera.com in the `short_description`.

## v2.0.5

- Updated heredocs in policy template code to conform to best practices. Functionality unchanged.

## v2.0.4

- Updated API requests to use newer Flexera API. Functionality unchanged.

## v2.0.3

- Added `doc_link` field to policy template metadata for future UI enhancements. Functionality unchanged.

## v2.0.2

- Fixed issue with numeric currency values sometimes showing 'undefined' instead of currency separators

## v2.0.1

- Minor code improvements to conform with current standards. Functionality unchanged.

## v2.0.0

- Updated policy to use internal Flexera API for generating charts. Policy functionality is unchanged.
- Policy now requires a valid Flexera credential

## v1.7

- Updated policy metadata to make it more clear what Flexera service the policy is for

## v1.6

- Updated policy to use new source for currency information. Policy functionality is unchanged.

## v1.5

- Updated policy metadata to ensure that it does not publish to the catalog

## v1.4

- Replaced references `github.com/rightscale/policy_templates` and `github.com/flexera/policy_templates` with `github.com/flexera-public/policy_templates`

## v1.3

- Modified escalation label and description for consistency
- Added incident resource table

## v1.2

- Fix case when no exclude parameter is used

## v1.1

- Exclude Orgs by ID added.

## v1.0

- Initial Release.
