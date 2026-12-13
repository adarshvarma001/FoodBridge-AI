# FoodBridge AI - NGO Demand Dataset Card

## Dataset Overview

- Dataset type: Synthetic
- Model version: foodbridge_ngo_demand_v1
- Problem type: Regression
- Forecast horizon: One day ahead
- Historical records: 328,800
- Model-ready records: 319,800
- NGOs: 300
- Cities: 20
- Model features: 12
- Target: `expected_meal_demand`

## Intended Use

Forecast gross daily meal demand for individual NGOs.
The predictions support downstream food redistribution
and allocation decisions.

## Chronological Data Splits

| Split | Start date | End date | Records |
|---|---|---|---:|
| train | 2023-01-31 | 2024-12-31 | 210,300 |
| validation | 2025-01-01 | 2025-06-30 | 54,300 |
| test | 2025-07-01 | 2025-12-31 | 55,200 |

## Feature Definitions

| Feature | Role |
|---|---|
| `ngo_id` | IDENTIFIER |
| `date` | TEMPORAL_IDENTIFIER |
| `city` | MODEL_FEATURE |
| `ngo_type` | MODEL_FEATURE |
| `beneficiary_group` | MODEL_FEATURE |
| `daily_capacity_meals` | MODEL_FEATURE |
| `current_beneficiaries` | MODEL_FEATURE |
| `previous_day_demand` | MODEL_FEATURE |
| `previous_week_avg_demand` | MODEL_FEATURE |
| `previous_month_avg_demand` | MODEL_FEATURE |
| `available_food_stock` | ALLOCATION_FEATURE |
| `days_since_last_donation` | OPERATIONAL_FEATURE |
| `day_of_week` | MODEL_FEATURE |
| `month` | MODEL_FEATURE |
| `is_weekend` | MODEL_FEATURE |
| `is_holiday` | MODEL_FEATURE |
| `expected_meal_demand` | TARGET |

## Forecast Protocol

Rolling one-day-ahead forecasting.

Historical demand must be observed before the forecast.
Planned beneficiary counts must be available at the cutoff.

## Baseline Benchmark

| Metric | Value |
|---|---:|
| Best baseline | Previous Week Average |
| MAE | 48.387807 |
| RMSE | 71.695398 |
| R2 | 0.967962 |
| WAPE | 6.593247% |
| Bias | -0.221801 |
| Experimental target MAE | 41.129636 |

## Validation Status

- Overall status: READY_FOR_ML_DEVELOPMENT
- Readiness checks: 43
- Passed: 43
- Failed: 0
- Test metrics calculated: False
- ML model trained: False

## Known Limitations

- All NGO and demand records are synthetic.
- Planned or estimated beneficiary count available before the forecast cutoff.
- Historical demand must be available before each forecast.
- High month drift reflects different calendar coverage.
- The model is not yet validated on real-world NGO data.
- Inventory values represent simulated opening-day stock snapshots.
- Demand forecasting and food allocation must remain separate.

## Production Readiness

This dataset is intended for academic MVP development.
Real-world validation is required before operational use.
