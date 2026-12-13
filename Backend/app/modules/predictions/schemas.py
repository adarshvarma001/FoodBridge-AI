"""Request schemas for ML prediction APIs."""

from marshmallow import (
    Schema,
    ValidationError,
    fields,
    validate,
    validates_schema,
)

MAX_INTEGER = 2_147_483_647


class StrictBoolean(fields.Boolean):
    """Accept only actual JSON boolean values."""

    def _deserialize(self, value, attr, data, **kwargs):
        if type(value) is not bool:
            raise ValidationError("Must be a boolean.")

        return value


class StrictInteger(fields.Integer):
    """Accept only actual JSON integer values."""

    def _deserialize(self, value, attr, data, **kwargs):
        if type(value) is not int:
            raise ValidationError("Must be an integer.")

        return super()._deserialize(
            value,
            attr,
            data,
            **kwargs,
        )


class PredictionHistoryQuerySchema(Schema):
    """Validate prediction history pagination."""

    page = fields.Integer(
        load_default=1,
        validate=validate.Range(
            min=1,
            max=1000000,
        ),
    )

    per_page = fields.Integer(
        load_default=20,
        validate=validate.Range(
            min=1,
            max=100,
        ),
    )


class NGOAccessQuerySchema(Schema):
    """Validate optional NGO access identifier."""

    ngo_id = fields.UUID()


class CreateDailyDemandSchema(Schema):
    """Validate daily historical demand creation."""

    demand_date = fields.Date(required=True)

    actual_meal_demand = StrictInteger(
        required=True,
        validate=validate.Range(
            min=0,
            max=MAX_INTEGER,
        ),
    )

    planned_beneficiaries = StrictInteger(
        required=True,
        validate=validate.Range(
            min=0,
            max=MAX_INTEGER,
        ),
    )

    daily_capacity_meals = StrictInteger(
        required=True,
        validate=validate.Range(
            min=0,
            max=MAX_INTEGER,
        ),
    )

    is_holiday = StrictBoolean(required=True)


class UpdateDailyDemandSchema(Schema):
    """Validate historical demand corrections."""

    actual_meal_demand = StrictInteger(
        validate=validate.Range(
            min=0,
            max=MAX_INTEGER,
        ),
    )

    planned_beneficiaries = StrictInteger(
        validate=validate.Range(
            min=0,
            max=MAX_INTEGER,
        ),
    )

    daily_capacity_meals = StrictInteger(
        validate=validate.Range(
            min=0,
            max=MAX_INTEGER,
        ),
    )

    is_holiday = StrictBoolean()

    @validates_schema
    def validate_update(self, data, **kwargs):
        if not data:
            raise ValidationError("At least one update field is required.")


class DailyDemandQuerySchema(
    NGOAccessQuerySchema,
    PredictionHistoryQuerySchema,
):
    """Validate daily demand history filters."""

    start_date = fields.Date()

    end_date = fields.Date()

    per_page = fields.Integer(
        load_default=30,
        validate=validate.Range(
            min=1,
            max=100,
        ),
    )

    @validates_schema
    def validate_date_range(self, data, **kwargs):
        start_date = data.get("start_date")
        end_date = data.get("end_date")

        if start_date is not None and end_date is not None and start_date > end_date:
            raise ValidationError("start_date cannot be after end_date.")


class DemandForecastQuerySchema(NGOAccessQuerySchema):
    """Validate forecast date and NGO identifier."""

    forecast_date = fields.Date()


class DemandPredictionHistoryQuerySchema(
    NGOAccessQuerySchema,
    PredictionHistoryQuerySchema,
):
    """Validate demand prediction history filters."""

    forecast_date = fields.Date()


class GenerateDemandPredictionSchema(Schema):
    """Validate automatic demand prediction requests."""

    forecast_date = fields.Date()

    is_holiday = StrictBoolean(required=True)
