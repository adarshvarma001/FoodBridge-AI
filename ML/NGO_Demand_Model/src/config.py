from pathlib import Path

# ==========================================
# PROJECT PATHS
# ==========================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

DATASET_DIR = PROJECT_ROOT / "datasets"
RAW_DATA_DIR = DATASET_DIR / "raw"
PROCESSED_DATA_DIR = DATASET_DIR / "processed"

MODEL_DIR = PROJECT_ROOT / "models"
RESULTS_DIR = PROJECT_ROOT / "results"
REPORTS_DIR = RESULTS_DIR / "reports"
FIGURES_DIR = RESULTS_DIR / "figures"

# ==========================================
# DATASET PATHS
# ==========================================

DATASET_PATHS = {
    "city_master": RAW_DATA_DIR /
        "foodbridge_city_master_synthetic.csv",

    "ngo_master": RAW_DATA_DIR /
        "foodbridge_ngo_master_synthetic.csv",

    "ngo_proximity": RAW_DATA_DIR /
        "foodbridge_ngo_proximity_synthetic.csv",

    "ngo_demand": RAW_DATA_DIR /
        "foodbridge_ngo_demand_synthetic.csv"
}

VALIDATION_REPORT_PATH = (
    REPORTS_DIR / "dataset_validation_report.json"
)

# ==========================================
# MODEL CONFIGURATION
# ==========================================

MODEL_NAME = "FoodBridge AI NGO Demand Prediction"
MODEL_VERSION = "foodbridge_ngo_demand_v1"

TARGET_COLUMN = "expected_meal_demand"

RANDOM_STATE = 42
FORECAST_HORIZON_DAYS = 1

# ==========================================
# EXPECTED DATASET DIMENSIONS
# ==========================================

EXPECTED_SHAPES = {
    "city_master": (20, 5),
    "ngo_master": (300, 14),
    "ngo_proximity": (1500, 7),
    "ngo_demand": (109500, 17)
}

# ==========================================
# EXPECTED DATASET SCHEMAS
# ==========================================

EXPECTED_SCHEMAS = {

    "city_master": {
        "city_id": "string",
        "city": "string",
        "state": "string",
        "city_latitude": "float",
        "city_longitude": "float"
    },

    "ngo_master": {
        "ngo_id": "string",
        "ngo_name": "string",
        "city_id": "string",
        "city": "string",
        "state": "string",
        "area_zone": "string",
        "ngo_type": "string",
        "beneficiary_group": "string",
        "latitude": "float",
        "longitude": "float",
        "service_radius_km": "float",
        "daily_capacity_meals": "integer",
        "current_beneficiaries": "integer",
        "is_synthetic": "boolean"
    },

    "ngo_proximity": {
        "source_ngo_id": "string",
        "source_city": "string",
        "nearest_rank": "integer",
        "nearest_ngo_id": "string",
        "nearest_city": "string",
        "distance_km": "float",
        "estimated_travel_time_min": "float"
    },

    "ngo_demand": {
        "ngo_id": "string",
        "date": "date",
        "city": "string",
        "ngo_type": "string",
        "beneficiary_group": "string",
        "daily_capacity_meals": "integer",
        "current_beneficiaries": "integer",
        "previous_day_demand": "float",
        "previous_week_avg_demand": "float",
        "previous_month_avg_demand": "float",
        "available_food_stock": "float",
        "days_since_last_donation": "integer",
        "day_of_week": "integer",
        "month": "integer",
        "is_weekend": "integer",
        "is_holiday": "integer",
        "expected_meal_demand": "integer"
    }
}

# ==========================================
# PRIMARY KEYS
# ==========================================

PRIMARY_KEYS = {
    "city_master": ["city_id"],
    "ngo_master": ["ngo_id"],
    "ngo_proximity": ["source_ngo_id", "nearest_rank"],
    "ngo_demand": ["ngo_id", "date"]
}

# ==========================================
# RELATIONAL INTEGRITY CONFIGURATION
# ==========================================

RELATIONAL_REPORT_PATH = (
    REPORTS_DIR / "relational_integrity_report.json"
)

EXPECTED_NEIGHBOURS_PER_NGO = 5

# ==========================================
# HISTORICAL DEMAND CONFIGURATION
# ==========================================

HISTORICAL_REPORT_PATH = (
    REPORTS_DIR / "historical_demand_report.json"
)

HISTORICAL_MISMATCH_PATH = (
    REPORTS_DIR / "historical_feature_mismatches.csv"
)

