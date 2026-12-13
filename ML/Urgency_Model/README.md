# FoodBridge AI — Donation Urgency Prediction Model

## 1. Overview

The Donation Urgency Prediction Model is a machine learning component of FoodBridge AI, an Agentic AI-based intelligent surplus food redistribution and humanitarian logistics platform.

The model classifies food donations into HIGH, MEDIUM and LOW urgency levels based on food characteristics, storage conditions, remaining usable time and pickup deadlines.

It is designed to support donation prioritization and future integration with NGO demand prediction, intelligent matching and redistribution agents.

## 2. Objectives

- Predict the urgency level of surplus food donations.
- Support time-sensitive food redistribution.
- Validate donation information before inference.
- Identify donations requiring manual assessment.
- Provide consistent and structured prediction responses.
- Enable integration with backend services and agentic AI workflows.

## 3. Technology Stack

| Technology | Version |
|---|---|
| Python | 3.11.9 |
| NumPy | 2.2.6 |
| Pandas | 2.2.3 |
| Scikit-learn | 1.6.1 |
| SciPy | 1.15.3 |
| Joblib | 1.6.0 |
| Matplotlib | 3.10.1 |
| Seaborn | 0.13.2 |
| Pytest | 8.3.5 |

## 4. System Architecture

The prediction pipeline consists of the following stages:

1. Donation input collection
2. Input schema validation
3. Preliminary logistical eligibility assessment
4. Feature preprocessing
5. Logistic Regression inference
6. Urgency classification
7. Structured JSON response generation

Invalid donations are rejected before inference. Donations requiring manual assessment are assigned REVIEW status and are not automatically classified.

## 5. Dataset

The model was developed using a synthetic food donation dataset.

| Attribute | Value |
|---|---|
| Total records | 10,000 |
| Total dataset columns | 12 |
| Model input features | 10 |
| Training records | 8,000 |
| Testing records | 2,000 |
| Target classes | 3 |
| Duplicate records | 0 |
| Random state | 42 |

The target variable is `urgency_level`. The `urgency_score` column is excluded from model input features.

### Input Features

| Feature | Data Type |
|---|---|
| food_type | Categorical |
| food_category | Categorical |
| quantity_kg | Numerical |
| meal_count | Numerical |
| food_age_hours | Numerical |
| storage_condition | Categorical |
| remaining_usable_hours | Numerical |
| pickup_deadline_hours | Numerical |
| packaging_type | Categorical |
| preparation_hour | Numerical |

## 6. Model Development

The selected model is Logistic Regression with a preprocessing pipeline.

### Preprocessing

- OneHotEncoder for categorical features.
- StandardScaler for numerical features.
- LabelEncoder for target classes.
- ColumnTransformer for feature transformation.
- Scikit-learn Pipeline for unified preprocessing and inference.

### Model Configuration

| Parameter | Value |
|---|---|
| Algorithm | Logistic Regression |
| Solver | lbfgs |
| Maximum iterations | 3000 |
| Regularization parameter C | 1.0 |
| Random state | 42 |
| Cross-validation | Stratified 5-fold |
| Model version | foodbridge_urgency_v1_scaled |

## 7. Model Performance

| Evaluation Metric | Result |
|---|---|
| Test accuracy | 90.90% |
| Weighted precision | 91.06% |
| Weighted recall | 90.90% |
| Weighted F1-score | 90.94% |
| Macro F1-score | 90.84% |
| Mean cross-validation accuracy | 89.92% |
| Cross-validation standard deviation | 0.65 percentage points |
| Original and retrained prediction agreement | 100% |

### Confusion Matrix

Rows represent actual classes and columns represent predicted classes.

| Actual / Predicted | HIGH | LOW | MEDIUM |
|---|---:|---:|---:|
| HIGH | 460 | 0 | 46 |
| LOW | 0 | 368 | 35 |
| MEDIUM | 82 | 19 | 990 |

These results were obtained from synthetic data and do not establish real-world generalization.

## 8. Project Structure

```text
Urgency_Model/
├── datasets/
│   └── foodbridge_urgency_dataset.csv
├── models/
│   ├── foodbridge_urgency_model.pkl
│   └── foodbridge_urgency_retrained.pkl
├── notebooks/
│   └── FBAI_dataset (1).ipynb
├── results/
│   ├── training_metrics.json
│   ├── test_report.xml
│   └── smoke_test_report.txt
├── src/
│   ├── __init__.py
│   ├── config.py
│   ├── train.py
│   ├── validation.py
│   ├── eligibility.py
│   └── predict.py
├── tests/
│   ├── __init__.py
│   ├── conftest.py
│   ├── smoke_test.py
│   ├── test_validation.py
│   ├── test_eligibility.py
│   └── test_prediction.py
├── requirements.txt
├── requirements-dev.txt
├── requirements-lock.txt
├── pytest.ini
├── .gitignore
├── MODEL_CARD.md
└── README.md
```

