"""Authentication API routes."""

from flask import Blueprint, g, request
from flask_jwt_extended import (
    get_jwt_identity,
    jwt_required,
)

from app.core.responses import success_response
from app.extensions import limiter
from app.modules.auth.decorators import authenticated_required
from app.modules.auth.schemas import (
    LoginSchema,
    RegisterSchema,
)
from app.modules.auth.services import (
    login_user,
    refresh_access_token,
    register_user,
    serialize_user,
)

auth_bp = Blueprint("auth", __name__)

register_schema = RegisterSchema()
login_schema = LoginSchema()


@auth_bp.post("/register")
@limiter.limit("5 per minute")
def register():
    """Register a new donor, NGO or volunteer."""

    payload = request.get_json()
    data = register_schema.load(payload)

    user = register_user(data)

    return success_response(
        message="User registered successfully.",
        data=user,
        status_code=201,
    )


@auth_bp.post("/login")
@limiter.limit("10 per minute")
def login():
    """Authenticate a registered user."""

    payload = request.get_json()
    data = login_schema.load(payload)

    result = login_user(data)

    return success_response(
        message="Login successful.",
        data=result,
        status_code=200,
    )


@auth_bp.post("/refresh")
@limiter.limit("20 per minute")
@jwt_required(refresh=True)
def refresh():
    """Generate a new access token."""

    identity = get_jwt_identity()

    result = refresh_access_token(identity)

    return success_response(
        message="Access token refreshed successfully.",
        data=result,
        status_code=200,
    )


@auth_bp.get("/me")
@authenticated_required
def me():
    """Retrieve the authenticated user."""

    user = serialize_user(g.current_user)

    return success_response(
        message="User retrieved successfully.",
        data=user,
        status_code=200,
    )
