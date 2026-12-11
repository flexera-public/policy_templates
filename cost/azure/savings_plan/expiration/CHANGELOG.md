# Changelog

## v0.4.0

- Added a `Savings Plan Retrieval Method` parameter to support Savings Plan retrieval using resource-level RBAC permissions.
- Preserved the existing billing-account retrieval method as the default for backward compatibility.

## v0.3.1

- Fixed an issue where Savings Plan orders were not retrieved due to billing profile ID mismatches.

## v0.3.0

- Added `Exclude Expired Savings Plans` parameter to optionally leave Savings Plans that have already expired out of the report.
- Added `Exclude Auto-Renewing Savings Plans` parameter to optionally leave Savings Plans that are set to renew automatically out of the report.
- Added an `Auto-Renew` column to the incident to show whether each Savings Plan is set to renew automatically.
- The incident now states how many Savings Plans were left out of the report by the new parameters.
- Fixed an issue where Savings Plans with no purchase date could show a purchase date of 1970-01-01 in the incident.

## v0.2.5

- Fixed an issue where the policy could fail to generate a report if a Savings Plan was missing a purchase date.

## v0.2.4

- Updated the `ds_flexera_api_hosts` datasource to support an additional internal testing environment. No functional changes for existing users.

## v0.2.3

- Fixed issue with incident table that cause policy execution to fail

## v0.2.2

- Updated documentation link in policy description. Functionality unchanged.

## v0.2.1

- Updated heredocs in policy template code to conform to best practices. Functionality unchanged.

## v0.2.0

- Added support for attaching CSV files to incident emails.

## v0.1.5

- Updated API requests to use newer Flexera API. Functionality unchanged.

## v0.1.4

- Updated API requests to use newer Flexera API. Functionality unchanged.

## v0.1.3

- Added `doc_link` field to policy template metadata for future UI enhancements. Functionality unchanged.

## v0.1.2

- Added `hide_skip_approvals` field to the info section. It dynamically controls "Skip Action Approvals" visibility.

## v0.1.1

- Updated `policy_set` value in metadata to `Savings Plans`. This does not affect the functionality of the policy.

## v0.1.0

- Initial Release
