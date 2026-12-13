import json
import logging
import sys

from datetime import datetime, timezone

import pandas as pd

from src.config import (
    REPORTS_DIR,
    RELATIONAL_REPORT_PATH,
    EXPECTED_NEIGHBOURS_PER_NGO
)

from src.validate_dataset import (
    load_datasets,
    validate_dataset
)


# ==========================================
# LOGGING
# ==========================================

logger = logging.getLogger(__name__)


# ==========================================
# VALIDATION RESULT
# ==========================================

def create_result(
    check_name,
    records_checked,
    error_count,
    description
):

    return {
        "check_name": check_name,
        "records_checked": int(records_checked),
        "error_count": int(error_count),
        "description": description,
        "status": (
            "PASSED"
            if error_count == 0
            else "FAILED"
        )
    }


# ==========================================
# FOREIGN KEY VALIDATION
# ==========================================

def validate_foreign_key(
    child_df,
    child_column,
    parent_df,
    parent_column,
    check_name
):

    valid_keys = parent_df[parent_column]

    invalid_mask = ~child_df[
        child_column
    ].isin(valid_keys)

    error_count = invalid_mask.sum()

    return create_result(
        check_name=check_name,
        records_checked=len(child_df),
        error_count=error_count,
        description=(
            f"{child_column} must reference "
            f"an existing {parent_column}."
        )
    )


# ==========================================
# ATTRIBUTE CONSISTENCY VALIDATION
# ==========================================

def validate_attribute_consistency(
    child_df,
    parent_df,
    child_key,
    parent_key,
    child_attribute,
    parent_attribute,
    check_name
):

    reference = parent_df.set_index(
        parent_key
    )[parent_attribute]

    expected_values = child_df[
        child_key
    ].map(reference)

    actual_values = child_df[
        child_attribute
    ]

    mismatch_mask = (
        expected_values.isna()
        | actual_values.isna()
        | actual_values.ne(expected_values)
    )

    return create_result(
        check_name=check_name,
        records_checked=len(child_df),
        error_count=mismatch_mask.sum(),
        description=(
            f"{child_attribute} must match "
            f"the corresponding {parent_attribute}."
        )
    )


# ==========================================
# CITY AND NGO RELATIONSHIPS
# ==========================================

def validate_city_ngo_relationships(
    city_df,
    ngo_df
):

    results = []

    results.append(
        validate_foreign_key(
            ngo_df,
            "city_id",
            city_df,
            "city_id",
            "NGO city foreign key"
        )
    )

    for attribute in ["city", "state"]:

        results.append(
            validate_attribute_consistency(
                ngo_df,
                city_df,
                "city_id",
                "city_id",
                attribute,
                attribute,
                f"NGO {attribute} consistency"
            )
        )

    return results


# ==========================================
# NGO AND DEMAND RELATIONSHIPS
# ==========================================

def validate_ngo_demand_relationships(
    ngo_df,
    demand_df
):

    results = []

    results.append(
        validate_foreign_key(
            demand_df,
            "ngo_id",
            ngo_df,
            "ngo_id",
            "Demand NGO foreign key"
        )
    )

    attributes = [
        "city",
        "ngo_type",
        "beneficiary_group",
        "daily_capacity_meals"
    ]

    for attribute in attributes:

        results.append(
            validate_attribute_consistency(
                demand_df,
                ngo_df,
                "ngo_id",
                "ngo_id",
                attribute,
                attribute,
                f"Demand {attribute} consistency"
            )
        )

    return results


# ==========================================
# NGO PROXIMITY RELATIONSHIPS
# ==========================================

def validate_proximity_relationships(
    ngo_df,
    proximity_df
):

    results = []

    reference_columns = [
        "source_ngo_id",
        "nearest_ngo_id"
    ]

    for column in reference_columns:

        results.append(
            validate_foreign_key(
                proximity_df,
                column,
                ngo_df,
                "ngo_id",
                f"Proximity {column} foreign key"
            )
        )

    results.append(
        validate_attribute_consistency(
            proximity_df,
            ngo_df,
            "source_ngo_id",
            "ngo_id",
            "source_city",
            "city",
            "Proximity source city consistency"
        )
    )

    results.append(
        validate_attribute_consistency(
            proximity_df,
            ngo_df,
            "nearest_ngo_id",
            "ngo_id",
            "nearest_city",
            "city",
            "Proximity destination city consistency"
        )
    )

    return results


# ==========================================
# SELF-REFERENCE VALIDATION
# ==========================================

def validate_self_references(proximity_df):

    invalid_mask = (
        proximity_df["source_ngo_id"]
        == proximity_df["nearest_ngo_id"]
    )

    return create_result(
        check_name="Proximity self-reference",
        records_checked=len(proximity_df),
        error_count=invalid_mask.sum(),
        description=(
            "An NGO cannot be its own neighbour."
        )
    )


# ==========================================
# DUPLICATE NEIGHBOUR VALIDATION
# ==========================================

def validate_duplicate_neighbours(
    proximity_df
):

    duplicate_count = proximity_df.duplicated(
        subset=[
            "source_ngo_id",
            "nearest_ngo_id"
        ]
    ).sum()

    return create_result(
        check_name="Duplicate NGO neighbours",
        records_checked=len(proximity_df),
        error_count=duplicate_count,
        description=(
            "Each source NGO must have "
            "unique neighbouring NGOs."
        )
    )


