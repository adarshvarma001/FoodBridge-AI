import hashlib
import json
import logging
import sys

from datetime import datetime, timezone

import numpy as np
import pandas as pd

from pandas.api.types import (
    is_integer_dtype,
    is_float_dtype,
    is_bool_dtype
)

from src.config import (
    DATASET_PATHS,
    EXPECTED_SHAPES,
    EXPECTED_SCHEMAS,
    PRIMARY_KEYS,
    REPORTS_DIR,
    VALIDATION_REPORT_PATH
)


# ==========================================
# LOGGING CONFIGURATION
# ==========================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)

logger = logging.getLogger(__name__)


# ==========================================
# FILE CHECKSUM
# ==========================================

def calculate_sha256(file_path):

    sha256 = hashlib.sha256()

    with open(file_path, "rb") as file:

        for chunk in iter(
            lambda: file.read(8192), b""
        ):
            sha256.update(chunk)

    return sha256.hexdigest()


# ==========================================
# LOAD DATASETS
# ==========================================

def load_datasets():

    datasets = {}

    for name, path in DATASET_PATHS.items():

        if not path.is_file():
            raise FileNotFoundError(
                f"Dataset not found: {path}"
            )

        if path.stat().st_size == 0:
            raise ValueError(
                f"Dataset is empty: {path}"
            )

        df = pd.read_csv(path)

        if df.empty:
            raise ValueError(
                f"No records found in {name}"
            )

        datasets[name] = df

        logger.info(
            "%s loaded successfully: %s",
            name,
            df.shape
        )

    return datasets


# ==========================================
# DATA TYPE VALIDATION
# ==========================================

def validate_data_type(series, expected_type):

    if expected_type == "string":

        return bool(
            series.dropna().map(
                lambda value: isinstance(value, str)
            ).all()
        )

    if expected_type == "integer":

        return bool(is_integer_dtype(series))

    if expected_type == "float":

        return bool(is_float_dtype(series))

    if expected_type == "boolean":

        return bool(is_bool_dtype(series))

    if expected_type == "date":

        parsed_dates = pd.to_datetime(
            series,
            format="%Y-%m-%d",
            errors="coerce"
        )

        return bool(parsed_dates.notna().all())

    return False


# ==========================================
# SCHEMA VALIDATION
# ==========================================

def validate_schema(name, df):

    expected_schema = EXPECTED_SCHEMAS[name]

    expected_columns = list(expected_schema.keys())
    actual_columns = df.columns.tolist()

    missing_columns = [
        column
        for column in expected_columns
        if column not in actual_columns
    ]

    unexpected_columns = [
        column
        for column in actual_columns
        if column not in expected_columns
    ]

    invalid_data_types = []

    for column, expected_type in expected_schema.items():

        if column not in df.columns:
            continue

        if not validate_data_type(
            df[column],
            expected_type
        ):

            invalid_data_types.append({
                "column": column,
                "expected_type": expected_type,
                "actual_type": str(df[column].dtype)
            })

    return {
        "missing_columns": missing_columns,
        "unexpected_columns": unexpected_columns,
        "invalid_data_types": invalid_data_types,
        "column_order_matches": (
            expected_columns == actual_columns
        ),
        "schema_valid": (
            not missing_columns
            and not unexpected_columns
            and not invalid_data_types
        )
    }


# ==========================================
# DATA QUALITY VALIDATION
# ==========================================

def validate_data_quality(name, df):

    missing_values = int(
        df.isna().sum().sum()
    )

    duplicate_rows = int(
        df.duplicated().sum()
    )

    primary_key_columns = PRIMARY_KEYS[name]

    primary_keys_present = all(
        column in df.columns
        for column in primary_key_columns
    )

    if primary_keys_present:

        duplicate_primary_keys = int(
            df.duplicated(
                subset=primary_key_columns
            ).sum()
        )

        missing_primary_keys = int(
            df[primary_key_columns]
            .isna()
            .any(axis=1)
            .sum()
        )

    else:

        duplicate_primary_keys = None
        missing_primary_keys = None

    numeric_columns = df.select_dtypes(
        include=[np.number]
    )

    infinite_values = int(
        np.isinf(
            numeric_columns.to_numpy()
        ).sum()
    )

    empty_strings = 0

    for column in df.select_dtypes(
        include=["object", "string"]
    ).columns:

        empty_strings += int(
            df[column]
            .astype("string")
            .str.strip()
            .eq("")
            .sum()
        )

    quality_valid = (
        missing_values == 0
        and duplicate_rows == 0
        and duplicate_primary_keys == 0
        and missing_primary_keys == 0
        and infinite_values == 0
        and empty_strings == 0
        and primary_keys_present
    )

    return {
        "missing_values": missing_values,
        "duplicate_rows": duplicate_rows,
        "primary_key_columns": primary_key_columns,
        "duplicate_primary_keys": duplicate_primary_keys,
        "missing_primary_keys": missing_primary_keys,
        "infinite_values": infinite_values,
        "empty_strings": empty_strings,
        "quality_valid": quality_valid
    }


