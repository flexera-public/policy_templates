#!/usr/bin/env python3
"""
Retrieves Google Cloud SQL pricing from the Cloud Billing Catalog API and computes
approximate per-hour list prices for each Cloud SQL tier, using us-central1 prices.

Cost formula: (vCPUs * vCPU_price) + (memory_GB * memory_price)
Shared core tiers (db-f1-micro, db-g1-small) are priced using their fixed per-instance SKUs.

Prices differ by database engine and availability type, so each tier has a price for every
combination found in the catalog. Enterprise Plus tiers use the Enterprise Plus edition prices
of their machine series (N, C4, C4D, C4A, or memory optimized), which are priced separately.
Every tier in the instance types file is priced, even if it is not offered in us-central1,
because the prices are only meant to be compared with one another.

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

# Engine names are not written consistently in SKU descriptions ("Postgres", "My SQL", etc.)
ENGINE_PATTERN = re.compile(r"^Cloud SQL for (My ?SQL|Postgres(?:QL)?|SQL Server)\b", re.IGNORECASE)

# Matches the part between the availability type and the vCPU or RAM component, which is empty
# for general purpose SKUs and names the edition and machine series for the others, e.g.
# "Cloud SQL for MySQL: Zonal - Enterprise Plus C4D vCPU in Iowa"
COMPONENT_PATTERN = re.compile(
    r"\b(?P<availability>Zonal|Regional)\s*-\s*(?P<label>.*?)\s*\b(?P<component>vCPU|RAM)\s+in\s+\S+\s*$",
    re.IGNORECASE
)
SHARED_CORE_PATTERN = re.compile(
    r"\b(?P<availability>Zonal|Regional)\s*-\s*(?P<component>micro|small) instance\b",
    re.IGNORECASE
)

ENGINE_NAMES = {"mysql": "MySQL", "postgres": "PostgreSQL", "postgresql": "PostgreSQL", "sqlserver": "SQL Server"}

# Machine series SKU label for each tier family. An empty series is the general purpose series.
FAMILY_SERIES = {
    "db-n1": "",
    "db-perf-optimized-N": "N",
    "db-perf-optimized-C4": "C4",
    "db-perf-optimized-C4D": "C4D",
    "db-c4a": "C4A",
    "db-memory-optimized-N": "MoN",
}

# Shared core tiers and the shared core SKU that prices them
SHARED_CORE_TIERS = {"db-f1-micro": "micro", "db-g1-small": "small"}


def money_to_float(money):
    """Converts a Money protobuf object to a Python float."""
    return money.units + money.nanos / 1e9


def parse_label(label):
    """
    Splits the label found between the availability type and the component of a SKU description
    into an edition and a machine series. Returns None for labels that do not describe an
    instance price, such as storage, extended support, or data cache SKUs.
    """
    label = re.sub(r"\bPerformance Optimized\b", "", label, flags=re.IGNORECASE).strip()

    if not label:
        return "ENTERPRISE", ""

    match = re.match(r"^Enterprise( Plus)?(?:\s+(\S+))?$", label, re.IGNORECASE)

    if not match:
        return None

    return ("ENTERPRISE_PLUS" if match.group(1) else "ENTERPRISE"), (match.group(2) or "")


def get_prices(billing_client):
    """
    Retrieve list prices for the Cloud SQL SKUs in the configured region in a single pass.
    Returns a dictionary keyed by (engine, availability, edition, series) containing the vCPU,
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

        if not engine_match:
            continue

        shared_match = SHARED_CORE_PATTERN.search(description)
        component_match = COMPONENT_PATTERN.search(description)

        if shared_match:
            edition, series = "ENTERPRISE", ""
            availability = shared_match.group("availability")
            component = shared_match.group("component").lower()
        elif component_match:
            parsed = parse_label(component_match.group("label"))

            if parsed is None:
                continue

            edition, series = parsed
            availability = component_match.group("availability")
            component = "vcpu" if component_match.group("component").lower() == "vcpu" else "memory"
        else:
            continue

        engine = ENGINE_NAMES[engine_match.group(1).lower().replace(" ", "")]

        # Use the last tier so that any free tier at the start of the rates is ignored
        rate = sku.pricing_info[0].pricing_expression.tiered_rates[-1]
        key = (engine, availability.capitalize(), edition, series)

        # Keep the first SKU found for each component
        prices.setdefault(key, {}).setdefault(component, money_to_float(rate.unit_price))

    return prices


def load_tiers():
    """Load the Cloud SQL tiers from the instance types file."""
    with open(INSTANCE_TYPES_FILENAME, "r", encoding="utf-8") as type_file:
        return json.load(type_file)


def main():
    """Compute the per-hour price of each tier and write the results to the output file."""
    billing_client = billing_v1.CloudCatalogClient()

    print("Gathering pricing from Google API...")
    prices = get_prices(billing_client)

    if not prices:
        raise RuntimeError("Could not retrieve any Cloud SQL pricing from the Cloud Billing API.")

    tiers = load_tiers()

    if not tiers:
        raise RuntimeError(f"No Cloud SQL tiers found in {INSTANCE_TYPES_FILENAME}.")

    pricing_dict = {}
    unpriced = []

    for tier in tiers:
        name = tier["name"]
        specs = tier["specs"]
        tier_prices = {}

        if name in SHARED_CORE_TIERS:
            series = ""
        elif tier.get("family") in FAMILY_SERIES:
            series = FAMILY_SERIES[tier["family"]]
        else:
            unpriced.append(f"{name} (unknown family {tier.get('family')})")
            continue

        for (engine, availability, edition, price_series), components in prices.items():
            if name in SHARED_CORE_TIERS:
                if edition != "ENTERPRISE" or price_series != "":
                    continue
                cost = components.get(SHARED_CORE_TIERS[name])
            else:
                if edition != specs.get("edition") or price_series != series:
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
        else:
            unpriced.append(name)

    # Fail instead of silently leaving tiers without prices, e.g. if Google renames SKUs
    if unpriced:
        raise RuntimeError(
            "No prices could be found for these tiers; the SKU descriptions or tier families "
            "may have changed: " + ", ".join(unpriced)
        )

    if not pricing_dict:
        raise RuntimeError("No tier prices could be computed.")

    os.makedirs(os.path.dirname(OUTPUT_FILENAME), exist_ok=True)

    with open(OUTPUT_FILENAME, "w", encoding="utf-8") as json_file:
        json.dump(pricing_dict, json_file, indent=2, sort_keys=True)
        json_file.write("\n")

    print(f"Pricing information saved to {OUTPUT_FILENAME}")


if __name__ == "__main__":
    main()
