import hashlib
import json
import logging
import shutil
import sys
import tempfile
import zipfile

from datetime import datetime, timezone
from pathlib import Path

from src.config import (
    EXPORT_DIR,
    COLAB_PACKAGE_NAME,
    COLAB_PACKAGE_DIR,
    COLAB_ZIP_PATH,
    COLAB_EXPORT_VERSION,
    COLAB_EXPORT_DATASETS,
    COLAB_EXPORT_REPORTS,
    COLAB_EXPORT_DOCUMENTS,
    COLAB_EXPORT_EXPECTED_FILES,
    COLAB_EXPORT_REPORT_PATH,
    FINAL_READINESS_REPORT_PATH,
    FINAL_READINESS_STATUS,
    MODEL_NAME,
    MODEL_VERSION,
    MODEL_FEATURES,
    MODEL_CATEGORICAL_FEATURES,
    MODEL_NUMERICAL_FEATURES,
    FINAL_FEATURE_ROLES,
    TARGET_COLUMN,
    FORECAST_PROTOCOL,
    FORECAST_CUTOFF,
    FORECAST_HORIZON_DAYS,
    BENEFICIARY_FEATURE_ASSUMPTION,
    SPLIT_DATE_RANGES,
    EXPECTED_SPLIT_RECORDS,
    RANDOM_STATE,
    TARGET_MAE_IMPROVEMENT
)

from src.generate_dataset import calculate_sha256


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)

logger = logging.getLogger(__name__)


# ==========================================
# JSON UTILITIES
# ==========================================

def load_json(path):

    with open(path, "r", encoding="utf-8") as file:

        return json.load(file)


def save_json(data, path):

    path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with open(path, "w", encoding="utf-8") as file:

        json.dump(
            data,
            file,
            indent=4,
            allow_nan=False
        )


# ==========================================
# VALIDATE DATASET READINESS
# ==========================================

def validate_readiness():

    readiness = load_json(
        FINAL_READINESS_REPORT_PATH
    )

    if (
        readiness["overall_status"]
        != FINAL_READINESS_STATUS
    ):

        raise ValueError(
            "Dataset is not ready for ML development."
        )

    if readiness["failed_checks"] != 0:

        raise ValueError(
            "Dataset readiness checks contain failures."
        )

    if readiness["test_metrics_calculated"] is not False:

        raise ValueError(
            "Reserved test set protocol violated."
        )

    if readiness["ml_model_trained"] is not False:

        raise ValueError(
            "Unexpected model training status."
        )

    logger.info(
        "Dataset readiness verified: %s",
        readiness["overall_status"]
    )

    return readiness


# ==========================================
# BUILD SOURCE FILE MAPPING
# ==========================================

def build_source_mapping():

    mapping = {}

    def register(source, destination):

        source = Path(source)

        if not source.is_file():

            raise FileNotFoundError(source)

        if destination in mapping:

            raise ValueError(
                f"Duplicate destination: {destination}"
            )

        mapping[destination] = source

    for name, path in COLAB_EXPORT_DATASETS.items():

        register(
            path,
            f"datasets/{path.name}"
        )

    for path in COLAB_EXPORT_REPORTS:

        register(
            path,
            f"reports/{path.name}"
        )

    for path in COLAB_EXPORT_DOCUMENTS:

        register(
            path,
            path.name
        )

    expected_sources = (
        COLAB_EXPORT_EXPECTED_FILES - 2
    )

    if len(mapping) != expected_sources:

        raise ValueError(
            "Unexpected source file count."
        )

    return mapping


# ==========================================
# VALIDATE SOURCE CHECKSUMS
# ==========================================

def validate_source_checksums(
    readiness,
    source_mapping
):

    source_hashes = {
        destination: calculate_sha256(source)
        for destination, source
        in source_mapping.items()
    }

    for name, path in COLAB_EXPORT_DATASETS.items():

        expected_hash = readiness[
            "dataset_files"
        ][name]["sha256"]

        destination = f"datasets/{path.name}"

        actual_hash = source_hashes[destination]

        if actual_hash != expected_hash:

            raise ValueError(
                f"Dataset checksum mismatch: {name}"
            )

        logger.info(
            "Dataset checksum verified: %s",
            path.name
        )

    return source_hashes


# ==========================================
# COPY SOURCE FILES
# ==========================================

def copy_source_files(
    package_dir,
    source_mapping,
    source_hashes
):

    for relative_path, source in (
        source_mapping.items()
    ):

        destination = (
            package_dir / relative_path
        )

        destination.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        shutil.copy2(
            source,
            destination
        )

        copied_hash = calculate_sha256(
            destination
        )

        if copied_hash != source_hashes[relative_path]:

            raise ValueError(
                f"Copied file checksum mismatch: "
                f"{relative_path}"
            )

        logger.info(
            "Copied and verified: %s",
            relative_path
        )