HISTORICAL_START_DATE = "2025-01-01"
HISTORICAL_END_DATE = "2025-12-31"

EXPECTED_DAYS_PER_NGO = 365

WEEKLY_WINDOW = 7
MONTHLY_WINDOW = 30

HISTORICAL_TOLERANCE = 0.005001

HISTORICAL_FEATURES = [
    "previous_day_demand",
    "previous_week_avg_demand",
    "previous_month_avg_demand"
]

# ==========================================
# HISTORICAL DEMAND CONFIGURATION
# ==========================================

HISTORICAL_REPORT_PATH = (
    REPORTS_DIR / "historical_demand_report.json"
)

HISTORICAL_MISMATCH_PATH = (
    REPORTS_DIR / "historical_feature_mismatches.csv"
)

HISTORICAL_START_DATE = "2025-01-01"
HISTORICAL_END_DATE = "2025-12-31"

EXPECTED_DAYS_PER_NGO = 365

WEEKLY_WINDOW = 7
MONTHLY_WINDOW = 30

HISTORICAL_TOLERANCE = 0.005001

HISTORICAL_FEATURES = [
    "previous_day_demand",
    "previous_week_avg_demand",
    "previous_month_avg_demand"
]

# ==========================================
# CALENDAR VALIDATION CONFIGURATION
# ==========================================

CALENDAR_REPORT_PATH = (
    REPORTS_DIR / "calendar_validation_report.json"
)

CALENDAR_MISMATCH_PATH = (
    REPORTS_DIR / "calendar_feature_mismatches.csv"
)

HOLIDAY_CONFLICT_PATH = (
    REPORTS_DIR / "holiday_conflicts.csv"
)

WEEKEND_DAYS = [5, 6]

CALENDAR_FEATURES = [
    "day_of_week",
    "month",
    "is_weekend",
    "is_holiday"
]

# ==========================================
# DATA LEAKAGE AUDIT CONFIGURATION
# ==========================================

LEAKAGE_REPORT_PATH = (
    REPORTS_DIR / "data_leakage_report.json"
)

CORRELATION_REPORT_PATH = (
    REPORTS_DIR / "feature_target_correlation.csv"
)

BASELINE_REPORT_PATH = (
    REPORTS_DIR / "baseline_forecasting_report.csv"
)

FEATURE_AUDIT_PATH = (
    REPORTS_DIR / "feature_availability_audit.csv"
)

BASELINE_TEST_FRACTION = 0.20

HIGH_CORRELATION_THRESHOLD = 0.95

FORECAST_KNOWN_FEATURES = [
    "city",
    "ngo_type",
    "beneficiary_group",
    "daily_capacity_meals",
    "previous_day_demand",
    "previous_week_avg_demand",
    "previous_month_avg_demand",
    "day_of_week",
    "month",
    "is_weekend"
]

CONDITIONAL_FEATURES = [
    "current_beneficiaries",
    "available_food_stock",
    "days_since_last_donation"
]

# ==========================================
# IMPROVED SYNTHETIC DATASET CONFIGURATION
# ==========================================

GENERATION_START_DATE = "2023-01-01"
GENERATION_END_DATE = "2025-12-31"

GENERATION_RANDOM_STATE = 42

HISTORY_WARMUP_DAYS = 30

EXPECTED_NGO_COUNT = 300
EXPECTED_CITY_COUNT = 20

EXPECTED_GENERATED_DAYS = 1096

EXPECTED_GENERATED_RECORDS = (
    EXPECTED_NGO_COUNT
    * EXPECTED_GENERATED_DAYS
)

EXPECTED_MODEL_READY_RECORDS = (
    EXPECTED_NGO_COUNT
    * (
        EXPECTED_GENERATED_DAYS
        - HISTORY_WARMUP_DAYS
    )
)

# Output paths

HOLIDAY_CALENDAR_PATH = (
    PROCESSED_DATA_DIR
    / "foodbridge_holiday_calendar.csv"
)

GENERATED_DEMAND_PATH = (
    PROCESSED_DATA_DIR
    / "foodbridge_ngo_demand_v1.csv"
)

MODEL_READY_DATASET_PATH = (
    PROCESSED_DATA_DIR
    / "foodbridge_ngo_demand_model_ready.csv"
)

GENERATION_REPORT_PATH = (
    REPORTS_DIR
    / "dataset_generation_report.json"
)

DATASET_DESIGN_PATH = (
    PROJECT_ROOT
    / "DATASET_DESIGN.md"
)

