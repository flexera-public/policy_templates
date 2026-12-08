#!/usr/bin/env python3
"""
Retrieves Google Cloud SQL pricing from the Cloud Billing Catalog API and computes
approximate per-hour list prices for each Cloud SQL tier in us-central1.

Cost formula: (vCPUs * vCPU_price) + (memory_GB * memory_price)
Shared core tiers (db-f1-micro, db-g1-small) are priced using their fixed per-instance SKUs.

Prices differ by database engine and availability type, so each tier has a price for every
combination found in the catalog. Enterprise Plus tiers use the Enterprise Plus edition prices.

Produces: data/google/google_cloudsql_pricing.json
Usage: python3 google_cloudsql_pricing.py
  (Run from the root of the policy_templates repository.)

Requires Google Application Default Credentials to be configured. The tier list, including
vCPU count, memory, and edition, is read from data/google/google_cloudsql_instance_types.json.
"""

import os
import re
import json
from google.cloud import billing_v1

INSTANCE_TYPES_FILENAME = "data/google/google_cloudsql_instance_types.json"
OUTPUT_FILENAME = "data/google/google_cloudsql_pricing.json"

SERVICE_NAME = "services/9662-B51E-5089"  # Cloud SQL service ID
REGION = "us-central1"

ENGINE_PATTERN = re.compile(r"Cloud SQL for (MySQL|PostgreSQL|SQL Server)", re.IGNORECASE)
AVAILABILITY_PATTERN = re.compile(r"\b(Zonal|Regional)\b", re.IGNORECASE)
COMPONENT_PATTERN = re.compile(r"-\s*(vCPU|RAM|memory)\b", re.IGNORECASE)
SHARED_CORE_PATTERN = re.compile(r"-\s*(micro|small) instance\b", re.IGNORECASE)

ENGINE_NAMES = {"mysql": "MySQL", "postgresql": "PostgreSQL", "sql server": "SQL Server"}

# Shared core tiers and the shared core SKU that prices them
SHARED_CORE_TIERS = {"db-f1-micro": "micro", "db-g1-small": "small"}


def money_to_float(money):
    """Converts a Money protobuf object to a Python float."""
    return money.units + money.nanos / 1e9


def get_prices(billing_client):
    """
    Retrieve list prices for the Cloud SQL SKUs in the configured region in a single pass.
    Returns a dictionary keyed by (engine, availability, edition) containing the vCPU,
    memory, micro, and small prices that were found for that combination.
    """
    prices = {}

    for sku in billing_client.list_skus(parent=SERVICE_NAME):
        if sku.category.usage_type != "OnDemand":
            continue
        if REGION not in sku.service_regions:
            continue
        if not sku.pricing_info or not sku.pricing_info[0].pricing_expression.tiered_rates:
            continue

        description = sku.description
        engine_match = ENGINE_PATTERN.search(description)
        availability_match = AVAILABILITY_PATTERN.search(description)

        if not engine_match or not availability_match:
            continue

        component_match = COMPONENT_PATTERN.search(description)
        shared_match = SHARED_CORE_PATTERN.search(description)

        if component_match:
            component = "vcpu" if component_match.group(1).lower() == "vcpu" else "memory"
        elif shared_match:
            component = shared_match.group(1).lower()
        else:
            continue

        edition = "ENTERPRISE_PLUS" if "enterprise plus" in description.lower() else "ENTERPRISE"
        engine = ENGINE_NAMES[engine_match.group(1).lower()]
        availability = availability_match.group(1).capitalize()

        # Use the last tier so that any free tier at the start of the rates is ignored
        rate = sku.pricing_info[0].pricing_expression.tiered_rates[-1]
        key = (engine, availability, edition)

        # Keep the first SKU found for each component
        prices.setdefault(key, {}).setdefault(component, money_to_float(rate.unit_price))

    return prices


def load_tiers():
    """Load the Cloud SQL tiers available in the configured region."""
    with open(INSTANCE_TYPES_FILENAME, "r", encoding="utf-8") as type_file:
        tiers = json.load(type_file)

    return [tier for tier in tiers if REGION in tier.get("regions", [])]


def main():
    """Compute the per-hour price of each tier and write the results to the output file."""
    billing_client = billing_v1.CloudCatalogClient()

    print("Gathering pricing from Google API...")
    prices = get_prices(billing_client)

    if not prices:
        raise RuntimeError("Could not retrieve any Cloud SQL pricing from the Cloud Billing API.")

    tiers = load_tiers()

    if not tiers:
        raise RuntimeError(f"No Cloud SQL tiers found for {REGION} in {INSTANCE_TYPES_FILENAME}.")

    pricing_dict = {}

    for tier in tiers:
        name = tier["name"]
        specs = tier["specs"]
        tier_prices = {}

        for (engine, availability, edition), components in prices.items():
            if name in SHARED_CORE_TIERS:
                cost = components.get(SHARED_CORE_TIERS[name])
                if edition != "ENTERPRISE":
                    continue
            else:
                if edition != specs.get("edition"):
                    continue
                if None in (specs.get("guestCpus"), specs.get("memoryGb")):
                    continue
                if "vcpu" not in components or "memory" not in components:
                    continue
                cost = (
                    specs["guestCpus"] * components["vcpu"]
                    + specs["memoryGb"] * components["memory"]
                )

            if cost is None:
                continue

            tier_prices.setdefault(engine, {})[availability] = round(cost, 4)

        if tier_prices:
            pricing_dict[name] = tier_prices

    if not pricing_dict:
        raise RuntimeError("No tier prices could be computed.")

    os.makedirs(os.path.dirname(OUTPUT_FILENAME), exist_ok=True)

    with open(OUTPUT_FILENAME, "w", encoding="utf-8") as json_file:
        json.dump(pricing_dict, json_file, indent=2, sort_keys=True)
        json_file.write("\n")

    print(f"Pricing information saved to {OUTPUT_FILENAME}")


if __name__ == "__main__":
    main()
