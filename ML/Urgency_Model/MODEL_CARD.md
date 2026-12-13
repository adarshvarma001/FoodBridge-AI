# Model Card — FoodBridge AI Donation Urgency Prediction

## 1. Model Details

| Attribute | Description |
|---|---|
| Model name | FoodBridge AI Donation Urgency Prediction |
| Model version | foodbridge_urgency_v1_scaled |
| Model type | Supervised multiclass classification |
| Algorithm | Logistic Regression |
| Framework | Scikit-learn 1.6.1 |
| Serialization | Joblib |
| Input features | 10 |
| Output classes | HIGH, MEDIUM, LOW |
| Development status | Academic MVP |
| Project | FoodBridge AI |

## 2. Model Description

The Donation Urgency Prediction Model estimates the redistribution priority of surplus food donations using food characteristics, reported usable time, storage conditions and pickup deadlines.

The model provides urgency classifications and associated class probabilities to support donation prioritization within FoodBridge AI.

## 3. Intended Use

### Primary Intended Uses

- Surplus food donation prioritization.
- Time-sensitive redistribution planning.
- Decision support for NGOs and volunteers.
- Input to intelligent food allocation systems.
- Academic research and prototype development.

### Intended Users

- Food donors.
- Non-governmental organizations.
- Volunteer coordinators.
- Food redistribution administrators.
- Backend services and AI agents.

### Out-of-Scope Uses

The model must not be used for:

- Food safety certification.
- Determining microbiological contamination.
- Replacing food safety inspections.
- Guaranteeing that food is safe for consumption.
- Fully autonomous distribution without appropriate human oversight.

## 4. Training Data

The model was trained using a synthetic dataset containing 10,000 food donation records.

The dataset includes categorical and numerical attributes representing food donation characteristics and logistical constraints.

| Attribute | Value |
|---|---:|
| Total records | 10,000 |
| Training records | 8,000 |
| Test records | 2,000 |
| Input features | 10 |
| Target classes | 3 |

### Target Distribution

| Class | Test Records |
|---|---:|
| HIGH | 506 |
| LOW | 403 |
| MEDIUM | 1,091 |
| Total | 2,000 |

The urgency labels were generated using synthetic urgency rules. Consequently, evaluation results primarily measure the model's ability to learn these simulated relationships.

The urgency score used during dataset generation is excluded from the model's input features.

## 5. Model Inputs

| Feature | Description |
|---|---|
| food_type | Type of donated food |
| food_category | Food classification |
| quantity_kg | Quantity in kilograms |
| meal_count | Estimated number of meals |
| food_age_hours | Time since preparation or relevant food age |
| storage_condition | Reported storage environment |
| remaining_usable_hours | Reported remaining usable time |
| pickup_deadline_hours | Time available before pickup deadline |
| packaging_type | Packaging condition |
| preparation_hour | Hour of preparation, from 0 to 23 |

### Supported Categorical Values

**Food type**

- bread_bakery
- cooked_meal
- dairy_based
- fruits
- mixed_meal
- packaged_food
- rice_based
- vegetables

**Food category**

- bakery
- fruit
- non_vegetarian
- packaged
- vegan
- vegetarian

**Storage condition**

- ambient
- frozen
- insulated
- refrigerated

**Packaging type**

- covered_container
- open_container
- sealed
- vacuum_packed

## 6. Model Architecture

The model consists of a Scikit-learn preprocessing and classification pipeline.

- Categorical preprocessing: OneHotEncoder.
- Numerical preprocessing: StandardScaler.
- Feature transformation: ColumnTransformer.
- Classification: Logistic Regression.
- Target encoding: LabelEncoder.

### Hyperparameters

| Parameter | Value |
|---|---|
| solver | lbfgs |
| max_iter | 3000 |
| C | 1.0 |
| random_state | 42 |
| Observed training iterations | 77 |

## 7. Evaluation Methodology

The dataset was divided into training and testing subsets using an 80:20 stratified split.

Stratified five-fold cross-validation was performed on the training subset.

The held-out test subset was used for final performance evaluation.

### Evaluation Metrics

| Metric | Test Result |
|---|---:|
| Accuracy | 90.90% |
| Weighted precision | 91.06% |
| Weighted recall | 90.90% |
| Weighted F1-score | 90.94% |
| Macro F1-score | 90.84% |