# Chronological split configuration

TRAIN_END_DATE = "2024-12-31"

VALIDATION_START_DATE = "2025-01-01"
VALIDATION_END_DATE = "2025-06-30"

TEST_START_DATE = "2025-07-01"
TEST_END_DATE = "2025-12-31"

# Candidate model features

MODEL_CATEGORICAL_FEATURES = [
    "city",
    "ngo_type",
    "beneficiary_group"
]

MODEL_NUMERICAL_FEATURES = [
    "daily_capacity_meals",
    "current_beneficiaries",
    "previous_day_demand",
    "previous_week_avg_demand",
    "previous_month_avg_demand",
    "day_of_week",
    "month",
    "is_weekend",
    "is_holiday"
]

MODEL_FEATURES = (
    MODEL_CATEGORICAL_FEATURES
    + MODEL_NUMERICAL_FEATURES
)

OPTIONAL_MODEL_FEATURES = [
    "ngo_id",
    "available_food_stock",
    "days_since_last_donation"
]

IDENTIFIER_COLUMNS = [
    "ngo_id",
    "date"
]

ALLOCATION_FEATURES = [
    "daily_capacity_meals",
    "available_food_stock",
    "days_since_last_donation"
]

# Synthetic generation parameters
# Initial simulation assumptions

GENERATION_PARAMETERS = {
    "annual_growth_range": (0.01, 0.08),

    "meals_per_beneficiary_range": (0.8, 2.2),

    "seasonal_amplitude_range": (0.03, 0.15),

    "weekend_multiplier_range": (0.95, 1.12),

    "holiday_multiplier_range": (0.90, 1.20),

    "historical_persistence_range": (0.20, 0.65),

    "random_noise_std_range": (0.03, 0.10),

    "unexpected_event_probability": 0.03,

    "unexpected_event_multiplier_range": (
        0.80,
        1.35
    )
}

# ==========================================
# HOLIDAY CALENDAR CONFIGURATION
# ==========================================

HOLIDAY_CALENDAR_REPORT_PATH = (
    REPORTS_DIR / "holiday_calendar_report.json"
)

HOLIDAY_COUNTRY_CODE = "IN"

HOLIDAY_YEARS = [
    2023,
    2024,
    2025
]

EXPECTED_HOLIDAY_CALENDAR_RECORDS = (
    EXPECTED_CITY_COUNT
    * EXPECTED_GENERATED_DAYS
)

HOLIDAY_CALENDAR_COLUMNS = [
    "date",
    "city_id",
    "city",
    "state",
    "day_of_week",
    "month",
    "is_weekend",
    "is_holiday",
    "holiday_name",
    "holiday_type"
]

STATE_HOLIDAY_CODES = {
    "Andaman and Nicobar Islands": "AN",
    "Andhra Pradesh": "AP",
    "Arunachal Pradesh": "AR",
    "Assam": "AS",
    "Bihar": "BR",
    "Chandigarh": "CH",
    "Chhattisgarh": "CG",
    "Delhi": "DL",
    "New Delhi": "DL",
    "NCT of Delhi": "DL",
    "Goa": "GA",
    "Gujarat": "GJ",
    "Haryana": "HR",
    "Himachal Pradesh": "HP",
    "Jammu and Kashmir": "JK",
    "Jharkhand": "JH",
    "Karnataka": "KA",
    "Kerala": "KL",
    "Ladakh": "LA",
    "Lakshadweep": "LD",
    "Madhya Pradesh": "MP",
    "Maharashtra": "MH",
    "Manipur": "MN",
    "Meghalaya": "ML",
    "Mizoram": "MZ",
    "Nagaland": "NL",
    "Odisha": "OD",
    "Orissa": "OD",
    "Puducherry": "PY",
    "Pondicherry": "PY",
    "Punjab": "PB",
    "Rajasthan": "RJ",
    "Sikkim": "SK",
    "Tamil Nadu": "TN",
    "Telangana": "TS",
    "Tripura": "TR",
    "Uttar Pradesh": "UP",
    "Uttarakhand": "UK",
    "West Bengal": "WB",
    "Dadra and Nagar Haveli and Daman and Diu": "DH"
}

# ==========================================
# SYNTHETIC SIMULATION CONFIGURATION
# ==========================================

SIMULATION_PROFILE_PATH = (
    PROCESSED_DATA_DIR
    / "foodbridge_ngo_simulation_profiles.csv"
)

BENEFICIARY_VARIATION_STD = 0.025

