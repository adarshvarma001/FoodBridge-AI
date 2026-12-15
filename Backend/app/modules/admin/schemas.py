"""Validation schemas for administrator operations."""

from datetime import date, timedelta

from marshmallow import Schema, ValidationError, fields, validate, validates_schema

from app.models import DonationStatus, UserRole
from app.modules.admin.monitoring import EXCEPTION_TYPES
from app.modules.predictions.demand_history import get_local_date


class StrictBoolean(fields.Boolean):
    """Accept only actual JSON boolean values."""

    def _deserialize(self, value, attr, data, **kwargs):

        if not isinstance(value, bool):
            raise ValidationError("Value must be true or false.")

        return value


class VerifyProfileSchema(Schema):
    """Validate administrator verification requests."""

    is_verified = StrictBoolean(required=True)


class AccountStatusSchema(Schema):
    is_active = StrictBoolean(required=True)


class PageSchema(Schema):
    page = fields.Integer(load_default=1, validate=validate.Range(min=1, max=100000))
    per_page = fields.Integer(load_default=20, validate=validate.Range(min=1, max=100))


class UserQuerySchema(PageSchema):
    search = fields.String(validate=validate.Length(min=1, max=100))
    role = fields.String(validate=validate.OneOf([role.value for role in UserRole]))
    is_active = fields.Boolean()


class DonationQuerySchema(PageSchema):
    donor_id = fields.UUID()
    status = fields.String(
        validate=validate.OneOf([status.value for status in DonationStatus])
    )


class ProfileQuerySchema(PageSchema):
    is_verified = fields.Boolean()
    is_active = fields.Boolean()


class VolunteerQuerySchema(ProfileQuerySchema):
    is_available = fields.Boolean()


class ExceptionQuerySchema(PageSchema):
    category = fields.String(validate=validate.OneOf(EXCEPTION_TYPES))


class ReportDateSchema(Schema):
    start_date = fields.Date()
    end_date = fields.Date()

    @validates_schema
    def validate_range(self, data, **kwargs):
        end = data.get("end_date", get_local_date())
        if end == date.max or end < date.min + timedelta(days=30):
            raise ValidationError("Date range is outside the supported calendar.")
        start = data.get("start_date", end - timedelta(days=29))
        if start > end or (end - start).days >= 366 or start <= date.min:
            raise ValidationError("Select an inclusive date range of 1 to 366 days.")
        data.update(start_date=start, end_date=end)
