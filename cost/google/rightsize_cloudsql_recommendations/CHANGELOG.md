# Changelog

## v0.6.4

- Fixed an issue where the policy template failed with an error and produced no incidents whenever Google returned Cloud SQL recommendations. Recommendations are now correctly matched to their Cloud SQL instances.
- Fixed the current and recommended instance sizes not being populated for underutilized Cloud SQL instances.
- Fixed the "Downsize Underutilized Cloud SQL Instances" action, which previously could not resize Cloud SQL instances. It now changes the instance tier and waits for the resize to complete.
- Corrected the service listed for this policy template to SQL.

## v0.6.3

- Fixed HTTP request headers to use properly-cased "Content-Type" instead of "content-type" so the policy engine correctly overrides its default content type.

## v0.6.2

- Fixed an issue where an instance that was recommended for both stopping (idle) and downsizing (underutilized) at the same time could be incorrectly reported in both incidents instead of only the idle one, resulting in duplicated savings being counted for that instance.

## v0.6.1

- Added input sanitization to trim leading and trailing whitespace from string and list parameter values.

## v0.6.0

- Increased the default `Minimum Savings Threshold` from 0 to 1, so that recommendations with no meaningful savings are no longer reported by default.

## v0.5.1

- Updated the `ds_flexera_api_hosts` datasource to support an additional internal testing environment. No functional changes for existing users.

## v0.5.0

- Added error incident if no Google projects are returned by the credential, to alert users to potential permission issues.

## v0.4.5

- Fixed issue with incident table that cause policy execution to fail

## v0.4.4

- Updated documentation link in policy description. Functionality unchanged.

## v0.4.3

- Updated API call for listing Google Projects to speed up policy execution and reduce the number of paginated requests.
- Incident table no longer includes Project Number. This is not supported by the above API and only has limited utility.

## v0.4.2

- Updated heredocs in policy template code to conform to best practices. Functionality unchanged.

## v0.4.1

- Policy now only fetches active recommendations from Google Cloud Recommender API.

## v0.4.0

- Added support for attaching CSV files to incident emails.

## v0.3.0

- Fixed escalation that erroneously referred to 'VM' instead of 'Cloud SQL'
- Updated escalation descriptions/parameters to be more specific

## v0.2.4

- Updated API requests to use newer Flexera API. Functionality unchanged.

## v0.2.3

- Updated meta policy code to use newer Flexera API. Functionality unchanged.

## v0.2.2

- Updated API requests to use newer Flexera API. Functionality unchanged.

## v0.2.1

- Added `doc_link` field to policy template metadata for future UI enhancements. Functionality unchanged.

## v0.2.0

- Added support for filtering system and Google Apps Script projects from the results.

## v0.1.2

- Added `hide_skip_approvals` field to the info section. It dynamically controls "Skip Action Approvals" visibility.

## v0.1.1

- Fixed issue with numeric currency values sometimes showing 'undefined' instead of currency separators

## v0.1.0

- Initial release