INITIAL_STOCK_RATIO_RANGE = (
    0.10,
    0.40
)

DONATION_ARRIVAL_PROBABILITY_RANGE = (
    0.20,
    0.55
)

DONATION_QUANTITY_RATIO_RANGE = (
    0.15,
    0.80
)

STOCK_RETENTION_FACTOR = 0.95

GENERATED_DEMAND_COLUMNS = [
    "ngo_id",
    "date",
    "city",
    "ngo_type",
    "beneficiary_group",
    "daily_capacity_meals",
    "current_beneficiaries",
    "previous_day_demand",
    "previous_week_avg_demand",
    "previous_month_avg_demand",
    "available_food_stock",
    "days_since_last_donation",
    "day_of_week",
    "month",
    "is_weekend",
    "is_holiday",
    "expected_meal_demand"
]

# ==========================================
# INVENTORY SIMULATION REFINEMENT
# ==========================================

PROCUREMENT_PROBABILITY_RANGE = (
    0.70,
    0.95
)

PROCUREMENT_QUANTITY_RATIO_RANGE = (
    0.15,
    0.65
)

INVENTORY_RANDOM_STATE = 43

# ==========================================
# INVENTORY COMPARISON CONFIGURATION
# ==========================================

INITIAL_DATASET_BACKUP_DIR = (
    DATASET_DIR / "backup_v1_initial"
)

INVENTORY_COMPARISON_REPORT_PATH = (
    REPORTS_DIR
    / "inventory_comparison_report.json"
)

INVENTORY_COMPARISON_CSV_PATH = (
    REPORTS_DIR
    / "inventory_comparison_summary.csv"
)

# ==========================================
# FINAL DATASET VALIDATION CONFIGURATION
# ==========================================

FINAL_VALIDATION_REPORT_PATH = (
    REPORTS_DIR
    / "final_dataset_validation_report.json"
)

FINAL_VALIDATION_CHECKS_PATH = (
    REPORTS_DIR
    / "final_dataset_validation_checks.csv"
)

FINAL_HISTORICAL_MISMATCH_PATH = (
    REPORTS_DIR
    / "final_historical_feature_mismatches.csv"
)

FINAL_BASELINE_REPORT_PATH = (
    REPORTS_DIR
    / "final_baseline_forecasting_report.csv"
)

FINAL_CORRELATION_REPORT_PATH = (
    REPORTS_DIR
    / "final_feature_target_correlation.csv"
)

FINAL_STATISTICAL_REPORT_PATH = (
    REPORTS_DIR
    / "final_statistical_analysis.json"
)

FINAL_FEATURE_AUDIT_PATH = (
    REPORTS_DIR
    / "final_feature_availability_audit.csv"
)

DATASET_READINESS_REPORT_PATH = (
    REPORTS_DIR
    / "dataset_readiness_report.json"
)


# ==========================================
# EXPECTED FINAL DATASET DIMENSIONS
# ==========================================

EXPECTED_FINAL_HISTORICAL_SHAPE = (
    328800,
    17
)

EXPECTED_FINAL_MODEL_READY_SHAPE = (
    319800,
    17
)

EXPECTED_FINAL_PROFILE_SHAPE = (
    300,
    11
)

EXPECTED_FINAL_CALENDAR_SHAPE = (
    21920,
    10
)

EXPECTED_FINAL_HISTORICAL_MISSING_VALUES = 900

EXPECTED_FINAL_MODEL_READY_MISSING_VALUES = 0

EXPECTED_WARMUP_RECORDS = 9000

EXPECTED_MODEL_READY_START_DATE = "2023-01-31"

EXPECTED_MODEL_READY_DAYS_PER_NGO = 1066


# ==========================================
# EXPECTED CHRONOLOGICAL SPLITS
# ==========================================

EXPECTED_SPLIT_RECORDS = {
    "train": 210300,
    "validation": 54300,
    "test": 55200
}

EXPECTED_SPLIT_DAYS = {
    "train": 701,
    "validation": 181,
    "test": 184
}


# ==========================================
# FINAL HISTORICAL VALIDATION
# ==========================================

FINAL_HISTORICAL_TOLERANCE = 0.005001

FINAL_HISTORICAL_WINDOWS = {
    "previous_day_demand": 1,
    "previous_week_avg_demand": 7,
    "previous_month_avg_demand": 30
}


# ==========================================
# FORECASTING BASELINES
# ==========================================