# ==========================================
# GENERATE PORTABLE MODEL CONFIGURATION
# ==========================================

def create_model_config(
    package_dir,
    readiness
):

    configuration = {

        "project": "FoodBridge AI",

        "module": MODEL_NAME,

        "model_version": MODEL_VERSION,

        "export_version": COLAB_EXPORT_VERSION,

        "dataset_type": "SYNTHETIC",

        "problem_type": "REGRESSION",

        "random_state": RANDOM_STATE,

        "datasets": {
            name: f"datasets/{path.name}"
            for name, path
            in COLAB_EXPORT_DATASETS.items()
        },

        "features": {
            "model_features": MODEL_FEATURES,

            "categorical_features":
                MODEL_CATEGORICAL_FEATURES,

            "numerical_features":
                MODEL_NUMERICAL_FEATURES,

            "feature_roles":
                FINAL_FEATURE_ROLES,

            "target": TARGET_COLUMN
        },

        "forecast": {
            "protocol": FORECAST_PROTOCOL,

            "cutoff": FORECAST_CUTOFF,

            "horizon_days":
                FORECAST_HORIZON_DAYS,

            "beneficiary_assumption":
                BENEFICIARY_FEATURE_ASSUMPTION
        },

        "splits": {
            name: {
                **SPLIT_DATE_RANGES[name],

                "records":
                    EXPECTED_SPLIT_RECORDS[name]
            }
            for name in [
                "train",
                "validation",
                "test"
            ]
        },

        "evaluation": {

            "primary_metric": "mae",

            "metrics": [
                "mae",
                "rmse",
                "r2",
                "wape",
                "bias"
            ],

            "baseline_benchmark":
                readiness["baseline_benchmark"],

            "target_mae_improvement":
                TARGET_MAE_IMPROVEMENT
        },

        "training_protocol": {

            "random_split_allowed": False,

            "fit_preprocessing_on_train_only": True,

            "validation_for_model_selection": True,

            "test_reserved_for_final_evaluation": True,

            "rolling_one_day_ahead": True,

            "date_based_cross_validation": True
        },

        "excluded_model_features": [

            "ngo_id",

            "date",

            "available_food_stock",

            "days_since_last_donation",

            TARGET_COLUMN
        ],

        "dataset_summary":
            readiness["dataset_summary"],

        "known_limitations":
            readiness["known_limitations"],

        "production_ready": False
    }

    path = (
        package_dir
        / "metadata"
        / "model_config.json"
    )

    save_json(
        configuration,
        path
    )

    logger.info(
        "Portable model configuration generated."
    )

    return configuration


# ==========================================
# GENERATE EXPORT MANIFEST
# ==========================================

def create_manifest(package_dir):

    files = {}

    for path in sorted(
        package_dir.rglob("*")
    ):

        if not path.is_file():

            continue

        relative_path = (
            path.relative_to(package_dir)
            .as_posix()
        )

        files[relative_path] = {

            "size_bytes": path.stat().st_size,

            "sha256": calculate_sha256(path)
        }

    manifest = {

        "project": "FoodBridge AI",

        "package_name": COLAB_PACKAGE_NAME,

        "export_version": COLAB_EXPORT_VERSION,

        "model_version": MODEL_VERSION,

        "created_at": datetime.now(
            timezone.utc
        ).isoformat(),

        "checksum_algorithm": "SHA-256",

        "manifest_self_excluded": True,

        "tracked_files": len(files),

        "total_package_files": len(files) + 1,

        "files": files
    }

    if (
        manifest["total_package_files"]
        != COLAB_EXPORT_EXPECTED_FILES
    ):

        raise ValueError(
            "Unexpected package file count."
        )

    save_json(
        manifest,

        package_dir
        / "metadata"
        / "export_manifest.json"
    )

    logger.info(
        "Export manifest generated: %s tracked files",
        len(files)
    )

    return manifest


# ==========================================
# CREATE ZIP ARCHIVE
# ==========================================

def create_zip(
    package_dir,
    zip_path
):

    with zipfile.ZipFile(
        zip_path,

        mode="w",

        compression=zipfile.ZIP_DEFLATED,

        compresslevel=6

    ) as archive:

        for path in sorted(
            package_dir.rglob("*")
        ):

            if path.is_file():

                relative_path = (
                    path.relative_to(package_dir)
                    .as_posix()
                )

                archive.write(

                    path,

                    arcname=(
                        f"{COLAB_PACKAGE_NAME}/"
                        f"{relative_path}"
                    )
                )

    logger.info(
        "ZIP archive created."
    )


