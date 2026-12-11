# Azure Expiring Savings Plans

## What It Does

This Policy Template obtains a list of all Savings Plans in the Azure estate and reports on any that have expired or are set to expire within a user-specified number of days. An email is sent containing a list of the offending Savings Plans.

## How It Works

- The policy supports two methods for retrieving Azure Savings Plans:
  - Billing Account (default): Retrieves Savings Plans through Azure billing accounts and billing profiles, where applicable.
  - Resource RBAC: Retrieves only Savings Plans that the configured Azure credential has permission to access.
- The policy then compares the `properties.expiryDateTime` field of each Savings Plan to today's date to determine how many days from expiration each Savings Plan is.
- The policy uses the `properties.renew` field of each Savings Plan to determine whether it is set to renew automatically.
- Savings Plans that have already expired, or that are set to renew automatically, are optionally excluded from the results based on user-specified parameters.
- The policy then raises an incident with a list of any Savings Plans set to expire in fewer days than the user specified via the `Days Until Expiration` parameter.

## Input Parameters

- *Email Addresses* - Email addresses of the recipients you wish to notify when new incidents are created.
- *Azure Endpoint* - The endpoint to send Azure API requests to. Recommended to leave this at default unless using this policy with Azure China.
- *Days Until Expiration* - The number of days before the Azure Savings Plan expires. All Savings Plans set to expire in fewer days than the specified value will be included in the report.
- *Exclude Expired Savings Plans* - Whether or not to exclude Savings Plans that have already expired. If `Days Until Expiration` is set to '0' and this is set to 'Yes', the policy will not report any Savings Plans.
- *Exclude Auto-Renewing Savings Plans* - Whether or not to exclude Savings Plans that are set to renew automatically (Renewal set to 'Yes' in the Azure portal).
- *Attach CSV To Incident Email* - Whether or not to attach the results as a CSV file to the incident email.
- *Incident Table Rows for Email Body (#)* - The number of results to include in the incident table in the incident email. Set to '0' to not show an incident table at all, and '100000' to include all results. Does not impact attached CSV files or the incident as presented in Flexera One.

## Policy Actions

- Sends an email notification

## Prerequisites

This Policy Template uses [Credentials](https://docs.flexera.com/flexera-one/automation/automation-administration/managing-credentials-for-policy-access-to-external-systems/) for authenticating to datasources -- in order to apply this policy template you must have a Credential registered in the system that is compatible with this policy template. If there are no Credentials listed when you apply the policy template, please contact your Flexera Org Admin and ask them to register a Credential that is compatible with this policy template. The information below should be consulted when creating the credential(s).

### Credential configuration

For administrators [creating and managing credentials](https://docs.flexera.com/flexera-one/automation/automation-administration/managing-credentials-for-policy-access-to-external-systems/) to use with this policy, the following information is needed:

- [**Azure Resource Manager Credential**](https://docs.flexera.com/flexera-one/automation/automation-administration/managing-credentials-for-policy-access-to-external-systems/provider-specific-credentials#azure-resource-manager) (*provider=azure_rm*) which has the following permissions:
  - Billing Account (Default):
    - `Microsoft.Billing/billingAccounts/read`
    - `Microsoft.Billing/billingAccounts/billingProfiles/read`
    - `Microsoft.BillingBenefits/savingsPlanOrders/read`
    - `Microsoft.BillingBenefits/savingsPlanOrders/savingsPlans/read`
  - Resource RBAC:
    - Savings Plan Reader access to the individual Savings Plans that the policy needs to monitor.
    - The configured credential must have access to each Savings Plan that should be included in the report.

  See [**Microsoft's Savings Plan RBAC documentation**](https://learn.microsoft.com/en-us/azure/cost-management-billing/savings-plan/permission-view-manage#savings-plan-rbac-roles) for details.

  **Note**: When using Resource RBAC, the policy retrieves only Savings Plans accessible to the configured Azure credential. Newly purchased Savings Plans may require additional role assignments.

Note: When using Resource RBAC, the policy retrieves only Savings Plans accessible to the configured Azure credential. Savings Plans without the required permissions may not appear in the results. Newly purchased Savings Plans may require additional role assignments.
- [**Flexera Credential**](https://docs.flexera.com/flexera-one/automation/automation-administration/managing-credentials-for-policy-access-to-external-systems/provider-specific-credentials#flexera) (*provider=flexera*) which has the following roles:
  - `policy_viewer`

The [Provider-Specific Credentials](https://docs.flexera.com/flexera-one/automation/automation-administration/managing-credentials-for-policy-access-to-external-systems/provider-specific-credentials) page in the docs has detailed instructions for setting up Credentials for the most common providers.

## Supported Clouds

- Azure

## Cost

This Policy Template does not incur any cloud costs
