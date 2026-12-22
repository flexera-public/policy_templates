# Flexera Data

This directory contains manually-maintained reference data for the Flexera platform.

## Manually Maintained Files

### iam_roles.json

**Description:** A reference list of all Flexera platform IAM role definitions. Used by policy templates and tooling that need to validate, enumerate, or display Flexera IAM roles - for example, policies that audit IAM role assignments or generate permission reports.

**Structure:** Array of IAM role objects.

| Field | Type | Description |
| --- | --- | --- |
| `name` | string | Role identifier used in the Flexera API, e.g. `"billing_center_viewer"` |
| `category` | string | Grouping category for the role |
| `displayName` | string | Human-readable role name as shown in the Flexera UI |
| `permissions` | array of strings | Flexera IAM privileges directly granted by the role, e.g. `"optima:billing_center:index"`. Empty if no permission data is available for the role. |

**Categories:** AI Cost Management, Administer Currency Settings, Application Rationalization (AppRx), Automation, Cloud, Cloud Data and Analytics, Cloud License Management, Compliance Intelligence, Contextual Data, Data and Analytics, Data and Analytics in Optima Instance, Discovery and Inventory, Flexera One ITAM Pro, Flexera One ITAM Pro Management, Flexera One SaaS Management, IT Assets, IT Visibility, Internal Administration, Other, Platform, Platform Administration, Plugins, Procurement Center, Recommendations Hub, SCA Data Library, Self-service CloudApps, Software Bill Of Materials, Sustainability Data and Analytics, Technology Spend, Users, Workflow Automation

**Example:**

```json
[
  {
    "name": "billing_center_viewer",
    "category": "Cloud",
    "displayName": "View cloud costs",
    "permissions": [
      "optima:billing_center:index",
      "optima:billing_center:show"
    ]
  },
  {
    "name": "policy_manager",
    "category": "Automation",
    "displayName": "Policy Manager",
    "permissions": [
      "cred:credential:index",
      "cred:credential:show"
    ]
  }
]
```