# ==========================================
# VERIFY ZIP CONTENTS
# ==========================================

def verify_zip(
    zip_path,
    package_dir
):

    prefix = f"{COLAB_PACKAGE_NAME}/"

    manifest_name = (
        prefix
        + "metadata/export_manifest.json"
    )

    with zipfile.ZipFile(
        zip_path,
        mode="r"
    ) as archive:

        # Verify ZIP CRC integrity

        damaged_file = archive.testzip()

        if damaged_file is not None:

            raise ValueError(
                f"Damaged ZIP entry: {damaged_file}"
            )

        archive_names = archive.namelist()

        if len(archive_names) != len(
            set(archive_names)
        ):

            raise ValueError(
                "Duplicate ZIP entries detected."
            )

        manifest = json.loads(
            archive.read(manifest_name)
        )

        expected_names = {

            prefix + name

            for name in manifest["files"]
        }

        expected_names.add(manifest_name)

        if set(archive_names) != expected_names:

            raise ValueError(
                "ZIP file inventory mismatch."
            )

        if (
            len(archive_names)
            != COLAB_EXPORT_EXPECTED_FILES
        ):

            raise ValueError(
                "Unexpected ZIP entry count."
            )

        verified_files = 0

        for relative_path, metadata in (
            manifest["files"].items()
        ):

            archive_path = (
                prefix + relative_path
            )

            digest = hashlib.sha256()

            size_bytes = 0

            with archive.open(
                archive_path
            ) as file:

                while True:

                    chunk = file.read(
                        1024 * 1024
                    )

                    if not chunk:

                        break

                    digest.update(chunk)

                    size_bytes += len(chunk)

            actual_hash = digest.hexdigest()

            if actual_hash != metadata["sha256"]:

                raise ValueError(
                    f"ZIP checksum mismatch: "
                    f"{relative_path}"
                )

            if size_bytes != metadata["size_bytes"]:

                raise ValueError(
                    f"ZIP file size mismatch: "
                    f"{relative_path}"
                )

            local_hash = calculate_sha256(
                package_dir / relative_path
            )

            if local_hash != actual_hash:

                raise ValueError(
                    f"Package and ZIP mismatch: "
                    f"{relative_path}"
                )

            verified_files += 1

            logger.info(
                "ZIP checksum verified: %s",
                relative_path
            )

        # Verify the manifest separately because
        # it cannot contain its own checksum.

        manifest_bytes = archive.read(
            manifest_name
        )

        local_manifest_bytes = (
            package_dir
            / "metadata"
            / "export_manifest.json"
        ).read_bytes()

        if manifest_bytes != local_manifest_bytes:

            raise ValueError(
                "Manifest content mismatch."
            )

    return {

        "zip_crc_integrity": "PASSED",

        "zip_file_inventory": "PASSED",

        "tracked_file_checksums": "PASSED",

        "manifest_content": "PASSED",

        "verified_tracked_files":
            verified_files,

        "total_verified_files":
            verified_files + 1
    }


# ==========================================
# VERIFY SOURCE PRESERVATION
# ==========================================

def verify_source_preservation(
    source_mapping,
    source_hashes
):

    for relative_path, source in (
        source_mapping.items()
    ):

        actual_hash = calculate_sha256(
            source
        )

        if actual_hash != source_hashes[relative_path]:

            raise ValueError(
                f"Source file changed: {source}"
            )

    logger.info(
        "All original source files remain unchanged."
    )


# ==========================================
# BUILD EXPORT REPORT
# ==========================================

def create_export_report(
    manifest,
    verification,
    source_mapping,
    readiness
):

    package_size = sum(

        path.stat().st_size

        for path in COLAB_PACKAGE_DIR.rglob("*")

        if path.is_file()
    )

    zip_size = COLAB_ZIP_PATH.stat().st_size

    compression_savings = (

        (1 - zip_size / package_size) * 100

        if package_size > 0

        else 0
    )

    report = {

        "project": "FoodBridge AI",

        "module": MODEL_NAME,

        "model_version": MODEL_VERSION,

        "export_version": COLAB_EXPORT_VERSION,

        "created_at": datetime.now(
            timezone.utc
        ).isoformat(),

        "package_name": COLAB_PACKAGE_NAME,

        "package_directory": str(
            COLAB_PACKAGE_DIR
        ),

        "zip_path": str(COLAB_ZIP_PATH),

        "zip_sha256": calculate_sha256(
            COLAB_ZIP_PATH
        ),

        "source_files": len(source_mapping),

        "generated_metadata_files": 2,

        "total_package_files":
            manifest["total_package_files"],

        "package_size_bytes": package_size,

        "zip_size_bytes": zip_size,

        "package_size_mib": round(
            package_size / (1024 ** 2),
            4
        ),

        "zip_size_mib": round(
            zip_size / (1024 ** 2),
            4
        ),

        "compression_savings_percentage": round(
            compression_savings,
            4
        ),

        "verification": verification,

        "dataset_summary":
            readiness["dataset_summary"],

        "baseline_benchmark":
            readiness["baseline_benchmark"],

        "source_files_unchanged": True,

        "test_metrics_calculated": False,

        "ml_model_trained": False,

        "google_drive_uploaded": False,

        "overall_status": "READY_FOR_COLAB_UPLOAD"
    }

    save_json(
        report,
        COLAB_EXPORT_REPORT_PATH
    )

    return report