# ==========================================
# PROXIMITY RANK VALIDATION
# ==========================================

def validate_proximity_ranks(
    ngo_df,
    proximity_df
):

    expected_ranks = list(
        range(
            1,
            EXPECTED_NEIGHBOURS_PER_NGO + 1
        )
    )

    grouped_ranks = proximity_df.groupby(
        "source_ngo_id"
    )["nearest_rank"].apply(list)

    invalid_count = 0

    for ngo_id in ngo_df["ngo_id"]:

        actual_ranks = grouped_ranks.get(
            ngo_id,
            []
        )

        if sorted(actual_ranks) != expected_ranks:

            invalid_count += 1

    return create_result(
        check_name="Proximity rank consistency",
        records_checked=len(ngo_df),
        error_count=invalid_count,
        description=(
            "Every NGO must have exactly "
            f"ranks {expected_ranks}."
        )
    )


# ==========================================
# ENTITY COVERAGE VALIDATION
# ==========================================

def validate_entity_coverage(
    city_df,
    ngo_df,
    demand_df,
    proximity_df
):

    results = []

    missing_cities = ~city_df[
        "city_id"
    ].isin(ngo_df["city_id"])

    results.append(
        create_result(
            "City NGO coverage",
            len(city_df),
            missing_cities.sum(),
            "Every city must contain an NGO."
        )
    )

    missing_demand = ~ngo_df[
        "ngo_id"
    ].isin(demand_df["ngo_id"])

    results.append(
        create_result(
            "NGO demand coverage",
            len(ngo_df),
            missing_demand.sum(),
            "Every NGO must have demand records."
        )
    )

    missing_proximity = ~ngo_df[
        "ngo_id"
    ].isin(proximity_df["source_ngo_id"])

    results.append(
        create_result(
            "NGO proximity coverage",
            len(ngo_df),
            missing_proximity.sum(),
            "Every NGO must have proximity records."
        )
    )

    return results


# ==========================================
# DISPLAY RESULTS
# ==========================================

def display_results(results):

    print("\n" + "=" * 80)
    print("FOODBRIDGE AI - RELATIONAL INTEGRITY")
    print("=" * 80)

    summary = pd.DataFrame(results)

    summary = summary[
        [
            "check_name",
            "records_checked",
            "error_count",
            "status"
        ]
    ]

    print(summary.to_string(index=False))

    passed = sum(
        result["status"] == "PASSED"
        for result in results
    )

    failed = len(results) - passed

    print("\n" + "=" * 80)
    print("Total checks:", len(results))
    print("Passed:", passed)
    print("Failed:", failed)

    print(
        "Total detected errors:",
        sum(
            result["error_count"]
            for result in results
        )
    )

    print("=" * 80)


# ==========================================
# SAVE REPORT
# ==========================================

def save_report(results):

    REPORTS_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    passed = sum(
        result["status"] == "PASSED"
        for result in results
    )

    report = {
        "project": "FoodBridge AI",
        "module": "NGO Demand Prediction",
        "validation_stage": "Relational Integrity",
        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "total_checks": len(results),
        "passed_checks": passed,
        "failed_checks": len(results) - passed,
        "total_detected_errors": sum(
            result["error_count"]
            for result in results
        ),
        "overall_status": (
            "PASSED"
            if passed == len(results)
            else "FAILED"
        ),
        "checks": results
    }

    with open(
        RELATIONAL_REPORT_PATH,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            report,
            file,
            indent=4,
            allow_nan=False
        )

    logger.info(
        "Report saved: %s",
        RELATIONAL_REPORT_PATH
    )


# ==========================================
# MAIN EXECUTION
# ==========================================

def main():

    try:

        logger.info(
            "Starting relational integrity validation"
        )

        datasets = load_datasets()

        # Ensure schema and primary keys are still valid.
        for name, df in datasets.items():

            result = validate_dataset(name, df)

            if result["status"] != "PASSED":

                raise ValueError(
                    f"Schema validation failed: {name}"
                )

        city_df = datasets["city_master"]
        ngo_df = datasets["ngo_master"]
        demand_df = datasets["ngo_demand"]
        proximity_df = datasets["ngo_proximity"]

        results = []

        results.extend(
            validate_city_ngo_relationships(
                city_df,
                ngo_df
            )
        )

        results.extend(
            validate_ngo_demand_relationships(
                ngo_df,
                demand_df
            )
        )

        results.extend(
            validate_proximity_relationships(
                ngo_df,
                proximity_df
            )
        )

        results.append(
            validate_self_references(
                proximity_df
            )
        )

        results.append(
            validate_duplicate_neighbours(
                proximity_df
            )
        )

        results.append(
            validate_proximity_ranks(
                ngo_df,
                proximity_df
            )
        )

        results.extend(
            validate_entity_coverage(
                city_df,
                ngo_df,
                demand_df,
                proximity_df
            )
        )

        display_results(results)

        save_report(results)

        if all(
            result["status"] == "PASSED"
            for result in results
        ):

            logger.info(
                "All relational integrity checks passed."
            )

            return 0

        logger.error(
            "Relational integrity validation failed."
        )

        return 1

    except Exception:

        logger.exception(
            "Relational validation failed."
        )

        return 1


if __name__ == "__main__":

    sys.exit(main())