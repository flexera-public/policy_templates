# Changelog

## v2.6.0

- Added `Include Expired Licenses` parameter to decide whether or not to report licenses that have already expired. Default option is "yes". The default option has the same behavior as previous version.

## v2.5.1

- Fixed an issue where the policy could produce an error when a license record returned by the API had a null or missing expiry date field.

## v2.5.0

- Added support for attaching CSV files to incident emails.

## v2.4.7

- Updated documentation link in policy description. Functionality unchanged.

## v2.4.6

- Updated heredocs in policy template code to conform to best practices. Functionality unchanged.

## v2.4.5

- Updated API requests to use newer Flexera API. Functionality unchanged.

## v2.4.4

- Added `doc_link` field to policy template metadata for future UI enhancements. Functionality unchanged.

## v2.4.3

- Minor code improvements to bring template in line with current standards. Functionality unchanged.

## v2.4.2

- Fixed 'Retired' status not being filtered out of the results

## v2.4.1

- Added `hide_skip_approvals` field to the info section. It dynamically controls "Skip Action Approvals" visibility.

## v2.4

- Updated policy metadata to make it more clear what Flexera service the policy is for

## v2.3

- Updated description to account for new file path in Github repository

## v2.2

- Replaced hardcoded `host` in `ds_licenses` using `f1_app_host` as base

## v2.1

- Replaced references `github.com/rightscale/policy_templates` and `github.com/flexera/policy_templates` with `github.com/flexera-public/policy_templates`

## v2.0

- initial release
