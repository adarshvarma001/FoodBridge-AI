"""Geospatial utilities for FoodBridge AI allocation."""

from math import isfinite
from uuid import UUID

from geoalchemy2 import Geography, Geometry
from sqlalchemy import cast, func, select

from app.core.exceptions import (
    ConflictError,
    NotFoundError,
    ValidationError,
)
from app.extensions import db
from app.models import (
    Address,
    City,
    Donation,
    NGOProfile,
    User,
    UserRole,
)

METRES_PER_KILOMETRE = 1000.0
MAX_DISTANCE_KM = 20100.0
GEOGRAPHIC_SRID = 4326
DEFAULT_SEARCH_RADIUS_KM = 10.0
MAX_SEARCH_RADIUS_KM = 100.0
DEFAULT_CANDIDATE_LIMIT = 20
MAX_CANDIDATE_LIMIT = 100


def validate_coordinates(
    latitude: float,
    longitude: float,
) -> tuple[float, float]:
    """Validate latitude and longitude values."""

    coordinates = {
        "latitude": (latitude, -90, 90),
        "longitude": (longitude, -180, 180),
    }

    validated = {}

    for name, (value, minimum, maximum) in coordinates.items():
        if type(value) not in (int, float):
            raise ValidationError(f"{name} must be a numeric value.")

        if not minimum <= value <= maximum:
            raise ValidationError(f"{name} must be between {minimum} and {maximum}.")

        if not isfinite(value):
            raise ValidationError(f"{name} must be finite.")

        validated[name] = float(value)

    return (
        validated["latitude"],
        validated["longitude"],
    )


def build_geography_point(
    latitude: float,
    longitude: float,
):
    """Construct a PostGIS geography point expression."""

    latitude, longitude = validate_coordinates(
        latitude,
        longitude,
    )

    return cast(
        func.ST_SetSRID(
            func.ST_MakePoint(
                longitude,
                latitude,
            ),
            GEOGRAPHIC_SRID,
        ),
        Geography(
            geometry_type="POINT",
            srid=GEOGRAPHIC_SRID,
            spatial_index=False,
        ),
    )


def metres_to_kilometres(
    distance_metres: float,
) -> float:
    """Convert a valid PostGIS distance to kilometres."""

    if distance_metres is None:
        raise ConflictError("Geographical distance could not be calculated.")

    distance_km = float(distance_metres) / METRES_PER_KILOMETRE

    if not isfinite(distance_km) or distance_km < 0 or distance_km > MAX_DISTANCE_KM:
        raise ConflictError("Invalid geographical distance calculated.")

    return distance_km


def calculate_coordinate_distance(
    origin_latitude: float,
    origin_longitude: float,
    destination_latitude: float,
    destination_longitude: float,
) -> float:
    """Calculate geographical distance between coordinates."""

    origin = build_geography_point(
        origin_latitude,
        origin_longitude,
    )

    destination = build_geography_point(
        destination_latitude,
        destination_longitude,
    )

    statement = select(
        func.ST_Distance(
            origin,
            destination,
            True,
        )
    )

    distance_metres = db.session.execute(statement).scalar_one()

    return metres_to_kilometres(distance_metres)


def get_address_location(address_id: UUID):
    """Retrieve a valid stored address geography point."""

    address = db.session.get(Address, address_id)

    if address is None:
        raise NotFoundError("Address not found.")

    if address.location is None:
        raise ConflictError("Address has no geographical location.")

    geography_type = Geography(
        geometry_type="POINT",
        srid=GEOGRAPHIC_SRID,
        spatial_index=False,
    )

    is_empty = db.session.scalar(
        select(
            func.ST_IsEmpty(
                cast(
                    cast(address.location, geography_type),
                    Geometry,
                )
            )
        )
    )

    if is_empty is not False:
        raise ConflictError("Address has an empty geographical location.")

    return address.location


def calculate_address_distance(
    origin_address_id: UUID,
    destination_address_id: UUID,
) -> float:
    """Calculate distance between two stored addresses."""

    origin = get_address_location(origin_address_id)

    destination = get_address_location(destination_address_id)

    geography_type = Geography(
        geometry_type="POINT",
        srid=GEOGRAPHIC_SRID,
        spatial_index=False,
    )

    statement = select(
        func.ST_Distance(
            cast(origin, geography_type),
            cast(destination, geography_type),
            True,
        )
    )

    distance_metres = db.session.execute(statement).scalar_one()

    return metres_to_kilometres(distance_metres)


def calculate_donation_ngo_distance(
    donation_id: UUID,
    ngo_id: UUID,
) -> float:
    """Calculate distance from donation pickup to NGO."""

    donation = db.session.get(
        Donation,
        donation_id,
    )

    if donation is None:
        raise NotFoundError("Donation not found.")

    ngo = db.session.get(
        NGOProfile,
        ngo_id,
    )

    if ngo is None:
        raise NotFoundError("NGO profile not found.")

    if ngo.address_id is None:
        raise ConflictError("NGO has no configured address.")

    return calculate_address_distance(
        donation.pickup_address_id,
        ngo.address_id,
    )


