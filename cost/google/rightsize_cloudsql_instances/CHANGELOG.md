# Changelog

## v0.5.0

- Fixed an issue where underutilized Cloud SQL instances using `db-*` machine types, such as `db-perf-optimized-N-16` or `db-custom-2-8192`, were never given a downsize recommendation. The policy now uses Cloud SQL machine type data instead of Google Compute Engine machine type data.
- Added support for recommending custom machine types (`db-custom-*`) for MySQL and PostgreSQL instances.
- Recommended machine types are now always in the same Cloud SQL edition as the instance, are available in the region of the instance, and never have more vCPUs or memory than the current machine type. Shared-core machine types are no longer recommended.
- Cross-family recommendations are now limited to machine types that use the same type of storage and support the database engine of the instance.
- Fixed an issue where the recommended machine type was not always the cheapest one that met the criteria.
- Fixed an issue where an instance with no CPU or memory utilization data could be recommended a size based on the data of a previously analyzed instance.
- Fixed the "Downsize Underutilized Cloud SQL Instances" action, which now resizes the instance using the Cloud SQL API.

## v0.4.3

- Fixed HTTP request headers to use properly-cased "Content-Type" instead of "content-type" so the policy engine correctly overrides its default content type.

## v0.4.2

- Fixed an issue where the policy could fail to run when monitoring data did not include CPU or memory utilization values for a specific Cloud SQL instance.
- Fixed an issue where the incident summary for idle and underutilized Cloud SQL instances could display "NaN%" instead of a valid percentage when no instances were found to analyze.

## v0.4.1

- Added input sanitization to trim leading and trailing whitespace from string and list parameter values.

## v0.4.0

- Increased the default `Minimum Savings Threshold` from 0 to 1, so that recommendations with no meaningful savings are no longer reported by default.

## v0.3.1

- Updated the `ds_flexera_api_hosts` datasource to support an additional internal testing environment. No functional changes for existing users.

## v0.3.0

- Added error incident if no Google projects are returned by the credential, to alert users to potential permission issues.

## v0.2.5

- Fixed issue with incident table that cause policy execution to fail

## v0.2.4

- Updated documentation link in policy description. Functionality unchanged.

## v0.2.3

- Updated API call for listing Google Projects to speed up policy execution and reduce the number of paginated requests.
- Incident table no longer includes Project Number. This is not supported by the above API and only has limited utility.

## v0.2.2

- Corrected issue that would prevent meta policy from being generated correctly. Functionality unchanged.

## v0.2.1

- Updated heredocs in policy template code to conform to best practices. Functionality unchanged.

## v0.2.0

- Added support for attaching CSV files to incident emails.

## v0.1.0

- Initial release.
