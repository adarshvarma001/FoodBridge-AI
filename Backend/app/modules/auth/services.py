"""Authentication business logic."""

from uuid import UUID

from flask_jwt_extended import (
    create_access_token,
    create_refresh_token,
)
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import (
    ConflictError,
    ForbiddenError,
    UnauthorizedError,
)
from app.extensions import db
from app.models import (
    DonorProfile,
    NGOProfile,
    User,
    UserRole,
    VolunteerProfile,
)
from app.modules.auth.security import (
    hash_password,
    needs_rehash,
    verify_password,
)


def serialize_user(user: User) -> dict:
    """Return public user information."""

    return {
        "id": str(user.id),
        "full_name": user.full_name,
        "email": user.email,
        "phone": user.phone,
        "role": user.role,
        "is_active": user.is_active,
        "created_at": user.created_at.isoformat(),
    }


def register_user(data: dict) -> dict:
    """Create a user and the corresponding role profile."""

    email = data["email"].strip().lower()

    existing_user = db.session.scalar(select(User).where(User.email == email))

    if existing_user is not None:
        raise ConflictError("Email is already registered.")

    user = User(
        full_name=data["full_name"].strip(),
        email=email,
        password_hash=hash_password(data["password"]),
        phone=data.get("phone"),
        role=data["role"],
        is_active=True,
    )

    try:
        db.session.add(user)
        db.session.flush()

        if user.role == UserRole.DONOR.value:
            profile = DonorProfile(
                user_id=user.id,
                donor_type=data["donor_type"].strip(),
                organization_name=data.get("organization_name"),
                is_verified=False,
            )

        elif user.role == UserRole.NGO.value:
            profile = NGOProfile(
                user_id=user.id,
                organization_name=data["organization_name"].strip(),
                registration_number=data.get("registration_number"),
                ngo_type=data["ngo_type"].strip(),
                beneficiary_group=data["beneficiary_group"].strip(),
                daily_capacity_meals=data["daily_capacity_meals"],
                current_beneficiaries=data["current_beneficiaries"],
                accepted_food_categories=data.get("accepted_food_categories", []),
                is_verified=False,
                is_active=True,
            )

        elif user.role == UserRole.VOLUNTEER.value:
            profile = VolunteerProfile(
                user_id=user.id,
                vehicle_type=data.get("vehicle_type"),
                vehicle_capacity_kg=data.get("vehicle_capacity_kg", 0),
                is_available=False,
                is_verified=False,
            )

        else:
            raise ValueError("Unsupported registration role.")

        db.session.add(profile)
        db.session.commit()

        return serialize_user(user)

    except IntegrityError as exc:
        db.session.rollback()

        raise ConflictError("Email or registration number already exists.") from exc

    except Exception:
        db.session.rollback()
        raise


def login_user(data: dict) -> dict:
    """Authenticate a user and generate JWT tokens."""

    email = data["email"].strip().lower()
    password = data["password"]

    user = db.session.scalar(select(User).where(User.email == email))

    if user is None:
        raise UnauthorizedError("Invalid email or password.")

    if not verify_password(
        password,
        user.password_hash,
    ):
        raise UnauthorizedError("Invalid email or password.")

    if not user.is_active:
        raise ForbiddenError("Your account is inactive.")

    if needs_rehash(user.password_hash):
        try:
            user.password_hash = hash_password(password)
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise

    access_token = create_access_token(
        identity=str(user.id),
        additional_claims={
            "role": user.role,
        },
    )

    refresh_token = create_refresh_token(
        identity=str(user.id),
    )

    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "Bearer",
        "user": serialize_user(user),
    }


def get_authenticated_user(identity: str) -> User:
    """Retrieve an active user from a JWT identity."""

    try:
        user_id = UUID(identity)
    except (ValueError, TypeError, AttributeError) as exc:
        raise UnauthorizedError("Invalid user identity.") from exc

    user = db.session.get(User, user_id)

    if user is None:
        raise UnauthorizedError("User account no longer exists.")

    if not user.is_active:
        raise ForbiddenError("Your account is inactive.")

    return user


def refresh_access_token(identity: str) -> dict:
    """Generate a new access token for an active user."""

    user = get_authenticated_user(identity)

    access_token = create_access_token(
        identity=str(user.id),
        additional_claims={
            "role": user.role,
        },
    )

    return {
        "access_token": access_token,
        "token_type": "Bearer",
    }


def get_current_user(identity: str) -> dict:
    """Return the authenticated user's information."""

    user = get_authenticated_user(identity)

    return serialize_user(user)