# ==========================================
# MAIN EXECUTION
# ==========================================

def main():

    try:

        logger.info(
            "Starting Google Colab dataset export."
        )

        readiness = validate_readiness()

        source_mapping = build_source_mapping()

        source_hashes = validate_source_checksums(
            readiness,
            source_mapping
        )

        EXPORT_DIR.mkdir(
            parents=True,
            exist_ok=True
        )

        # Prevent accidental replacement of
        # previously generated export packages.

        if (
            COLAB_PACKAGE_DIR.exists()
            or COLAB_ZIP_PATH.exists()
            or COLAB_EXPORT_REPORT_PATH.exists()
        ):

            raise FileExistsError(
                "An export artifact already exists. "
                "Preserve or rename the existing "
                "artifacts before exporting again."
            )

        # Build and verify in a temporary directory
        # before publishing the final artifacts.

        with tempfile.TemporaryDirectory(

            prefix="colab_export_",

            dir=EXPORT_DIR

        ) as temporary_dir:

            temporary_dir = Path(
                temporary_dir
            )

            staged_package = (
                temporary_dir
                / COLAB_PACKAGE_NAME
            )

            staged_package.mkdir()

            staged_zip = (
                temporary_dir
                / f"{COLAB_PACKAGE_NAME}.zip"
            )

            copy_source_files(
                staged_package,
                source_mapping,
                source_hashes
            )

            create_model_config(
                staged_package,
                readiness
            )

            manifest = create_manifest(
                staged_package
            )

            create_zip(
                staged_package,
                staged_zip
            )

            verification = verify_zip(
                staged_zip,
                staged_package
            )

            verify_source_preservation(
                source_mapping,
                source_hashes
            )

            staged_package.rename(
                COLAB_PACKAGE_DIR
            )

            staged_zip.rename(
                COLAB_ZIP_PATH
            )

        report = create_export_report(
            manifest,
            verification,
            source_mapping,
            readiness
        )

        print("\n" + "=" * 100)

        print(
            "FOODBRIDGE AI - GOOGLE COLAB EXPORT"
        )

        print("=" * 100)

        print("\nPACKAGE INFORMATION")

        print(
            "Package name:",
            report["package_name"]
        )

        print(
            "Export version:",
            report["export_version"]
        )

        print(
            "Source files:",
            report["source_files"]
        )

        print(
            "Generated metadata files:",
            report["generated_metadata_files"]
        )

        print(
            "Total package files:",
            report["total_package_files"]
        )

        print("\nPACKAGE SIZE")

        print(
            "Uncompressed size:",
            report["package_size_mib"],
            "MiB"
        )

        print(
            "ZIP size:",
            report["zip_size_mib"],
            "MiB"
        )

        print(
            "Compression savings:",
            report["compression_savings_percentage"],
            "%"
        )

        print("\nINTEGRITY VERIFICATION")

        for name, value in verification.items():

            print(f"{name}: {value}")

        print("\nZIP SHA-256")

        print(report["zip_sha256"])

        print("\nOUTPUT PATHS")

        print(
            "Package:",
            COLAB_PACKAGE_DIR
        )

        print(
            "ZIP:",
            COLAB_ZIP_PATH
        )

        print(
            "Report:",
            COLAB_EXPORT_REPORT_PATH
        )

        print("\n" + "=" * 100)

        print("Source files unchanged: True")

        print("Test metrics calculated: False")

        print("ML model trained: False")

        print("Google Drive uploaded: False")

        print(
            "Overall status:",
            report["overall_status"]
        )

        print("=" * 100)

        return 0

    except Exception:

        logger.exception(
            "Google Colab dataset export failed."
        )

        return 1


if __name__ == "__main__":

    sys.exit(main())