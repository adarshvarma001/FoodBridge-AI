
import numpy as np
import pandas as pd

from sklearn.base import BaseEstimator, TransformerMixin


class FoodBridgeFeatureTransformer(
    BaseEstimator,
    TransformerMixin
):

    def __init__(self, feature_set="A"):
        self.feature_set = feature_set

    @staticmethod
    def safe_divide(numerator, denominator):

        numerator = np.asarray(
            numerator, dtype=np.float64
        )

        denominator = np.asarray(
            denominator, dtype=np.float64
        )

        result = np.zeros_like(
            numerator, dtype=np.float64
        )

        np.divide(
            numerator,
            denominator,
            out=result,
            where=denominator != 0
        )

        return result

    def fit(self, X, y=None):

        if self.feature_set not in ["A", "B", "C"]:
            raise ValueError("Invalid feature set.")

        return self

    def transform(self, X):

        result = X.copy()

        if self.feature_set == "A":
            return result

        if self.feature_set not in ["B", "C"]:
            raise ValueError("Invalid feature set.")

        if not result["day_of_week"].isin(range(7)).all():
            raise ValueError("Invalid day_of_week.")

        if not result["month"].isin(range(1, 13)).all():
            raise ValueError("Invalid month.")

        day_angle = (
            2 * np.pi * result["day_of_week"] / 7
        )

        month_angle = (
            2 * np.pi * (result["month"] - 1) / 12
        )

        result["day_of_week_sin"] = np.sin(day_angle)
        result["day_of_week_cos"] = np.cos(day_angle)

        result["month_sin"] = np.sin(month_angle)
        result["month_cos"] = np.cos(month_angle)

        result = result.drop(
            columns=["day_of_week", "month"]
        )

        if self.feature_set == "B":
            return result

        daily = result["previous_day_demand"]
        weekly = result["previous_week_avg_demand"]
        monthly = result["previous_month_avg_demand"]
        capacity = result["daily_capacity_meals"]
        beneficiaries = result["current_beneficiaries"]

        result["short_term_demand_trend"] = (
            daily - weekly
        )

        result["long_term_demand_trend"] = (
            weekly - monthly
        )

        result["daily_weekly_demand_ratio"] = (
            self.safe_divide(daily, weekly)
        )

        result["weekly_monthly_demand_ratio"] = (
            self.safe_divide(weekly, monthly)
        )

        result["beneficiary_capacity_ratio"] = (
            self.safe_divide(beneficiaries, capacity)
        )

        result["historical_capacity_pressure"] = (
            self.safe_divide(weekly, capacity)
        )

        result["historical_meals_per_beneficiary"] = (
            self.safe_divide(monthly, beneficiaries)
        )

        return result


class NativeCategoricalTransformer(
    BaseEstimator,
    TransformerMixin
):

    def __init__(
        self,
        categorical_features,
        mode="lightgbm"
    ):

        self.categorical_features = categorical_features
        self.mode = mode

    def fit(self, X, y=None):

        if self.mode not in ["lightgbm", "catboost"]:
            raise ValueError("Invalid categorical mode.")

        self.categories_ = {
            feature: sorted(
                X[feature].dropna().unique().tolist()
            )
            for feature in self.categorical_features
        }

        return self

    def transform(self, X):

        from sklearn.utils.validation import check_is_fitted

        check_is_fitted(self, "categories_")

        result = X.copy()

        for feature in self.categorical_features:

            if self.mode == "lightgbm":

                result[feature] = pd.Categorical(
                    result[feature],
                    categories=self.categories_[feature],
                    ordered=False
                )

            elif self.mode == "catboost":

                result[feature] = (
                    result[feature]
                    .astype("string")
                    .fillna("__MISSING__")
                    .astype(str)
                )

        return result
