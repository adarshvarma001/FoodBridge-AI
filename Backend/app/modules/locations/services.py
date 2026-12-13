"""Business logic for location management."""

from geoalchemy2.elements import WKTElement
from geoalchemy2.shape import to_shape
from sqlalchemy import select

from app.core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
)
from app.extensions import db
from app.models import (
    Address,
    City,
    DonorProfile,
    NGOProfile,
    User,
    UserRole,
)


def create_point(latitude: float, longitude: float):
    """Create a PostGIS geographical point."""

    return WKTElement(
        f"POINT({longitude} {latitude})",
        srid=4326,
    )


def serialize_city(city: City) -> dict:
    """Serialize city information."""

    location = to_shape(city.location) if city.location is not None else None

    return {
        "id": str(city.id),
        "name": city.name,
        "state": city.state,
        "country": city.country,
        "latitude": location.y if location is not None else None,
        "longitude": location.x if location is not None else None,
    }


def serialize_address(address: Address) -> dict:
    """Serialize address information."""

    location = to_shape(address.location)

    city = db.session.get(City, address.city_id)

    return {
        "id": str(address.id),
        "city_id": str(address.city_id),
        "city": serialize_city(city) if city else None,
        "address_line": address.address_line,
        "postal_code": address.postal_code,
        "latitude": location.y,
        "longitude": location.x,
    }


def list_cities() -> list:
    """Retrieve supported cities."""

    cities = db.session.scalars(
        select(City).order_by(
            City.state,
            City.name,
        )
    ).all()

    return [serialize_city(city) for city in cities]


def get_city(city_id) -> City:
    """Retrieve a city or raise an error."""

    city = db.session.get(City, city_id)

    if city is None:
        raise NotFoundError("City not found.")

    return city


def get_address_profile(user: User):
    """Retrieve the user's donor or NGO profile."""

    if user.role == UserRole.DONOR.value:
        model = DonorProfile

    elif user.role == UserRole.NGO.value:
        model = NGOProfile

    else:
        raise ForbiddenError("This role cannot manage a physical address.")

    profile = db.session.scalar(select(model).where(model.user_id == user.id))

    if profile is None:
        raise NotFoundError("User profile not found.")

    return profile


def create_address(user: User, data: dict) -> dict:
    """Create and link an address to the user's profile."""

    profile = get_address_profile(user)

    if profile.address_id is not None:
        raise ConflictError("An address already exists. Use the update endpoint.")

    city = get_city(data["city_id"])

    address = Address(
        city_id=city.id,
        address_line=data["address_line"],
        postal_code=data.get("postal_code"),
        location=create_point(
            data["latitude"],
            data["longitude"],
        ),
    )

    try:
        db.session.add(address)
        db.session.flush()

        profile.address_id = address.id
        profile.is_verified = False

        db.session.commit()

    except Exception:
        db.session.rollback()
        raise

    return serialize_address(address)


def get_my_address(user: User) -> dict:
    """Retrieve the authenticated user's linked address."""

    profile = get_address_profile(user)

    if profile.address_id is None:
        raise NotFoundError("No address has been configured.")

    address = db.session.get(Address, profile.address_id)

    if address is None:
        raise NotFoundError("Address not found.")

    return serialize_address(address)


def update_address(user: User, data: dict) -> dict:
    """Update the user's linked address."""

    profile = get_address_profile(user)

    if profile.address_id is None:
        raise NotFoundError("No address has been configured.")

    address = db.session.get(Address, profile.address_id)

    if address is None:
        raise NotFoundError("Address not found.")

    city_id = data.get("city_id", address.city_id)

    get_city(city_id)

    # Create a replacement address instead of modifying
    # an address that could be referenced elsewhere.

    location = to_shape(address.location)

    replacement = Address(
        city_id=city_id,
        address_line=data.get(
            "address_line",
            address.address_line,
        ),
        postal_code=data.get(
            "postal_code",
            address.postal_code,
        ),
        location=create_point(
            data.get("latitude", location.y),
            data.get("longitude", location.x),
        ),
    )

    try:
        db.session.add(replacement)
        db.session.flush()

        profile.address_id = replacement.id
        profile.is_verified = False

        db.session.commit()

    except Exception:
        db.session.rollback()
        raise

    return serialize_address(replacement)
