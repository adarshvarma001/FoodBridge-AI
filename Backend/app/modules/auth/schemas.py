"""Authentication request validation schemas."""

from marshmallow import (
    Schema,
    ValidationError,
    fields,
    validate,
    validates_schema,
)


class RegisterSchema(Schema):
    """Validate public user registration requests."""

    full_name = fields.String(
        required=True,
        validate=validate.Length(min=2, max=150),
    )

    email = fields.Email(
        required=True,
        validate=validate.Length(max=255),
    )

    password = fields.String(
        required=True,
        load_only=True,
        validate=validate.Length(min=8, max=128),
    )

    phone = fields.String(
        load_default=None,
        allow_none=True,
        validate=validate.Length(max=20),
    )

    role = fields.String(
        required=True,
        validate=validate.OneOf(["DONOR", "NGO", "VOLUNTEER"]),
    )

    donor_type = fields.String(
        validate=validate.Length(min=1, max=30),
    )

    organization_name = fields.String(
        validate=validate.Length(min=2, max=150),
    )

    registration_number = fields.String(
        allow_none=True,
        validate=validate.Length(max=100),
    )

    ngo_type = fields.String(
        validate=validate.Length(min=1, max=50),
    )

    beneficiary_group = fields.String(
        validate=validate.Length(min=1, max=50),
    )

    daily_capacity_meals = fields.Integer(
        strict=True,
        validate=validate.Range(min=0, max=2147483647),
    )

    current_beneficiaries = fields.Integer(
        strict=True,
        validate=validate.Range(min=0, max=2147483647),
    )

    accepted_food_categories = fields.List(
        fields.String(
            validate=validate.OneOf(
                [
                    "bakery",
                    "fruit",
                    "non_vegetarian",
                    "packaged",
                    "vegan",
                    "vegetarian",
                ]
            )
        )
    )

    vehicle_type = fields.String(
        allow_none=True,
        validate=validate.Length(max=30),
    )

    vehicle_capacity_kg = fields.Float(
        validate=validate.Range(min=0, max=99999999.99),
    )

    @validates_schema
    def validate_role_fields(self, data, **kwargs):
        """Validate fields based on the selected role."""

        role = data["role"]

        common_fields = {
            "full_name",
            "email",
            "password",
            "phone",
            "role",
        }

        role_fields = {
            "DONOR": {
                "donor_type",
                "organization_name",
            },
            "NGO": {
                "organization_name",
                "registration_number",
                "ngo_type",
                "beneficiary_group",
                "daily_capacity_meals",
                "current_beneficiaries",
                "accepted_food_categories",
            },
            "VOLUNTEER": {
                "vehicle_type",
                "vehicle_capacity_kg",
            },
        }

        required_fields = {
            "DONOR": ["donor_type"],
            "NGO": [
                "organization_name",
                "ngo_type",
                "beneficiary_group",
                "daily_capacity_meals",
                "current_beneficiaries",
            ],
            "VOLUNTEER": [],
        }

        errors = {}

        for field in required_fields[role]:
            if field not in data:
                errors[field] = ["This field is required."]

        allowed_fields = common_fields | role_fields[role]

        for field in data:
            if field not in allowed_fields:
                errors[field] = [f"This field is not allowed for {role}."]

        for field in (
            "full_name",
            "donor_type",
            "organization_name",
            "ngo_type",
            "beneficiary_group",
        ):
            if field in data and not data[field].strip():
                errors[field] = ["This field cannot be blank."]

        if errors:
            raise ValidationError(errors)


class LoginSchema(Schema):
    """Validate user login requests."""

    email = fields.Email(
        required=True,
        validate=validate.Length(max=255),
    )

    password = fields.String(
        required=True,
        load_only=True,
        validate=validate.Length(min=1, max=128),
    )
