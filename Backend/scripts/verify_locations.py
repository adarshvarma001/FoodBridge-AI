"""Verify FoodBridge AI location management APIs."""

from uuid import uuid4

from flask_jwt_extended import create_access_token
from sqlalchemy import select

from app import create_app
from app.extensions import db
from app.models import (
    Address,
    City,
    DonorProfile,
    NGOProfile,
    User,
)

app = create_app(
    config_overrides={
        "LOG_LEVEL": "WARNING",
        "RATELIMIT_ENABLED": False,
    },
    environment="development",
)

BASE_URL = "/api/v1"
LOCATION_URL = f"{BASE_URL}/locations"

DONOR_EMAIL = f"location-donor-{uuid4().hex}@example.com"
NGO_EMAIL = f"location-ngo-{uuid4().hex}@example.com"

PASSWORD = "TestPassword123!"

passed = 0
failed = 0

address_ids = set()


def check(name, condition):
    global passed, failed

    if condition:
        passed += 1
        print(f"[PASS] {name}")
    else:
        failed += 1
        print(f"[FAIL] {name}")


def get_headers(user):
    token = create_access_token(
        identity=str(user.id),
        additional_claims={"role": user.role},
    )

    return {
        "Authorization": f"Bearer {token}"
    }


def get_data(response):
    return (response.get_json() or {}).get("data")


def remember_address(response):
    data = get_data(response)

    if isinstance(data, dict) and data.get("id"):
        from uuid import UUID

        address_ids.add(UUID(data["id"]))

    return data or {}


