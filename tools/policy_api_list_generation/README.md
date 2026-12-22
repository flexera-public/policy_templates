# Policy API List Generator

A script that extracts and catalogs all REST API calls made by Policy Templates across the repository. This generates a comprehensive dataset of API endpoints, methods, and services used by each policy.

## Overview

The Policy API List Generator parses all Policy Template (`.pt`) files and extracts:

- API endpoints and their methods (GET, POST, etc.)
- Which service each API call targets (AWS, Azure, GCP, Flexera, etc.)
- Fields extracted from API responses
- Policy metadata (name, version, file path)

The output provides visibility into all external API dependencies across the entire policy catalog.

## Usage

Run the script from the `tools/policy_api_list_generation` directory:

```sh
cd tools/policy_api_list_generation
python3 policy_api_list_generator.py
```

Or from the repository root:

```sh
python3 tools/policy_api_list_generation/policy_api_list_generator.py
```

The script will:

1. Download the [Flexera OpenAPI spec](https://raw.githubusercontent.com/flexera-public/unified-openapi/refs/heads/main/openapi3.json) (see [Flexera Roles](#flexera-roles))
1. Read the active policy list from `data/active_policy_list/active_policy_list.json`
1. Parse each policy template to extract API calls
1. Generate output files in `data/policy_api_list/`:
   - `policy_api_list.json` - Complete dataset in JSON format
   - `policy_api_list.csv` - Complete dataset in CSV format

Options:

- `--output-dir DIR` - Write the output files to `DIR` instead of `data/policy_api_list/`.
- `--verbose`, `-v` - Print per-policy progress and warning details.
- `--openapi-spec URL_OR_FILE` - Use a different copy of the Flexera OpenAPI spec (a URL or local file).
- `--no-openapi` - Do not load the OpenAPI spec; use only `data/flexera_api_permissions.json`.

## Output Format

### Fields

Each API call record contains the following fields:

- `policy_name` - Name of the policy template
- `policy_file` - Path to the policy template file
- `policy_version` - Version of the policy template
- `datasource_name` - Name of the datasource making the request (e.g., `ds_org_accounts`)
- `api_service` - Which service the API targets (AWS, Azure, Flexera, GCP, etc.)
- `method` - HTTP method (GET, POST, PUT, DELETE, PATCH)
- `endpoint` - Full API endpoint URL with variable placeholders
- `operation` - Human-readable operation name extracted from the endpoint and method
- `field` - Field extracted from the API response (if any)

### Operation Field

The `operation` field provides a human-readable description of what operation is being performed. It is extracted from:

**AWS**: X-Amz-Target header or URL path

- `ListAccounts` - from `X-Amz-Target: AWSOrganizationsV20161128.ListAccounts`
- `ListPolicies` - from `X-Amz-Target: AWSOrganizationsV20161128.ListPolicies`

**Azure**: Resource type from URL path + HTTP method

- `List Virtual Network Gateways` - from GET `/providers/Microsoft.Network/virtualNetworkGateways`
- `List Virtual Machines` - from GET `/providers/Microsoft.Compute/virtualMachines`
- `List Subscriptions` - from GET `/subscriptions`

**Flexera**: Resource from URL path + HTTP method

- `List Applied Policies` - from GET `/policy/v1/.../applied-policies`
- `Get Billing Centers` - from GET `/analytics/.../billing_centers`

**GCP**: Operation from URL path (often uses `:operation` pattern)

- `Search` - from `/v3/projects:search`
- `List Projects` - from GET `/v3/projects`

**Other services**: Resource name extracted from URL path combined with HTTP method

The operation name uses proper capitalization and handles camelCase, snake_case, and kebab-case resource names.

### Endpoint Format

Endpoints use curly braces `{}` to denote variables and placeholders:

- Policy language constructs: `{rs_optima_host}`, `{rs_governance_host}`, `{flexera_api_host}`
- Path variables: `{org}`, `{project}`, `{subscription}`, `{id}`
- Dynamic segments: `{dynamic}`

**Example endpoints:**

- https[]():\/\/{rs_optima_host}/analytics/orgs/{org}/billing_centers
- https[]():\/\/{flexera_api_host}/policy/v1/orgs/{org}/projects/{project}/applied-policies
- https[]():\/\/management.azure.com/subscriptions/{subscription}/providers/Microsoft.Compute/
- https[]():\/\/ec2.us-east-1.amazonaws.com/

## Supported Services

The script automatically detects and categorizes API calls to:

- **Flexera** - Flexera platform APIs (Optima, Governance, Policy, FlexNet Manager)
- **AWS** - Amazon Web Services APIs
- **Azure** - Microsoft Azure APIs (including Storage)
- **GCP** - Google Cloud Platform APIs
- **GitHub** - GitHub APIs and raw content
- **Oracle** - Oracle Cloud Infrastructure APIs
- **Turbonomic** - Turbonomic (IBM) APIs
- **Microsoft Graph** - Microsoft Graph API
- **ServiceNow** - ServiceNow APIs
- **Okta** - Okta identity APIs
- **Databricks** - Databricks workspace APIs
- **Spot by NetApp** - Spot optimization APIs
- **Alibaba Cloud** - Alibaba Cloud APIs
- **VMware Aria** - VMware Aria (CloudHealth) APIs
- **Apptio Cloudability** - Apptio Cloudability FinOps APIs
- **Snowflake** - Snowflake Data Cloud APIs
- **Datadog** - Datadog monitoring and observability APIs
- **PagerDuty** - PagerDuty incident management APIs
- **Jira** - Atlassian Jira project management APIs
- **Slack** - Slack messaging APIs
- **Zoom** - Zoom video conferencing APIs
- **Workday** - Workday HCM and finance APIs
- **SolarWinds** - SolarWinds Orion platform APIs
- **Qualys** - Qualys cloud security APIs
- **Tenable** - Tenable cloud security APIs
- **CrowdStrike** - CrowdStrike Falcon platform APIs
- **Lacework** - Lacework cloud security APIs
- **Unknown** - Dynamic or placeholder endpoints

## Data Files

The script loads several lookup tables from JSON files in the `data/` subdirectory. These files can be extended without modifying the Python script itself.

| File | Description |
| --- | --- |
| `data/service_patterns.json` | Maps service names (AWS, Azure, GCP, etc.) to lists of URL regex patterns used to identify which cloud provider an API call targets. Add new patterns here when new services or endpoint domains are encountered. |
| `data/aws_service_map.json` | AWS service mappings: `host_to_service` maps first-subdomain of an AWS hostname to its IAM service prefix; `version_to_service` maps API version date strings to service prefixes; `query_action_services` is the list of services that use the query-action (`?Action=`) API style. |
| `data/gcp_service_map.json` | Maps GCP API hostnames (e.g., `compute.googleapis.com`) to their IAM service prefix (e.g., `compute`). |
| `data/gcp_recommender_permissions.json` | Maps GCP Recommender type IDs (e.g., `google.compute.instance.IdleResourceRecommender`) to their required IAM permission string. Add new recommender types here as Google releases them. |
| `data/gcp_cwf_permissions.json` | Nested permission table for GCP Compute Engine operations performed via Cloud Workflow (CWF) `http_*` calls on resource selfLinks. Structure: `resource → HTTP method → action suffix → IAM permission`. |
| `data/azure_sub_resource_permissions.json` | Maps Azure ARM sub-resource path suffixes (e.g., `agentPools`, `databases`) to their ARM RBAC permission strings. Used when the full ARM path has no `/providers/` segment but ends with a recognizable sub-resource. |
| `data/flexera_api_permissions.json` | Maps Flexera API calls (HTTP method plus a path regex) to the Flexera IAM permission(s) they require. Rules are evaluated in order and the first match wins. |

### Flexera Roles

For Flexera API calls, the `permission` field contains the name of the Flexera IAM role needed to make the call rather than a permission. This helps determine which roles to assign to a service account and keeps policy template READMEs accurate.

Each rule in `data/flexera_api_permissions.json` lists the required `permissions`. The script resolves them against the role definitions in [`data/flexera/iam_roles.json`](../../data/flexera/README.md) and selects the role with the fewest permissions that grants all of them. If no single role grants all of them, or a pair of roles together grants fewer permissions than the smallest single role that does, the pair is reported as a comma-separated string such as `billing_center_admin, iam_admin` (for example, the billing center access rule APIs need both `iam:access_rule:*` and `optima:access_rule:*` permissions). A rule can set `role` to pin a specific role when the least-privileged match is not the sensible choice; the script fails with an error if a pinned role does not grant the listed permissions, or if no role or pair of roles grants them.

The [Flexera OpenAPI spec](https://raw.githubusercontent.com/flexera-public/unified-openapi/refs/heads/main/openapi3.json) is the source of truth where it lists permissions. Its operation descriptions include "Required security scopes" lines; for any call whose method and path match an operation with such a line, those permissions (all of them are required, `common:*` scopes excluded) are resolved to a role instead of the rule's permissions. `data/flexera_api_permissions.json` is the fallback for operations the spec does not cover or does not annotate, which is most of them, and it supplies pinned roles. The spec is also used to resolve runtime-built paths when no rule matches. If the spec cannot be downloaded, the script prints a warning and uses only the rules file. When the two sources disagree, the script prints a warning and uses the spec. A rule can set `spec_override` to a reason string to keep its own permissions instead; the script then only prints a note. The billing upload rules do this because the spec also requires `optima:bill_connect:*`, which only the 207-permission `enterprise_manager` role holds, and this has not been verified against a live org.

A rule with an empty `permissions` list means the call needs no Flexera One IAM role, so its `permission` is null. This is used for unauthenticated calls (the `api.xe-auth.flexeraeng.com` currency conversion API) and for no-op requests. If such a rule also sets `role`, that text is reported as-is. The FlexNet Manager SOAP API (`slo.app.flexera.com`) uses this to report the `Web Service` role, which is a FlexNet Manager role rather than a Flexera One IAM role.

Flexera API paths that are assembled at runtime are resolved before matching:

- Paths built with `join([...])` or `+` in Cloud Workflow `http_request` calls (for example `href: $href`) are rebuilt as path templates. Where the value comes from a datasource field such as `href`, every datasource that can populate that field is considered, and only the candidate paths that match a rule are kept.
- A `verb: $verb` variable is expanded to each HTTP method assigned to it in the `define` block.
- `val(iter_item, "host")` and `val(iter_item, "path")` in an authenticated Flexera datasource are resolved from the script that builds the iterated list.
- Calls whose host is a Kubecost or S3 endpoint set by a parameter are attributed to those services instead of Flexera.

Flexera API calls that still match no rule have a null `permission`.

## Automated Workflow

There is an [automated workflow](https://github.com/flexera-public/policy_templates/actions/workflows/generate-policy-api-list.yaml) that runs every time a push to the default branch is made. Whenever there are changes resulting from running the script, a new PR is created and can be approved by the Policy Template Maintainers.

## Requirements

- Python 3.x
- No additional dependencies required (uses Python standard library)
- Network access to download the Flexera OpenAPI spec (optional; without it only the rules file is used)

## Technical Details

The script:

1. Parses policy template datasources with `request` blocks
1. Extracts host, path, query parameters, and body parameters
1. Handles JavaScript request scripts for dynamic endpoint construction
1. Resolves parameter references and variable patterns
1. Identifies API services based on hostname patterns
1. Formats endpoints with standardized variable placeholders
1. Deduplicates and organizes output by policy

The parser handles complex patterns including:

- Multiple nested datasources
- JavaScript-based request construction
- Dynamic host resolution (e.g., `val($ds_flexera_api_hosts, "flexera")`)
- Parameter references and variable substitution
- Array and object access patterns in scripts