# ==========================================
# DATASET VALIDATION
# ==========================================

def validate_dataset(name, df):

    path = DATASET_PATHS[name]

    schema_result = validate_schema(name, df)

    quality_result = validate_data_quality(
        name,
        df
    )

    expected_shape = EXPECTED_SHAPES[name]

    shape_matches = (
        df.shape == expected_shape
    )

    passed = (
        schema_result["schema_valid"]
        and quality_result["quality_valid"]
        and shape_matches
    )

    result = {
        "dataset_name": name,
        "filename": path.name,
        "file_size_bytes": path.stat().st_size,
        "sha256": calculate_sha256(path),
        "rows": int(df.shape[0]),
        "columns": int(df.shape[1]),
        "expected_shape": list(expected_shape),
        "shape_matches": shape_matches,
        "memory_mb": round(
            df.memory_usage(deep=True).sum()
            / (1024 ** 2),
            3
        ),
        "schema_validation": schema_result,
        "quality_validation": quality_result,
        "status": "PASSED" if passed else "FAILED"
    }

    return result


# ==========================================
# DISPLAY VALIDATION RESULTS
# ==========================================

def display_results(results):

    print("\n" + "=" * 70)
    print("FOODBRIDGE AI - DATASET VALIDATION")
    print("=" * 70)

    summary = []

    for result in results:

        quality = result["quality_validation"]
        schema = result["schema_validation"]

        summary.append({
            "Dataset": result["dataset_name"],
            "Rows": result["rows"],
            "Columns": result["columns"],
            "Missing": quality["missing_values"],
            "Duplicates": quality["duplicate_rows"],
            "Duplicate Keys": quality[
                "duplicate_primary_keys"
            ],
            "Schema": (
                "PASS"
                if schema["schema_valid"]
                else "FAIL"
            ),
            "Status": result["status"]
        })

    summary_df = pd.DataFrame(summary)

    print(summary_df.to_string(index=False))

    for result in results:

        if result["status"] == "FAILED":

            print("\nValidation details:")
            print(json.dumps(result, indent=4))

    print("\n" + "=" * 70)

    passed_count = sum(
        result["status"] == "PASSED"
        for result in results
    )

    print(f"Total datasets: {len(results)}")
    print(f"Passed: {passed_count}")
    print(f"Failed: {len(results) - passed_count}")

    print(
        "Total records:",
        sum(result["rows"] for result in results)
    )

    print("=" * 70)


# ==========================================
# SAVE VALIDATION REPORT
# ==========================================

def save_report(results):

    REPORTS_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    all_passed = all(
        result["status"] == "PASSED"
        for result in results
    )

    report = {
        "project": "FoodBridge AI",
        "module": "NGO Demand Prediction",
        "validation_stage": "Schema and Data Quality",
        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "python_version": sys.version.split()[0],
        "pandas_version": pd.__version__,
        "numpy_version": np.__version__,
        "total_datasets": len(results),
        "total_records": sum(
            result["rows"]
            for result in results
        ),
        "overall_status": (
            "PASSED" if all_passed else "FAILED"
        ),
        "datasets": results
    }

    with open(
        VALIDATION_REPORT_PATH,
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
        "Validation report saved: %s",
        VALIDATION_REPORT_PATH
    )


# ==========================================
# MAIN EXECUTION
# ==========================================

def main():

    try:

        logger.info(
            "Starting dataset validation"
        )

        datasets = load_datasets()

        results = []

        for name, df in datasets.items():

            logger.info(
                "Validating dataset: %s",
                name
            )

            result = validate_dataset(name, df)

            results.append(result)

        display_results(results)

        save_report(results)

        if all(
            result["status"] == "PASSED"
            for result in results
        ):

            logger.info(
                "All datasets passed validation."
            )

            return 0

        logger.error(
            "One or more datasets failed validation."
        )

        return 1

    except Exception:

        logger.exception(
            "Dataset validation failed."
        )

        return 1


if __name__ == "__main__":

    sys.exit(main())