## 9. Installation

Open a terminal in the Urgency_Model directory.

### Create a virtual environment

```powershell
python -m venv .venv
```

### Activate the virtual environment on Windows

```powershell
.\.venv\Scripts\Activate.ps1
```

### Install core dependencies

```powershell
python -m pip install -r requirements.txt
```

### Install development dependencies

```powershell
python -m pip install -r requirements-dev.txt
```

### Verify dependency compatibility

```powershell
python -m pip check
```

## 10. Model Training

Execute the standalone training module:

```powershell
python -m src.train
```

The training process performs dataset validation, stratified data splitting, preprocessing, model training, evaluation, cross-validation and artifact comparison.

Generated files:

- models/foodbridge_urgency_retrained.pkl
- results/training_metrics.json

The original model artifact is preserved during retraining.

## 11. Model Prediction

Execute:

```powershell
python -m src.predict
```

### Programmatic Usage

```python
from src.predict import UrgencyPredictor

predictor = UrgencyPredictor()

donation = {
    "food_type": "mixed_meal",
    "food_category": "non_vegetarian",
    "quantity_kg": 18.67,
    "meal_count": 71,
    "food_age_hours": 1.64,
    "storage_condition": "refrigerated",
    "remaining_usable_hours": 10.36,
    "pickup_deadline_hours": 6.86,
    "packaging_type": "sealed",
    "preparation_hour": 19
}

result = predictor.predict(donation)

print(result)
```

### Example Prediction Response

```json
{
    "success": true,
    "model_version": "foodbridge_urgency_v1_scaled",
    "eligibility_status": "ELIGIBLE",
    "eligible": true,
    "urgency_level": "MEDIUM",
    "confidence": 0.973475,
    "probabilities": {
        "HIGH": 0.026425,
        "LOW": 0.0001,
        "MEDIUM": 0.973475
    },
    "delivery_time_available": 3.5,
    "reason": "Urgency prediction completed.",
    "warnings": [],
    "errors": []
}
```

### Batch Prediction

```python
results = predictor.predict_batch([donation, donation])
```

## 12. Input Validation and Eligibility

The validation module checks:

- Required input fields.
- Unexpected input fields.
- Supported categorical values.
- Numerical data types.
- Missing and non-finite values.
- Negative numerical values.
- Positive food quantity and meal count.
- Valid preparation hour.
- Pickup deadline consistency.

The eligibility module provides three statuses:

| Status | Description |
|---|---|
| ELIGIBLE | Preliminary logistical checks passed |
| REVIEW | Manual assessment required |
| REJECTED | Invalid input or reported expiry |

The current MVP uses a minimum remaining usable time of 0.5 hours and a delivery buffer of 0.5 hours. A zero pickup window requires manual assessment.

These thresholds are configurable logistical rules and are not food safety standards.

## 13. Automated Testing

Run all automated tests:

```powershell
python -m pytest -q
```

Run integration smoke tests:

```powershell
python -m tests.smoke_test
```

Generate an XML test report:

```powershell
python -m pytest --junitxml=results/test_report.xml -q
```

### Verified Testing Results

| Test Category | Passed | Failed |
|---|---:|---:|
| Input validation | 43 | 0 |
| Food eligibility | 19 | 0 |
| Model prediction | 26 | 0 |
| Integration smoke tests | 10 | 0 |
| Total | 98 | 0 |

## 14. Model Artifact Integrity

The original model is loaded only after SHA-256 checksum verification.

The prediction module verifies model version, input feature order, target classes and fitted model components.

Only trusted model artifacts should be loaded because Joblib and pickle-based serialization can execute code during deserialization.

## 15. Limitations

- The training dataset is synthetic.
- Real-world model performance has not been established.
- Model probabilities have not been independently calibrated.
- Actual transportation duration and live temperature measurements are not incorporated.
- The model cannot determine whether food is safe for human consumption.
- Human assessment is required for uncertain or time-sensitive donations.

## 16. Future Enhancements

- Real-world donation dataset collection.
- Probability calibration.
- Model monitoring and drift detection.
- Cost-sensitive classification for high-urgency donations.
- NGO demand prediction integration.
- Real-time logistics and travel-time integration.
- Backend API integration.
- Agentic AI-based donation matching and allocation.

## 17. Project Status

The standalone model, training pipeline, prediction pipeline, automated tests and dependency configuration have been implemented and verified in the development environment.

Fresh environment verification remains pending.

This module is intended for academic research and MVP development, not autonomous food safety certification.