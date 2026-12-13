"""Validation schemas for user account management."""

from marshmallow import (
    Schema,
    ValidationError,
    fields,
    validate,
    validates_schema,
)


class UpdateUserSchema(Schema):
    """Validate personal information updates."""

    full_name = fields.String(
        validate=validate.Length(min=2, max=150),
    )

    phone = fields.String(
        allow_none=True,
        validate=validate.Length(max=20),
    )

    @validates_schema
    def validate_update(self, data, **kwargs):
        if not data:
            raise ValidationError("At least one field must be provided.")

        if "full_name" in data:
            data["full_name"] = data["full_name"].strip()

            if len(data["full_name"]) < 2:
                raise ValidationError(
                    "Full name must contain at least 2 characters.",
                    field_name="full_name",
                )

        if "phone" in data and data["phone"] is not None:
            data["phone"] = data["phone"].strip() or None


class ChangePasswordSchema(Schema):
    """Validate password change requests."""

    current_password = fields.String(
        required=True,
        load_only=True,
        validate=validate.Length(min=1, max=128),
    )

    new_password = fields.String(
        required=True,
        load_only=True,
        validate=validate.Length(min=8, max=128),
    )

    confirm_password = fields.String(
        required=True,
        load_only=True,
        validate=validate.Length(min=8, max=128),
    )

    @validates_schema
    def validate_passwords(self, data, **kwargs):
        if data["new_password"] != data["confirm_password"]:
            raise ValidationError(
                "New passwords do not match.",
                field_name="confirm_password",
            )

        if data["current_password"] == data["new_password"]:
            raise ValidationError(
                "New password must differ from the current password.",
                field_name="new_password",
            )
