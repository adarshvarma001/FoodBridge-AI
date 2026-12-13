"""Role-based access control for FoodBridge AI."""

from functools import wraps

from flask import g
from flask_jwt_extended import (
    get_jwt_identity,
    verify_jwt_in_request,
)

from app.core.exceptions import ForbiddenError
from app.models import UserRole
from app.modules.auth.services import get_authenticated_user


def roles_required(*roles: UserRole):
    """Restrict an endpoint to the specified user roles."""

    allowed_roles = {role.value for role in roles}

    if not allowed_roles:
        raise ValueError("At least one role is required.")

    def decorator(func):

        @wraps(func)
        def wrapper(*args, **kwargs):

            verify_jwt_in_request()

            identity = get_jwt_identity()

            user = get_authenticated_user(identity)

            if user.role not in allowed_roles:
                raise ForbiddenError(
                    "You do not have permission to access this resource."
                )

            g.current_user = user

            return func(*args, **kwargs)

        return wrapper

    return decorator


def authenticated_required(func):
    """Allow any authenticated and active user."""

    @wraps(func)
    def wrapper(*args, **kwargs):

        verify_jwt_in_request()

        identity = get_jwt_identity()

        g.current_user = get_authenticated_user(identity)

        return func(*args, **kwargs)

    return wrapper