def main():

    with app.app_context():

        client = app.test_client()

        city = db.session.scalar(
            select(City).where(City.name == "Hyderabad")
        )

        if city is None:
            raise RuntimeError("Hyderabad city not found.")

        city_id = str(city.id)

        try:

            # 1. Temporary account setup

            print("\n1. ACCOUNT SETUP")

            response = client.post(
                f"{BASE_URL}/auth/register",
                json={
                    "full_name": "Location Test Donor",
                    "email": DONOR_EMAIL,
                    "password": PASSWORD,
                    "role": "DONOR",
                    "donor_type": "individual",
                },
            )

            check(
                "Temporary donor created",
                response.status_code == 201,
            )

            if response.status_code != 201:
                raise RuntimeError("Donor setup failed.")

            response = client.post(
                f"{BASE_URL}/auth/register",
                json={
                    "full_name": "Location Test NGO",
                    "email": NGO_EMAIL,
                    "password": PASSWORD,
                    "role": "NGO",
                    "organization_name": "Location Test Foundation",
                    "ngo_type": "community_kitchen",
                    "beneficiary_group": "general",
                    "daily_capacity_meals": 500,
                    "current_beneficiaries": 300,
                },
            )

            check(
                "Temporary NGO created",
                response.status_code == 201,
            )

            if response.status_code != 201:
                raise RuntimeError("NGO setup failed.")

            donor = db.session.scalar(
                select(User).where(User.email == DONOR_EMAIL)
            )

            ngo = db.session.scalar(
                select(User).where(User.email == NGO_EMAIL)
            )

            volunteer = db.session.scalar(
                select(User).where(
                    User.email == "test.volunteer@example.com"
                )
            )

            if volunteer is None:
                raise RuntimeError("Test volunteer not found.")

            donor_headers = get_headers(donor)
            ngo_headers = get_headers(ngo)
            volunteer_headers = get_headers(volunteer)

            # 2. City retrieval

            print("\n2. CITY MANAGEMENT")

            response = client.get(
                f"{LOCATION_URL}/cities",
                headers=donor_headers,
            )

            cities = get_data(response) or []

            check(
                "City list retrieved",
                response.status_code == 200,
            )

            check(
                "Hyderabad available",
                any(
                    item["id"] == city_id
                    for item in cities
                ),
            )

            # 3. Donor address

            print("\n3. DONOR ADDRESS MANAGEMENT")

            response = client.get(
                f"{LOCATION_URL}/addresses/me",
                headers=donor_headers,
            )

            check(
                "Missing address handled",
                response.status_code == 404,
            )

            donor_address = {
                "city_id": city_id,
                "address_line": "Test Pickup Address, Madhapur",
                "postal_code": "500081",
                "latitude": 17.4483,
                "longitude": 78.3915,
            }

            response = client.post(
                f"{LOCATION_URL}/addresses",
                headers=donor_headers,
                json=donor_address,
            )

            data = remember_address(response)

            check(
                "Donor address created",
                response.status_code == 201,
            )

            if response.status_code != 201:
                raise RuntimeError("Address creation failed.")

            original_address_id = data["id"]

            check(
                "Coordinates stored correctly",
                abs(data["latitude"] - 17.4483) < 0.000001
                and abs(data["longitude"] - 78.3915) < 0.000001,
            )

            response = client.get(
                f"{LOCATION_URL}/addresses/me",
                headers=donor_headers,
            )

            data = get_data(response) or {}

            check(
                "Donor address retrieved",
                response.status_code == 200
                and data.get("id") == original_address_id,
            )

            response = client.post(
                f"{LOCATION_URL}/addresses",
                headers=donor_headers,
                json=donor_address,
            )

            remember_address(response)

            check(
                "Duplicate address rejected",
                response.status_code == 409,
            )

            # 4. Address update

            print("\n4. ADDRESS UPDATE")

            response = client.patch(
                f"{LOCATION_URL}/addresses/me",
                headers=donor_headers,
                json={
                    "address_line": "Updated Pickup Address",
                    "latitude": 17.4500,
                    "longitude": 78.4000,
                },
            )

            data = remember_address(response)

            check(
                "Address updated",
                response.status_code == 200,
            )

            check(
                "Replacement address created",
                bool(data.get("id"))
                and data["id"] != original_address_id,
            )

            check(
                "Updated coordinates correct",
                abs(data.get("latitude", 0) - 17.4500) < 0.000001
                and abs(data.get("longitude", 0) - 78.4000) < 0.000001,
            )

            from uuid import UUID

            original_address = db.session.get(
                Address,
                UUID(original_address_id),
            )

            check(
                "Historical address preserved",
                original_address is not None
                and original_address.address_line
                == donor_address["address_line"],
            )

            # 5. NGO address and ownership

            print("\n5. NGO ADDRESS AND OWNERSHIP")

            response = client.get(
                f"{LOCATION_URL}/addresses/me",
                headers=ngo_headers,
            )

            check(
                "NGO cannot retrieve donor address",
                response.status_code == 404,
            )

            response = client.post(
                f"{LOCATION_URL}/addresses",
                headers=ngo_headers,
                json={
                    "city_id": city_id,
                    "address_line": "Test NGO Address, Kukatpally",
                    "postal_code": "500072",
                    "latitude": 17.4849,
                    "longitude": 78.3996,
                },
            )

            data = remember_address(response)

            check(
                "NGO address created",
                response.status_code == 201,
            )

            ngo_address_id = data.get("id")

            response = client.get(
                f"{LOCATION_URL}/addresses/me",
                headers=ngo_headers,
            )

            data = get_data(response) or {}

            check(
                "NGO retrieves its own address",
                response.status_code == 200
                and data.get("id") == ngo_address_id,
            )

            response = client.get(
                f"{LOCATION_URL}/addresses/me",
                headers=donor_headers,
            )

            data = get_data(response) or {}

            check(
                "Donor and NGO addresses isolated",
                response.status_code == 200
                and data.get("id") is not None
                and ngo_address_id is not None
                and data["id"] != ngo_address_id,
            )

            # 6. Validation and access control

            print("\n6. VALIDATION AND SECURITY")

            invalid_updates = [
                (
                    "Invalid latitude rejected",
                    {
                        "latitude": 100,
                        "longitude": 78.4,
                    },
                    422,
                ),
                (
                    "Invalid longitude rejected",
                    {
                        "latitude": 17.4,
                        "longitude": 200,
                    },
                    422,
                ),
                (
                    "Incomplete coordinates rejected",
                    {"latitude": 17.4},
                    422,
                ),
                (
                    "Unknown city rejected",
                    {
                        "city_id": str(uuid4()),
                        "latitude": 17.4,
                        "longitude": 78.4,
                    },
                    404,
                ),
                (
                    "Empty update rejected",
                    {},
                    422,
                ),
                (
                    "Address ID modification rejected",
                    {"address_id": str(uuid4())},
                    422,
                ),
            ]

            for name, payload, expected in invalid_updates:

                response = client.patch(
                    f"{LOCATION_URL}/addresses/me",
                    headers=donor_headers,
                    json=payload,
                )

                remember_address(response)

                check(
                    name,
                    response.status_code == expected,
                )

            response = client.post(
                f"{LOCATION_URL}/addresses",
                headers=volunteer_headers,
                json=donor_address,
            )

            remember_address(response)

            check(
                "Volunteer address creation rejected",
                response.status_code == 403,
            )

            response = client.get(
                f"{LOCATION_URL}/cities",
            )

            check(
                "Unauthenticated city access rejected",
                response.status_code == 401,
            )

        finally:

            print("\n7. CLEANUP")

            db.session.rollback()

            for email, model in [
                (DONOR_EMAIL, DonorProfile),
                (NGO_EMAIL, NGOProfile),
            ]:

                user = db.session.scalar(
                    select(User).where(User.email == email)
                )

                if user is not None:

                    profile = db.session.scalar(
                        select(model).where(
                            model.user_id == user.id
                        )
                    )

                    if profile is not None:

                        if profile.address_id is not None:
                            address_ids.add(profile.address_id)

                        db.session.delete(profile)
                        db.session.flush()

                    db.session.delete(user)
                    db.session.flush()

            for address_id in address_ids:

                address = db.session.get(
                    Address,
                    address_id,
                )

                if address is not None:
                    db.session.delete(address)

            db.session.commit()

            remaining_users = db.session.scalars(
                select(User).where(
                    User.email.in_([DONOR_EMAIL, NGO_EMAIL])
                )
            ).all()

            check(
                "Temporary accounts removed",
                len(remaining_users) == 0,
            )

            check(
                "Temporary addresses removed",
                all(
                    db.session.get(Address, address_id) is None
                    for address_id in address_ids
                ),
            )

    print("\n" + "=" * 50)
    print("LOCATION MANAGEMENT VERIFICATION")
    print("=" * 50)

    print(f"Passed: {passed}")
    print(f"Failed: {failed}")
    print(f"Total:  {passed + failed}")

    if failed == 0 and passed == 27:
        print("STATUS: LOCATION_MANAGEMENT_VERIFIED")
    else:
        print("STATUS: LOCATION_MANAGEMENT_VERIFICATION_FAILED")
        raise SystemExit(1)


if __name__ == "__main__":
    main()