### Cross-Validation Results

| Metric | Mean | Standard Deviation |
|---|---:|---:|
| Accuracy | 89.92% | 0.65 pp |
| Weighted precision | 89.98% | 0.63 pp |
| Weighted recall | 89.92% | 0.65 pp |
| Weighted F1-score | 89.94% | 0.64 pp |
| Macro F1-score | 89.83% | 0.68 pp |

## 8. Class-Level Performance

| Class | Precision | Recall | F1-score |
|---|---:|---:|---:|
| HIGH | 84.87% | 90.91% | 87.79% |
| LOW | 95.09% | 91.32% | 93.17% |
| MEDIUM | 92.44% | 90.74% | 91.58% |

Class-level metrics are calculated from the final confusion matrix.

## 9. Error Analysis

| Misclassification | Count |
|---|---:|
| MEDIUM predicted as HIGH | 82 |
| HIGH predicted as MEDIUM | 46 |
| LOW predicted as MEDIUM | 35 |
| MEDIUM predicted as LOW | 19 |
| HIGH predicted as LOW | 0 |
| LOW predicted as HIGH | 0 |
| Total misclassifications | 182 |

Although no HIGH-to-LOW misclassifications were observed in the synthetic test set, 46 HIGH-urgency records were classified as MEDIUM.

Underestimating urgency could delay redistribution. This remains an important risk for future model improvement.

## 10. Model Reproducibility

The original model was independently retrained using the standalone training script.

| Verification | Result |
|---|---|
| Original model accuracy | 90.90% |
| Retrained model accuracy | 90.90% |
| Prediction agreement | 100% |
| Probability consistency | Passed |
| Original artifact checksum | Passed |

The original artifact remains the canonical inference model.

Fresh environment reproducibility has not yet been independently verified.

## 11. Artifact Information

**Original artifact**

`models/foodbridge_urgency_model.pkl`

**SHA-256**

`e21eb1b4e16dae10232e7059761e4406c8e3757d925571394ceb93184511e3d3`

**Artifact components**

- Fitted preprocessing and classification pipeline.
- Fitted target label encoder.
- Ordered input feature list.
- Model version.

## 12. Operational Safeguards

The inference module implements:

- Input schema validation.
- Categorical value validation.
- Numerical range validation.
- Non-finite value rejection.
- Reported expiry rejection.
- Pickup deadline consistency checks.
- Minimum delivery buffer checks.
- Zero pickup window manual review.
- Model artifact integrity verification.
- Structured prediction responses.

Only donations passing preliminary eligibility checks are automatically classified.

## 13. Testing and Verification

| Test Category | Tests Passed |
|---|---:|
| Input validation | 43 |
| Eligibility assessment | 19 |
| Model prediction | 26 |
| Integration smoke testing | 10 |
| Total | 98 |

All executed tests passed in the development environment.

The test pass rate represents the tested software behavior and does not establish complete source-code coverage or real-world predictive accuracy.

## 14. Ethical and Responsible AI Considerations

FoodBridge AI operates within a humanitarian food redistribution context. Incorrect predictions may affect donation allocation, redistribution timing and beneficiary access.

The system should support rather than replace human decision-making.

Model outputs must not be interpreted as food safety guarantees. Human review, appropriate storage practices, applicable food safety requirements and verified transportation conditions remain necessary.

## 15. Known Limitations

- Synthetic training data may not represent actual donation patterns.
- Performance across geographical regions has not been evaluated.
- Actual food temperature is not measured.
- Donor-reported information may be inaccurate.
- Transportation duration is not directly incorporated.
- Class probabilities are not independently calibrated.
- Extremely unusual input combinations may be outside the training distribution.
- Real-world subgroup performance and fairness have not been established.

## 16. Recommended Future Improvements

- Collect verified real-world donation records.
- Evaluate performance using independent external datasets.
- Improve HIGH-class recall.
- Introduce cost-sensitive classification.
- Calibrate prediction probabilities.
- Detect out-of-distribution inputs.
- Integrate actual pickup and transportation estimates.
- Monitor model drift and operational performance.
- Establish human feedback and review mechanisms.

## 17. Deployment Status

The model is a tested academic MVP suitable for controlled software integration and further evaluation.

It is not certified for autonomous food safety or humanitarian logistics decision-making.