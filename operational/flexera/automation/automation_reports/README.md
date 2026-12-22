# Automation Reports

## What It Does

This policy template generates reports on various aspects of automation within the Flexera One platform. The user can select to generate reports on applied policies, policy templates, and incidents. Optionally, these reports can be emailed, applied policies can be terminated, and active incidents can be resolved.

## Input Parameters

- *Email Addresses* - A list of email addresses to notify.
- *Reports* - A list of reports you wish to generate.
  - **Applied Policies** - Reports all active applied policies.
  - **Policy Templates** - Reports all uploaded policy templates.
  - **Incidents** - Reports all active policy incidents.
- *Child Policies* - Whether to include child policies/incidents in the Applied Policies and Incident reports. Child policies are created when using meta parent policies but are hidden from view in the Flexera One UI.
- *Aggregates* - Whether to include aggregates in the Applied Policies and Incident reports. Aggregates are created when a policy template is applied at the organization level across multiple projects.
- *Incident Table Rows for Email Body (#)* - The number of results to include in the incident table in the incident email. Set to '0' to not show an incident table at all, and '100000' to include all results. Does not impact attached CSV files or the incident as presented in Flexera One.
- *Attach CSV To Incident Email* - Whether or not to attach the results as a CSV file to the incident email.

## Policy Actions

- Send an email report.
- Terminate applied policy after approval.
- Resolve incident after approval.

## Prerequisites

This Policy Template uses [Credentials](https://docs.flexera.com/flexera-one/automation/automation-administration/managing-credentials-for-policy-access-to-external-systems/) for authenticating to datasources -- in order to apply this policy template you must have a Credential registered in the system that is compatible with this policy template. If there are no Credentials listed when you apply the policy template, please contact your Flexera Org Admin and ask them to register a Credential that is compatible with this policy template. The information below should be consulted when creating the credential(s).

### Credential configuration

For administrators [creating and managing credentials](https://docs.flexera.com/flexera-one/automation/automation-administration/managing-credentials-for-policy-access-to-external-systems/) to use with this policy, the following information is needed:

- [**Flexera Credential**](https://docs.flexera.com/flexera-one/automation/automation-administration/managing-credentials-for-policy-access-to-external-systems/provider-specific-credentials#flexera) (*provider=flexera*) which has the following roles:
  - `policy_viewer`
  - `policy_publisher`
  - `policy_manager`*

  \* Only required for taking action (terminating applied policies or resolving incidents); the policy will still function in a read-only capacity without these permissions.

The [Provider-Specific Credentials](https://docs.flexera.com/flexera-one/automation/automation-administration/managing-credentials-for-policy-access-to-external-systems/provider-specific-credentials) page in the docs has detailed instructions for setting up Credentials for the most common providers.

## Supported Clouds

- Flexera

## Cost

This policy template does not incur any cloud costs.
