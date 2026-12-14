# Flexera Automation Applied Policy Permissions

## What It Does

This policy template gathers every applied policy across all projects in the Flexera organization, determines which of them were applied from the Flexera Automation Catalog, and reports the Flexera permissions needed by a Flexera service account to support those catalog policies. It also reports the applied policies that are not from the catalog, since their permission requirements are unknown and should be checked manually.

Up to three separate incidents are raised:

- *Flexera Permissions Needed For Catalog Policies* - The Flexera permissions/roles needed to support the catalog policies, whether each is required or optional, and which policy templates need it. This includes the permissions of the child policies managed by any meta parent policies.
- *Additional Flexera Permissions Needed For Meta Parent Policies* - Only raised if meta parent policies are applied. The additional permissions meta parent policies need in general, and whether each would still be needed without the meta parent policies. This makes it clear when a permission is only needed because of meta parent policies.
- *Applied Policies To Check Manually* - Applied policies that could not be matched to permission data, along with the reason for each.

## How It Works

- The list of projects in the organization is obtained using the [Flexera IAM API](https://developer.flexera.com/docs/api/iam/v1/), and the applied policies in each project are obtained using the [Flexera Policy API](https://reference.rightscale.com/governance-policies/).
- An applied policy is considered a catalog policy if it was applied from a template published by Flexera whose name is present in the [Active Policy List JSON file](https://github.com/flexera-public/policy_templates/blob/master/data/active_policy_list/active_policy_list.json).
- The permissions for each catalog policy are looked up in the [Master Policy Permissions List](https://github.com/flexera-public/policy_templates/blob/master/data/policy_permissions_list/master_policy_permissions_list.json). Only Flexera permissions are reported. A permission is marked `Required` if any catalog policy requires it, and `Optional` if it is only needed for taking action or for specific features. Optional permissions include a note explaining when they are needed.
- Policies applied across the whole organization (aggregates) are only counted once.

### Meta Parent Policies

Meta parent policies are handled differently than other catalog policies:

- Child policies created by meta parent policies are not analyzed individually. Instead, the permissions of the child policy template the meta parent manages are used.
- The permissions needed by meta parent policies in general are reported in their own list, since a meta parent policy needs to create, update, and delete child policies, read policy templates and incidents, and read Flexera CCO billing data. These are `policy_manager`, `policy_viewer`, and `billing_center_viewer`. For each one, the list shows whether it would still be needed if no meta parent policies were applied (required by other catalog policies, only optionally needed by them, or not needed at all). A service account supporting meta parent policies needs the permissions from both lists. See the [Meta Policies README](https://github.com/flexera-public/policy_templates/blob/master/README_META_POLICIES.md) for more information.

### Policies To Check Manually

The following applied policies are reported for manual review:

- Policies that were not applied from a published catalog template.
- Policies applied from a published template that is not in the Flexera catalog, such as a template published to the organization's own catalog or a catalog other than the Flexera one.
- Flexera catalog policies for which no permission data is available in the Master Policy Permissions List.

This policy template itself is never listed unless it was applied from a catalog policy.

## Input Parameters

- *Email Addresses* - A list of email addresses to notify.
- *Incident Table Rows for Email Body (#)* - The number of results to include in the incident table in the incident email. Set to '0' to not show an incident table at all, and '100000' to include all results. Does not impact attached CSV files or the incident as presented in Flexera One.
- *Attach CSV To Incident Email* - Whether or not to attach the results as a CSV file to the incident email.

## Policy Actions

- Send an email report

## Prerequisites

This Policy Template uses [Credentials](https://docs.flexera.com/flexera-one/automation/automation-administration/managing-credentials-for-policy-access-to-external-systems/) for authenticating to datasources -- in order to apply this policy template you must have a Credential registered in the system that is compatible with this policy template. If there are no Credentials listed when you apply the policy template, please contact your Flexera Org Admin and ask them to register a Credential that is compatible with this policy template. The information below should be consulted when creating the credential(s).

- [**Flexera Credential**](https://docs.flexera.com/flexera-one/automation/automation-administration/managing-credentials-for-policy-access-to-external-systems/provider-specific-credentials#flexera) (*provider=flexera*) which has the following roles:
  - `policy_viewer`

The credential must be able to list the projects in the organization and view the applied policies in each of them. Applied policies in projects the credential cannot access will not be included in the report.

The [Provider-Specific Credentials](https://docs.flexera.com/flexera-one/automation/automation-administration/managing-credentials-for-policy-access-to-external-systems/provider-specific-credentials) page in the docs has detailed instructions for setting up Credentials for the most common providers.

## Supported Clouds

- Flexera

## Cost

This policy template does not incur any cloud costs.