def validate_search_radius(radius_km: float) -> float:
    """Validate the NGO search radius."""

    if type(radius_km) not in (int, float):
        raise ValidationError("Search radius must be a numeric value.")

    if not 0 < radius_km <= MAX_SEARCH_RADIUS_KM:
        raise ValidationError(
            f"Search radius must be greater than 0 "
            f"and at most {MAX_SEARCH_RADIUS_KM} km."
        )

    if not isfinite(radius_km):
        raise ValidationError("Search radius must be finite.")

    return float(radius_km)


def validate_candidate_limit(candidate_limit: int) -> int:
    """Validate the maximum number of NGO candidates."""

    if type(candidate_limit) is not int:
        raise ValidationError("Candidate limit must be an integer.")

    if not 1 <= candidate_limit <= MAX_CANDIDATE_LIMIT:
        raise ValidationError(
            f"Candidate limit must be between 1 and {MAX_CANDIDATE_LIMIT}."
        )

    return candidate_limit


def search_nearby_ngos(
    origin,
    *,
    radius_km: float = DEFAULT_SEARCH_RADIUS_KM,
    candidate_limit: int = DEFAULT_CANDIDATE_LIMIT,
) -> list[dict]:
    """Discover and rank operational NGOs by distance."""

    radius_km = validate_search_radius(radius_km)

    candidate_limit = validate_candidate_limit(candidate_limit)

    radius_metres = radius_km * METRES_PER_KILOMETRE

    distance_expression = func.ST_Distance(
        Address.location,
        origin,
        True,
    ).label("distance_metres")

    statement = (
        select(
            NGOProfile.id.label("ngo_id"),
            NGOProfile.organization_name,
            NGOProfile.ngo_type,
            NGOProfile.beneficiary_group,
            NGOProfile.daily_capacity_meals,
            NGOProfile.current_beneficiaries,
            NGOProfile.accepted_food_categories,
            NGOProfile.is_verified,
            NGOProfile.is_active,
            Address.id.label("address_id"),
            City.id.label("city_id"),
            City.name.label("city"),
            City.state.label("state"),
            distance_expression,
        )
        .select_from(NGOProfile)
        .join(
            User,
            User.id == NGOProfile.user_id,
        )
        .join(
            Address,
            Address.id == NGOProfile.address_id,
        )
        .join(
            City,
            City.id == Address.city_id,
        )
        .where(
            NGOProfile.is_verified.is_(True),
            NGOProfile.is_active.is_(True),
            User.is_active.is_(True),
            User.role == UserRole.NGO.value,
            NGOProfile.daily_capacity_meals > 0,
            NGOProfile.address_id.is_not(None),
            Address.location.is_not(None),
            func.ST_IsEmpty(cast(Address.location, Geometry)).is_(False),
            func.ST_DWithin(
                Address.location,
                origin,
                radius_metres,
                True,
            ),
        )
        .order_by(
            distance_expression.asc(),
            NGOProfile.id.asc(),
        )
        .limit(candidate_limit)
    )

    rows = db.session.execute(statement).mappings().all()

    candidates = []

    for row in rows:
        candidates.append(
            {
                "ngo_id": str(row["ngo_id"]),
                "organization_name": row["organization_name"],
                "ngo_type": row["ngo_type"],
                "beneficiary_group": row["beneficiary_group"],
                "daily_capacity_meals": row["daily_capacity_meals"],
                "current_beneficiaries": row["current_beneficiaries"],
                "accepted_food_categories": row["accepted_food_categories"],
                "is_verified": row["is_verified"],
                "is_active": row["is_active"],
                "address_id": str(row["address_id"]),
                "city_id": str(row["city_id"]),
                "city": row["city"],
                "state": row["state"],
                "distance_km": metres_to_kilometres(row["distance_metres"]),
            }
        )

    return candidates


def find_nearby_ngos_by_coordinates(
    latitude: float,
    longitude: float,
    *,
    radius_km: float = DEFAULT_SEARCH_RADIUS_KM,
    candidate_limit: int = DEFAULT_CANDIDATE_LIMIT,
) -> list[dict]:
    """Find nearest operational NGOs by coordinates."""

    origin = build_geography_point(
        latitude,
        longitude,
    )

    return search_nearby_ngos(
        origin,
        radius_km=radius_km,
        candidate_limit=candidate_limit,
    )


def find_nearby_ngos_by_address(
    address_id: UUID,
    *,
    radius_km: float = DEFAULT_SEARCH_RADIUS_KM,
    candidate_limit: int = DEFAULT_CANDIDATE_LIMIT,
) -> list[dict]:
    """Find nearest operational NGOs by address."""

    location = get_address_location(address_id)

    origin = cast(
        location,
        Geography(
            geometry_type="POINT",
            srid=GEOGRAPHIC_SRID,
            spatial_index=False,
        ),
    )

    return search_nearby_ngos(
        origin,
        radius_km=radius_km,
        candidate_limit=candidate_limit,
    )


def find_nearby_ngos_for_donation(
    donation_id: UUID,
    *,
    radius_km: float = DEFAULT_SEARCH_RADIUS_KM,
    candidate_limit: int = DEFAULT_CANDIDATE_LIMIT,
) -> list[dict]:
    """Find nearest operational NGOs for a donation."""

    donation = db.session.get(
        Donation,
        donation_id,
    )

    if donation is None:
        raise NotFoundError("Donation not found.")

    return find_nearby_ngos_by_address(
        donation.pickup_address_id,
        radius_km=radius_km,
        candidate_limit=candidate_limit,
    )