BASELINE_MODELS = [
    "previous_day",
    "previous_week_average",
    "previous_month_average",
    "seasonal_naive_7_day",
    "ngo_training_mean",
    "global_training_mean"
]

FORECAST_EVALUATION_METRICS = [
    "MAE",
    "RMSE",
    "R2",
    "WAPE",
    "BIAS"
]


# ==========================================
# FINAL DATASET FEATURE ROLES
# ==========================================

FINAL_FEATURE_ROLES = {
    "ngo_id": "IDENTIFIER",
    "date": "TEMPORAL_IDENTIFIER",

    "city": "MODEL_FEATURE",
    "ngo_type": "MODEL_FEATURE",
    "beneficiary_group": "MODEL_FEATURE",

    "daily_capacity_meals": "MODEL_FEATURE",
    "current_beneficiaries": "MODEL_FEATURE",

    "previous_day_demand": "MODEL_FEATURE",
    "previous_week_avg_demand": "MODEL_FEATURE",
    "previous_month_avg_demand": "MODEL_FEATURE",

    "available_food_stock": "ALLOCATION_FEATURE",
    "days_since_last_donation": "OPERATIONAL_FEATURE",

    "day_of_week": "MODEL_FEATURE",
    "month": "MODEL_FEATURE",
    "is_weekend": "MODEL_FEATURE",
    "is_holiday": "MODEL_FEATURE",

    "expected_meal_demand": "TARGET"
}

FINAL_DATASET_VERSION = "foodbridge_ngo_demand_v1"

FINAL_DATASET_TYPE = "SYNTHETIC"

# ==========================================
# FINAL STRUCTURAL VALIDATION
# ==========================================

FINAL_STRUCTURAL_REPORT_PATH = (
    REPORTS_DIR
    / "final_structural_validation_report.json"
)

FINAL_STRUCTURAL_CHECKS_PATH = (
    REPORTS_DIR
    / "final_structural_validation_checks.csv"
)

# ==========================================
# FINAL HISTORICAL RECONSTRUCTION
# ==========================================

FINAL_HISTORY_REPORT_PATH = (
    REPORTS_DIR
    / "final_historical_reconstruction_report.json"
)

FINAL_HISTORY_CHECKS_PATH = (
    REPORTS_DIR
    / "final_historical_reconstruction_checks.csv"
)

# ==========================================
# FINAL CHRONOLOGICAL SPLIT VALIDATION
# ==========================================

FINAL_SPLIT_REPORT_PATH = (
    REPORTS_DIR
    / "final_chronological_split_report.json"
)

FINAL_SPLIT_CHECKS_PATH = (
    REPORTS_DIR
    / "final_chronological_split_checks.csv"
)

FINAL_SPLIT_SUMMARY_PATH = (
    REPORTS_DIR
    / "final_chronological_split_summary.csv"
)

SPLIT_DATE_RANGES = {
    "train": {
        "start": EXPECTED_MODEL_READY_START_DATE,
        "end": TRAIN_END_DATE
    },

    "validation": {
        "start": VALIDATION_START_DATE,
        "end": VALIDATION_END_DATE
    },

    "test": {
        "start": TEST_START_DATE,
        "end": TEST_END_DATE
    }
}

# ==========================================
# FINAL DATA LEAKAGE AUDIT
# ==========================================

FINAL_LEAKAGE_REPORT_PATH = (
    REPORTS_DIR
    / "final_data_leakage_report.json"
)

FINAL_LEAKAGE_CHECKS_PATH = (
    REPORTS_DIR
    / "final_data_leakage_checks.csv"
)

FORECAST_PROTOCOL = "ROLLING_ONE_DAY_AHEAD"

FORECAST_CUTOFF = "END_OF_PREVIOUS_DAY"

EXCLUDED_MODEL_COLUMNS = [
    "ngo_id",
    "date",
    "available_food_stock",
    "days_since_last_donation",
    TARGET_COLUMN
]

CONDITIONAL_MODEL_FEATURES = [
    "current_beneficiaries"
]

FINAL_HIGH_CORRELATION_THRESHOLD = 0.95

BENEFICIARY_FEATURE_ASSUMPTION = (
    "Planned or estimated beneficiary count "
    "available before the forecast cutoff."
)

# ==========================================
# FINAL STATISTICAL DISTRIBUTION ANALYSIS
# ==========================================

FINAL_STATISTICAL_REPORT_PATH = (
    REPORTS_DIR / "final_statistical_analysis_report.json"
)

