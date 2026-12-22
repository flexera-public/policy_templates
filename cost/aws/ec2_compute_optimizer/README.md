# AWS EC2 Compute Optimizer Recommendations

## What It Does

This policy template reports EC2 rightsizing recommendations produced by the [AWS Compute Optimizer](https://aws.amazon.com/compute-optimizer/faqs/#EC2_instance_recommendations). Optionally, this report can be emailed and the offending instances can be resized.

NOTE: This policy template will produce recommendations similar to the [AWS Rightsize EC2 Instances](https://github.com/flexera-public/policy_templates/tree/master/cost/aws/rightsize_ec2_instances) policy template. If using this policy template strictly for GPU recommendations, it is recommended that you apply the latest version of the [AWS Rightsize EC2 Instances](https://github.com/flexera-public/policy_templates/tree/master/cost/aws/rightsize_ec2_instances) policy template with the `Filter GPU Instances` parameter set to "Exclude GPU Instances". You can then set the `GPU Instances` parameter in this policy template to only include "With GPU". This will prevent duplicate recommendations.

If you are uninterested in GPU recommendations or they are not relevant to your use case, it is recommended that you only use one of these policy templates rather than both to avoid producing duplicate recommendations.

## How It Works

The policy utilizes the [AWS Compute Optimizer API](https://docs.aws.amazon.com/compute-optimizer/latest/APIReference/API_GetEC2InstanceRecommendations.html) to get a list of recommendations for EC2 instances. The specific recommendations produced by the AWS Compute Optimizer will depend on how it is configured within the AWS environment. Please consult the [relevant AWS documentation](https://docs.aws.amazon.com/compute-optimizer/latest/ug/viewing-recommendation-preferences.html) for more information on how to do this.

### Policy Savings Details

The policy includes the estimated monthly savings. The estimated monthly savings is recognized if the resource is resized to the recommended size. The `Estimated Monthly Savings` and `Estimated Monthly Savings After Discounts` are obtained directly from the [AWS Compute Optimizer API](https://docs.aws.amazon.com/compute-optimizer/latest/APIReference/API_GetEC2InstanceRecommendations.html). If the Flexera organization is configured to use a currency other than the one returned by the [AWS Compute Optimizer API](https://docs.aws.amazon.com/compute-optimizer/latest/APIReference/API_GetEC2InstanceRecommendations.html), the savings values will be converted using the exchange rate at the time that the policy executes.

- If AWS Compute Optimizer does not return an estimated savings amount for a given recommendation (for example, when cost data isn't available for that resource), the `Estimated Monthly Savings` and `Estimated Monthly Savings After Discounts` for that recommendation are treated as 0.

## Input Parameters

- *Email Addresses* - Email addresses of the recipients you wish to notify when new incidents are created.
- *Account Number* - The Account number for use with the AWS STS Cross Account Role. Leave blank when using AWS IAM Access key and secret. It only needs to be passed when the desired AWS account is different than the one associated with the Flexera One credential. [More information is available in our documentation.](https://docs.flexera.com/flexera-one/automation/automation-administration/managing-credentials-for-policy-access-to-external-systems/provider-specific-credentials#aws)
- *Minimum Savings Threshold* - Minimum potential savings required to generate a recommendation. This is based on the value of the `Estimated Monthly Savings` field.
- *CPU Family* - CPU family recommendations to include. Recommendations for CPU families not listed here will not be included in the results.
- *Operating System Family* - Which operating system families to include. EC2 instances not running one of the specified operating system families will not be included in the results.
- *GPU Instances* - Whether to report recommendations for instances with GPUs, without GPUs, or both.
- *Show Multiple Recommendations* - Whether or not to show multiple recommendations for a single instance or to only show the one with the most savings potential. Note that including multiple recommendations per instance may skew metrics around potential savings in the Flexera One platform and is not recommended in most cases.
- *Allow/Deny Regions* - Whether to treat regions parameter as allow or deny list.
- *Allow/Deny Regions List* - A list of regions to allow or deny for an AWS account. Please enter the regions code if SCP is enabled, see [Available Regions](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/using-regions-availability-zones.html#concepts-regions) in AWS; otherwise, the policy may fail on regions that are disabled via SCP. Leave blank to consider all the regions.
- *Exclusion Tags* - The policy template will filter resources containing the specified tags from the results. The following formats are supported:
  - `Key` - Filter all resources with the specified tag key.
  - `Key==Value` - Filter all resources with the specified tag key:value pair.
  - `Key!=Value` - Filter all resources missing the specified tag key:value pair. This will also filter all resources missing the specified tag key.
  - `Key=~/Regex/` - Filter all resources where the value for the specified key matches the specified regex string.
  - `Key!~/Regex/` - Filter all resources where the value for the specified key does not match the specified regex string. This will also filter all resources missing the specified tag key.
- *Exclusion Tags: Any / All* - Whether to filter instances containing any of the specified tags or only those that contain all of them. Only applicable if more than one value is entered in the `Exclusion Tags` field.
- *Attach CSV To Incident Email* - Whether or not to attach the results as a CSV file to the incident email.
- *Incident Table Rows for Email Body (#)* - The number of results to include in the incident table in the incident email. Set to '0' to not show an incident table at all, and '100000' to include all results. Does not impact attached CSV files or the incident as presented in Flexera One.
- *Automatic Actions* - When this value is set, this policy will automatically take the selected action(s).

Please note that the "*Automatic Actions*" parameter contains a list of action(s) that can be performed on the resources. When it is selected, the policy template will automatically execute the corresponding action on the data that failed the checks, post incident generation. Please leave it blank for *manual* action.
For example if a user selects the "Resize Resources" action while applying the policy template, all the resources that didn't satisfy the policy condition will be resized.

## Policy Actions

- Send an email report
- Resize EC2 instances after approval

## Prerequisites

This Policy Template uses [Credentials](https://docs.flexera.com/flexera-one/automation/automation-administration/managing-credentials-for-policy-access-to-external-systems/) for authenticating to datasources -- in order to apply this policy template you must have a Credential registered in the system that is compatible with this policy template. If there are no Credentials listed when you apply the policy template, please contact your Flexera Org Admin and ask them to register a Credential that is compatible with this policy template. The information below should be consulted when creating the credential(s).

- [**AWS Credential**](https://docs.flexera.com/flexera-one/automation/automation-administration/managing-credentials-for-policy-access-to-external-systems/provider-specific-credentials#aws) (*provider=aws*) which has the following permissions:
  - `sts:GetCallerIdentity`
  - `compute-optimizer:GetEC2InstanceRecommendations`
  - `ec2:DescribeRegions`
  - `ec2:DescribeInstances`
  - `ec2:DescribeInstanceStatus`*
  - `ec2:ModifyInstanceAttribute`*
  - `ec2:StartInstances`*
  - `ec2:StopInstances`*

  \* Only required for taking action; the policy will still function in a read-only capacity without these permissions.

  Example IAM Permission Policy:

  ```json
  {
      "Version": "2012-10-17",
      "Statement": [
          {
              "Effect": "Allow",
              "Action": [
                  "sts:GetCallerIdentity",
                  "compute-optimizer:GetEC2InstanceRecommendations",
                  "ec2:DescribeRegions",
                  "ec2:DescribeInstances",
                  "ec2:DescribeInstanceStatus",
                  "ec2:ModifyInstanceAttribute",
                  "ec2:StartInstances",
                  "ec2:StopInstances"
              ],
              "Resource": "*"
          }
      ]
  }
  ```

- [**Flexera Credential**](https://docs.flexera.com/flexera-one/automation/automation-administration/managing-credentials-for-policy-access-to-external-systems/provider-specific-credentials#flexera) (*provider=flexera*) which has the following roles:
  - `billing_center_viewer`
  - `policy_viewer`
  - `policy_manager`*

  \* Only required for meta-policy self-termination; not required if not using the meta parent of this policy template.

The [Provider-Specific Credentials](https://docs.flexera.com/flexera-one/automation/automation-administration/managing-credentials-for-policy-access-to-external-systems/provider-specific-credentials) page in the docs has detailed instructions for setting up Credentials for the most common providers.

### Compute Optimizer

Since this policy template relies on the AWS Compute Optimizer, it must be enabled in the various accounts and regions that one wishes to obtain recommendations for. Please consult the [relevant AWS documentation](https://docs.aws.amazon.com/compute-optimizer/latest/ug/getting-started.html) for more information on how to do this.

#### Memory Metrics

In order to get the most accurate recommendations, it is recommended that the CloudWatch agent be installed with memory metrics enabled. Please consult the [relevant AWS documentation](https://docs.aws.amazon.com/compute-optimizer/latest/ug/ec2-metrics-analyzed.html#cw-agent) for more information.

#### GPU Metrics

In order to receive recommendations for instances with GPUs, the CloudWatch agent needs to be installed on the instances with the relevant GPU metrics enabled. Please consult the [relevant AWS documentation](https://docs.aws.amazon.com/compute-optimizer/latest/ug/ec2-metrics-analyzed.html#nvidia-cw-agent) for more information.

## Supported Clouds

- AWS

## Cost

This policy template does not incur any cloud costs.
