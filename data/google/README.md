# Google Cloud Data

Various Google-specific data assets, such as pricing data. Some assets are manually maintained and some are generated through automation; see the [Cloud Data Scripts README](https://github.com/flexera-public/policy_templates/blob/master/tools/cloud_data/README.md) for more information on how these assets are generated.

## Auto-Generated Files (Scheduled)

The following files are produced by scripts in [`tools/cloud_data/google/`](https://github.com/flexera-public/policy_templates/tree/master/tools/cloud_data/google) and are regenerated automatically on a weekly schedule via GitHub Actions workflows.

### google_cloudsql_instance_types.json

**Script:** [`tools/cloud_data/google/google_cloudsql_instance_types.py`](https://github.com/flexera-public/policy_templates/blob/master/tools/cloud_data/google/google_cloudsql_instance_types.py)

**Workflow:** [`.github/workflows/generate-gcp-cloudsql-instance-types-json.yaml`](https://github.com/flexera-public/policy_templates/blob/master/.github/workflows/generate-gcp-cloudsql-instance-types-json.yaml)

**Description:** A JSON array of all Google Cloud SQL machine types (tiers), in the same format as `google_compute_instance_types.json`. Data is fetched from the Cloud SQL Admin API `tiers.list` method. Cloud SQL tiers such as `db-perf-optimized-N-16` do not exist in `google_compute_instance_types.json`, so use this file in policy templates that need specifications for Cloud SQL tiers. Used by the [Google Rightsize Cloud SQL Instances](https://github.com/flexera-public/policy_templates/tree/master/cost/google/rightsize_cloudsql_instances) policy template to find downsize candidates for underutilized Cloud SQL instances.

**Note:** Requires Google Application Default Credentials with permission to list Cloud SQL tiers, and the Cloud SQL Admin API (`sqladmin.googleapis.com`) must be enabled in the project the credentials belong to. The API does not report vCPU counts or editions, so the script derives them from the tier name; the naming schemes it recognizes are documented in the script. The API does not return custom tiers (`db-custom-<vCPUs>-<memory MB>`), so they are not in this file. Tiers with an unrecognized name are included with an `edition` of `null` if the name ends with a vCPU count, and are skipped otherwise. The script prints a warning for each of these tiers so that support for them can be added.

**Structure:** Array of objects, one per Cloud SQL tier, sorted by family, vCPU count, and memory.

| Field | Type | Description |
| --- | --- | --- |
| `name` | string | Full tier name, e.g. `"db-perf-optimized-N-16"` |
| `family` | string | Machine series of the tier, e.g. `"db-n1"`, `"db-c4a"`, `"db-perf-optimized-N"`, or `"db-perf-optimized-C4"`. Every tier name starts with `db-`, so unlike Compute Engine this is not the first token of the name |
| `variant` | string | Portion of the name after the family, e.g. `"16"` or `"standard-4"` |
| `description` | string | Human-readable description including vCPU and RAM specs |
| `superseded` | null | Always `null`; present so that the format matches `google_compute_instance_types.json` |
| `regions` | array | List of regions where this tier is available. Cloud SQL tiers are regional, so this replaces the `zones` field |
| `specs` | object | `guestCpus`, `memoryMb`, `memoryGb`, `maximumPersistentDisksSizeGb`, `isSharedCpu`, and `edition` (`"ENTERPRISE"` or `"ENTERPRISE_PLUS"`, the same values as the `edition` setting of a Cloud SQL instance, or `null` if the edition is unknown) |

**Example:**

```json
{
  "name": "db-perf-optimized-N-16",
  "family": "db-perf-optimized-N",
  "variant": "16",
  "description": "16 vCPUs, 128 GB RAM",
  "superseded": null,
  "regions": ["europe-west1", "us-central1"],
  "specs": {
    "guestCpus": 16,
    "memoryMb": 131072,
    "memoryGb": 128,
    "maximumPersistentDisksSizeGb": 65536,
    "isSharedCpu": false,
    "edition": "ENTERPRISE_PLUS"
  }
}
```

### google_vertex_ai_pricing.json

**Script:** [`tools/cloud_data/google/gcp_vertex_ai_pricing.py`](https://github.com/flexera-public/policy_templates/blob/master/tools/cloud_data/google/gcp_vertex_ai_pricing.py)

**Workflow:** [`.github/workflows/generate-gcp-vertex-ai-pricing-json.yaml`](https://github.com/flexera-public/policy_templates/blob/master/.github/workflows/generate-gcp-vertex-ai-pricing-json.yaml)

**Description:** Estimated on-demand hourly prices in USD for Vertex AI online prediction dedicated instance machine types, per region. Prices are fetched from the Google Cloud Billing Catalog API. Used by policy templates that estimate costs or calculate savings for Vertex AI endpoint recommendations.

**Note:** Requires Google Application Default Credentials with `cloudbilling.services.get` permission to run.

**Structure:** Object keyed by region → machine type name → pricing object.

| Field | Type | Description |
| --- | --- | --- |
| `description` | string | Human-readable SKU description including vCPU, RAM, and GPU specs |
| `pricePerHour` | number | Estimated on-demand hourly price in USD |

**Example:**

```json
{
  "us-central1": {
    "n1-standard-4": {
      "description": "Vertex AI online prediction - N1 standard - 4 vCPU, 15 GiB RAM",
      "pricePerHour": 0.19
    },
    "a2-highgpu-1g": {
      "description": "Vertex AI online prediction - A2 highgpu - 12 vCPU, 85 GiB RAM, 1x Tesla A100 40GB",
      "pricePerHour": 3.6739
    }
  },
  "europe-west4": {
    "n1-standard-4": {
      "description": "Vertex AI online prediction - N1 standard - 4 vCPU, 15 GiB RAM",
      "pricePerHour": 0.2128
    }
  }
}
```

## Auto-Generated Files (Manual Run)

The following files are produced by scripts in [`tools/cloud_data/google/`](https://github.com/flexera-public/policy_templates/tree/master/tools/cloud_data/google). There are no scheduled GitHub Actions workflows for these files; they must be regenerated manually by running the scripts locally when an update is needed.

### google_compute_instance_types.json

**Script:** [`tools/cloud_data/google/google_compute_instance_types.py`](https://github.com/flexera-public/policy_templates/blob/master/tools/cloud_data/google/google_compute_instance_types.py)

**Description:** A JSON array of all Google Compute Engine (GCE) VM instance type objects. Data is fetched from the GCE `machineTypes.aggregatedList` API. Use this file in policy templates that need detailed specifications for GCE instance types.

**Note:** Requires Google Application Default Credentials with `compute.machineTypes.list` permission to run.

**Structure:** Array of objects, one per GCE machine type.

| Field | Type | Description |
| --- | --- | --- |
| `name` | string | Full machine type name, e.g. `"n2-standard-4"` |
| `family` | string | Instance family prefix, e.g. `"n2"` |
| `variant` | string | Variant portion of the name after the family, e.g. `"standard-4"` |
| `description` | string | Human-readable description including vCPU and RAM specs |
| `superseded` | object or null | Recommended replacement machine types; `null` if not superseded |
| `zones` | array | List of GCP zones where this machine type is available |
| `specs` | object | Raw GCE API fields: `guestCpus`, `memoryMb`, `memoryGb`, `imageSpaceGb`, `maximumPersistentDisks`, `maximumPersistentDisksSizeGb`, `isSharedCpu`, `architecture`, `accelerators`, `scratchDisks` |

**Example:**

```json
{
  "name": "n2-standard-4",
  "family": "n2",
  "variant": "standard-4",
  "description": "General-purpose: 4 vCPUs, 16 GB RAM",
  "superseded": null,
  "zones": ["us-central1-a", "us-central1-b"],
  "specs": {
    "guestCpus": 4,
    "memoryMb": 16384,
    "memoryGb": 16,
    "imageSpaceGb": 0,
    "maximumPersistentDisks": 128,
    "isSharedCpu": false,
    "architecture": "X86_64"
  }
}
```

### google_vm_pricing.json

**Script:** [`tools/cloud_data/google/google_vm_pricing.py`](https://github.com/flexera-public/policy_templates/blob/master/tools/cloud_data/google/google_vm_pricing.py)

**Description:** Estimated on-demand hourly prices in USD for all GCE machine types, computed using per-vCPU and per-GB-RAM prices for the `us-central1-a` zone. Prices are calculated as `vCPUs x vCPU_price + memory_GB x memory_price`. Used by policy templates that estimate costs or calculate savings for GCE rightsizing recommendations.

**Note:** Requires Google Application Default Credentials with `cloudbilling.services.get` permission to run.

**Structure:** Object keyed by machine type name → estimated hourly price in USD (number).

**Example:**

```json
{
  "n2-standard-4": 0.1902,
  "n2-standard-8": 0.3804,
  "e2-micro": 0.0084
}
```

### google_cloudsql_pricing.json

**Script:** [`tools/cloud_data/google/google_cloudsql_pricing.py`](https://github.com/flexera-public/policy_templates/blob/master/tools/cloud_data/google/google_cloudsql_pricing.py)

**Workflow:** [`generate-gcp-cloudsql-pricing-json.yaml`](https://github.com/flexera-public/policy_templates/blob/master/.github/workflows/generate-gcp-cloudsql-pricing-json.yaml) (runs weekly)

**Description:** Estimated on-demand hourly list prices in USD for Cloud SQL tiers, by database engine and availability type, using `us-central1` prices. Prices are calculated as `vCPUs x vCPU_price + memory_GB x memory_price` using the Cloud Billing Catalog API; shared core tiers use their fixed per-instance SKU prices. Enterprise Plus tiers use the Enterprise Plus prices of their machine series (N, C4, C4D, C4A, or memory optimized), which are priced separately. Every tier in `google_cloudsql_instance_types.json` is priced, even if it is not offered in `us-central1`, since the prices are meant to be compared with one another. The script fails if any tier cannot be priced. Tier specs are read from `google_cloudsql_instance_types.json`. Used by the [Google Rightsize Cloud SQL Instances](https://github.com/flexera-public/policy_templates/tree/master/cost/google/rightsize_cloudsql_instances) policy template to estimate savings.

**Note:** Requires Google Application Default Credentials with `cloudbilling.services.get` permission to run.

**Structure:** Object keyed by tier name → database engine (`MySQL`, `PostgreSQL`, `SQL Server`) → availability type (`Zonal`, `Regional`) → estimated hourly price in USD (number).

**Example:**

```json
{
  "db-custom-2-7680": {
    "MySQL": { "Zonal": 0.1, "Regional": 0.2 }
  }
}
```

## Manually Maintained Files

### google_extended_support_dates.json

**Description:** Static reference data for GCP extended support dates for GKE Kubernetes minor versions and Cloud SQL major database versions. Used by the [Google Cloud Resources Under or Approaching Extended Support](https://github.com/flexera-public/policy_templates/tree/master/cost/google/extended_support) policy template to determine which resource versions are currently under or approaching extended support and to estimate monthly extended support charges.

**Structure:** Array of objects, one per service/version combination.

| Field | Type | Description |
| --- | --- | --- |
| `service` | string | Service name: `"GKE"` or `"CloudSQL"` |
| `engine` | string | Engine type: `"kubernetes"`, `"mysql"`, `"postgres"`, or `"sqlserver"` |
| `version` | string | Major version string matched against API data, e.g. `"1.28"`, `"5.7"`, `"14"` |
| `standard_support_end` | string | ISO 8601 date when standard/upstream support ended |
| `extended_support_start` | string | ISO 8601 date when Google Cloud extended support charges begin |
| `extended_support_end` | string | ISO 8601 date when Google Cloud extended support ends |
| `hourly_rate` | number | Published Google Cloud extended support hourly rate in USD |
| `rate_unit` | string | Unit for the hourly rate: `"cluster-hour"` (GKE) or `"vCPU-hour"` (Cloud SQL) |
| `notes` | string | Additional context about this version's support lifecycle |

**Example:**

```json
[
  {
    "service": "GKE",
    "engine": "kubernetes",
    "version": "1.28",
    "standard_support_end": "2024-10-31",
    "extended_support_start": "2024-10-31",
    "extended_support_end": "2025-08-31",
    "hourly_rate": 0.50,
    "rate_unit": "cluster-hour",
    "notes": "GKE EXTENDED channel only; Enterprise tier excluded"
  },
  {
    "service": "CloudSQL",
    "engine": "mysql",
    "version": "5.7",
    "standard_support_end": "2023-10-31",
    "extended_support_start": "2023-10-31",
    "extended_support_end": "2026-10-31",
    "hourly_rate": 0.02,
    "rate_unit": "vCPU-hour",
    "notes": "MySQL 5.7 community EOL October 2023"
  }
]
```

### instance_types.json

**Description:** Legacy reference data for GCE machine types. This file is older and manually maintained. It should not be used in new policy templates. It exists to ensure that older policy templates continue to function as intended.

**Structure:** Object keyed by machine type name → specifications object.

| Field | Type | Description |
| --- | --- | --- |
| `up` | string or null | Next larger machine type to upgrade to |
| `down` | string or null | Next smaller machine type to downgrade to |
| `superseded` | object or null | Recommended replacement machine types |

**Example:**

```json
{
  "n1-standard-4": {
    "up": "n1-standard-8",
    "down": "n1-standard-2",
    "superseded": { "regular": "n2-standard-4" }
  }
}
```

### regions.json

**Description:** A reference list of all Google Cloud regions, each annotated with the cheapest alternative region in the same geographic group (if one exists). Used by policy templates that recommend moving workloads to cheaper regions.

**Structure:** Array of objects, one per GCP region.

| Field | Type | Description |
| --- | --- | --- |
| `name` | string | Human-readable region name, e.g. `"US Central Iowa"` |
| `region` | string | GCP region code, e.g. `"us-central1"` |
| `cheaper` | string or null | Region code of the cheapest comparable region; `null` if this region is already the cheapest |
| `cheaper_ratio` | number or null | Ratio of cheaper region median price to this region's median price (e.g. `0.86` = 14% cheaper); `null` if no cheaper region |

**Example:**

```json
[
  { "name": "US Central Iowa", "region": "us-central1", "cheaper": null, "cheaper_ratio": null },
  { "name": "Asia Pacific Hong Kong", "region": "asia-east2", "cheaper": "asia-east1", "cheaper_ratio": 0.86 }
]
```