FINAL_NUMERICAL_STATS_PATH = (
    REPORTS_DIR / "final_numerical_statistics.csv"
)

FINAL_CATEGORICAL_STATS_PATH = (
    REPORTS_DIR / "final_categorical_statistics.csv"
)

FINAL_OUTLIER_REPORT_PATH = (
    REPORTS_DIR / "final_outlier_analysis.csv"
)

FINAL_DISTRIBUTION_DRIFT_PATH = (
    REPORTS_DIR / "final_distribution_drift.csv"
)

FINAL_STATISTICAL_FIGURES_DIR = (
    FIGURES_DIR / "statistical_analysis"
)

IQR_MULTIPLIER = 1.5

DRIFT_MODERATE_THRESHOLD = 0.10

DRIFT_HIGH_THRESHOLD = 0.25

# ==========================================
# FINAL BASELINE FORECASTING EVALUATION
# ==========================================

FINAL_BASELINE_EVALUATION_REPORT_PATH = (
    REPORTS_DIR / "final_baseline_evaluation_report.json"
)

FINAL_BASELINE_METRICS_PATH = (
    REPORTS_DIR / "final_baseline_metrics.csv"
)

FINAL_BASELINE_PREDICTIONS_PATH = (
    REPORTS_DIR / "final_baseline_predictions.csv"
)

FINAL_BASELINE_NGO_METRICS_PATH = (
    REPORTS_DIR / "final_baseline_ngo_metrics.csv"
)

FINAL_BASELINE_CITY_METRICS_PATH = (
    REPORTS_DIR / "final_baseline_city_metrics.csv"
)

FINAL_BASELINE_MONTHLY_METRICS_PATH = (
    REPORTS_DIR / "final_baseline_monthly_metrics.csv"
)

FINAL_BASELINE_FIGURES_DIR = (
    FIGURES_DIR / "baseline_evaluation"
)

BASELINE_PRIMARY_METRIC = "mae"

SEASONAL_LAG_DAYS = 7

BASELINE_EVALUATION_SPLIT = "validation"

# ==========================================
# FINAL DATASET READINESS REPORT
# ==========================================

FINAL_READINESS_REPORT_PATH = (
    REPORTS_DIR / "final_dataset_readiness_report.json"
)

FINAL_READINESS_CHECKS_PATH = (
    REPORTS_DIR / "final_dataset_readiness_checks.csv"
)

FINAL_DATASET_CARD_PATH = (
    PROJECT_ROOT / "DATASET_CARD.md"
)

FINAL_READINESS_STATUS = "READY_FOR_ML_DEVELOPMENT"

EXPECTED_BASELINE_COUNT = 6

EXPECTED_STATISTICAL_FIGURES = 12

EXPECTED_BASELINE_FIGURES = 7

TARGET_MAE_IMPROVEMENT = 0.15

# ==========================================
# GOOGLE COLAB DATASET EXPORT
# ==========================================

EXPORT_DIR = PROJECT_ROOT / "exports"

COLAB_PACKAGE_NAME = (
    "foodbridge_ngo_demand_v1_colab"
)

COLAB_PACKAGE_DIR = (
    EXPORT_DIR / COLAB_PACKAGE_NAME
)

COLAB_ZIP_PATH = (
    EXPORT_DIR / f"{COLAB_PACKAGE_NAME}.zip"
)

COLAB_EXPORT_REPORT_PATH = (
    REPORTS_DIR / "colab_export_report.json"
)

COLAB_EXPORT_VERSION = "1.0.0"

COLAB_EXPORT_DATASETS = {
    "historical": GENERATED_DEMAND_PATH,

    "model_ready": MODEL_READY_DATASET_PATH,

    "holiday_calendar": HOLIDAY_CALENDAR_PATH,

    "simulation_profiles": SIMULATION_PROFILE_PATH
}

COLAB_EXPORT_REPORTS = [
    FINAL_READINESS_REPORT_PATH,

    FINAL_BASELINE_EVALUATION_REPORT_PATH,

    FINAL_BASELINE_METRICS_PATH,

    REPORTS_DIR
    / "final_chronological_split_summary.csv",

    REPORTS_DIR
    / "final_feature_availability_audit.csv",

    FINAL_LEAKAGE_REPORT_PATH
]

COLAB_EXPORT_DOCUMENTS = [
    FINAL_DATASET_CARD_PATH,

    DATASET_DESIGN_PATH,

    PROJECT_ROOT / "requirements.txt"
]

COLAB_EXPORT_EXPECTED_FILES = 15