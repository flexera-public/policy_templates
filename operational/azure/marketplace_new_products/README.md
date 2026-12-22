# Azure New Marketplace Products

## What It Does

This policy compares Azure billing data from 3 days ago to billing data from a user-specified number of days ago (10 by default) to see if any new Marketplace products have been purchased since then. A list of the new products, their purchase dates, and their estimated monthly cost is raised as an incident and, optionally, emailed.

## How It Works

- The policy leverages the Flexera Cloud Cost Optimization (CCO) APIs to retrieve aggregated amortized costs, at a daily granularity, for every day in the Look Back Period, from each Azure bill source.
- Costs are filtered accordingly based on the kind of Azure bill source. Old bill sources pull the `usage_type` dimension and filter by the `Microsoft.Marketplace` service, while newer bill sources pull the `resource_type` dimension and filter by `manufacturer_name` not containing the substring "Microsoft".
- The list of products with cost 3 days ago is compared to the list of products with cost on the first day of the Look Back Period to find any new items and their cost.
- For each new product, the daily cost history retrieved above is used to find the earliest day within the Look Back Period that the product has cost. This date is reported as the purchase date.

### Policy Cost Reporting Details

The policy includes the estimated monthly cost. Flexera Cloud Cost Optimization (CCO) is used to retrieve the cost of the Marketplace product for a full day (3 days ago) which is then multiplied by 30.44 (the average number of days in a month). The cost is displayed in the Estimated Monthly Cost column. The incident message detail includes the sum of each product *Estimated Monthly Cost* as *Potential Monthly Cost*.

## Input Parameters

- *Email Addresses* - Email addresses of the recipients you wish to notify when new incidents are created.
- *Look Back Period (Days)* - How far back, in days, to look at Marketplace product purchases to see if new items have been added.
- *Minimum Cost Threshold* - Minimum monthly cost to report on new Marketplace products.
- *Attach CSV To Incident Email* - Whether or not to attach the results as a CSV file to the incident email.
- *Incident Table Rows for Email Body (#)* - The number of results to include in the incident table in the incident email. Set to '0' to not show an incident table at all, and '100000' to include all results. Does not impact attached CSV files or the incident as presented in Flexera One.

## Policy Actions

- Sends an email notification

## Prerequisites

This Policy Template uses [Credentials](https://docs.flexera.com/flexera-one/automation/automation-administration/managing-credentials-for-policy-access-to-external-systems/) for authenticating to datasources -- in order to apply this policy template you must have a Credential registered in the system that is compatible with this policy template. If there are no Credentials listed when you apply the policy template, please contact your Flexera Org Admin and ask them to register a Credential that is compatible with this policy template. The information below should be consulted when creating the credential(s).

### Credential configuration

For administrators [creating and managing credentials](https://docs.flexera.com/flexera-one/automation/automation-administration/managing-credentials-for-policy-access-to-external-systems/) to use with this policy, the following information is needed:

- [**Flexera Credential**](https://docs.flexera.com/flexera-one/automation/automation-administration/managing-credentials-for-policy-access-to-external-systems/provider-specific-credentials#flexera) (*provider=flexera*) which has the following roles:
  - `billing_center_viewer`
  - `policy_viewer`

The [Provider-Specific Credentials](https://docs.flexera.com/flexera-one/automation/automation-administration/managing-credentials-for-policy-access-to-external-systems/provider-specific-credentials) page in the docs has detailed instructions for setting up Credentials for the most common providers.

## Supported Clouds

- Azure

## Cost

This policy template does not incur any cloud costs.
