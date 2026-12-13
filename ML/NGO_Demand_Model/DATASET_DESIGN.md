# FoodBridge AI — NGO Demand Dataset Design

## 1. Objective

Develop a synthetic historical dataset for training a supervised regression model capable of predicting the next day's meal demand for individual NGOs.

## 2. Dataset Scope

- Historical period: January 1, 2023 to December 31, 2025
- Cities: 20
- NGOs: 300
- Generated records: 328,800
- Historical warm-up: 30 days per NGO
- Model-ready records: 319,800
- Target: expected_meal_demand
- Forecast horizon: One calendar day
- Dataset type: Synthetic

## 3. Data Sources

- Existing synthetic city master
- Existing synthetic NGO master
- Newly generated regional holiday calendar
- Synthetic historical demand generator

The NGO proximity dataset is retained separately for matching and logistics.

## 4. Demand Generation

Synthetic demand will incorporate beneficiary population, NGO characteristics, seasonal patterns, weekly patterns, holidays, annual growth, unexpected events, historical persistence and random fluctuations.

Demand is not artificially restricted to NGO handling capacity.

## 5. Feature Engineering

Historical features will be generated exclusively from preceding demand observations using shifted one-day, seven-day and thirty-day windows.

Calendar features will be derived from the forecast date and a consistent regional holiday calendar.

Dynamic input features must be available before the forecast cutoff.

## 6. Dataset Splitting

- Training: January 31, 2023 to December 31, 2024
- Validation: January 1, 2025 to June 30, 2025
- Testing: July 1, 2025 to December 31, 2025

Random splitting will not be used for final model evaluation.

## 7. Evaluation Metrics

- Mean Absolute Error
- Root Mean Squared Error
- R-squared
- Weighted Absolute Percentage Error
- Mean Forecast Bias

Models will be compared against historical forecasting baselines.

## 8. Data Quality Requirements

- Zero missing required values
- Zero duplicate primary keys
- Valid foreign key relationships
- Continuous daily historical records
- Consistent regional holiday indicators
- Correct historical rolling features
- Nonnegative demand
- No future information in model inputs

## 9. Limitations

The dataset is synthetic and does not represent verified operational NGO records. Simulation parameters are configurable assumptions. Performance on synthetic data does not establish real-world forecasting accuracy.

Original datasets will remain unchanged.