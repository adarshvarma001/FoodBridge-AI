# Model Card - FoodBridge AI NGO Demand Model

## Model

LightGBM regression with native categorical preprocessing.

## Intended use

Rolling one-day-ahead NGO gross meal demand forecasting.

## Training and evaluation

Training records: 264600
Independent test records: 55200
Synthetic NGOs: 300
Cities: 20

## Independent test performance

MAE: 42.651797
RMSE: 63.767093
R2: 0.975455
WAPE: 5.684332%
Baseline improvement: 14.159153%

## Known limitations

- Synthetic data only.
- Real-world performance is unverified.
- The experimental 15% improvement target was not achieved.
- Severe underprediction rate: 4.746377%.
- Maximum absolute error: 669.052712 meals.
- 125 NGOs exhibited negative prediction bias.
- Unseen categorical values are rejected.
- Predictions are point estimates, not uncertainty intervals.
- Allocation calculations are advisory.
- No automated humanitarian safety decisions are supported.

## Deployment status

Academic MVP: evaluation passed.
Production readiness: false.
Local environment verification: pending.
