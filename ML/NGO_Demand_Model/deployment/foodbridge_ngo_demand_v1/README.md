# FoodBridge AI - NGO Demand Prediction Model

## Overview

A LightGBM-based regression model for forecasting
next-day gross meal demand at individual NGOs.

## Model configuration

- Algorithm: LightGBM
- Configuration: lightgbm_config_02
- Feature set: A
- Input features: 12
- Forecast horizon: 1 day

## Final evaluation

- Training records: 264600
- Independent test records: 55200
- Test MAE: 42.651797
- Test RMSE: 63.767093
- Test R2: 0.975455
- Test WAPE: 5.684332%
- Historical baseline improvement: 14.159153%

## Installation

Use a compatible Python environment and install:

    python -m pip install -r requirements.txt

## Automated testing

    python -m unittest discover -s tests -v

## Prediction example

    import json
    from src.predict import NGODemandPredictor

    predictor = NGODemandPredictor()

    with open("tests/sample_inputs.json") as file:
        records = json.load(file)

    result = predictor.predict(records[0])

    print(result)

## Prediction with allocation

    result = predictor.predict_with_allocation(
        records[0],
        available_food_stock=100
    )

## Limitations

This model was developed using synthetic NGO demand data.
It is intended for academic MVP use.

Real-world validation is required before operational use.

The prediction engine requires historical demand
observations available before the forecast cutoff.

The allocation calculation assumes that capacity
represents total daily meal-handling capacity.

The model does not assess food safety, food quality,
dietary compatibility or delivery feasibility.

Do not load untrusted joblib artifacts.
