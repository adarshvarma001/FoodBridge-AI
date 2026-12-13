"""Verify FoodBridge AI administrator profile management."""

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
    VolunteerProfile,
)

app = create_app(
    config_overrides={
        "LOG_LEVEL": "WARNING",
        "RATELIMIT_ENABLED": False,
    },
    environment="development",
)

BASE_URL = "/api/v1"
PENDING_URL = f"{BASE_URL}/admin/profiles/pending"

RUN_ID = uuid4().hex
PASSWORD = "TestPassword123!"

EMAILS = {
    "DONOR": f"verify-admin-donor-{RUN_ID}@example.com",
    "NGO": f"verify-admin-ngo-{RUN_ID}@example.com",
    "VOLUNTEER": f"verify-admin-volunteer-{RUN_ID}@example.com",
}

PROFILE_MODELS = {
    "DONOR": DonorProfile,
    "NGO": NGOProfile,
    "VOLUNTEER": VolunteerProfile,
}

passed = 0
failed = 0


def check(name, condition):
    global passed, failed

    if condition:
        passed += 1
        print(f"[PASS] {name}")
    else:
        failed += 1
        print(f"[FAIL] {name}")


def find_user(email):
    return db.session.scalar(
        select(User).where(User.email == email)
    )


def get_headers(user):
    token = create_access_token(
        identity=str(user.id),
        additional_claims={"role": user.role},
    )

    return {"Authorization": f"Bearer {token}"}


def get_data(response):
    return (response.get_json() or {}).get("data") or {}


def verification_url(user_id):
    return f"{BASE_URL}/admin/profiles/{user_id}/verify"


def get_profile(user):
    model = PROFILE_MODELS[user.role]

    return db.session.scalar(
        select(model).where(model.user_id == user.id)
    )


def main():

    with app.app_context():

        client = app.test_client()
        users = {}
        address_ids = set()

        try:

            # 1. Account setup

            print("\n1. ACCOUNT SETUP")

            admin = find_user("admin@foodbridge.example")

            if admin is None:
                raise RuntimeError("Administrator account not found.")

            admin_headers = get_headers(admin)

            registrations = {
                "DONOR": {
                    "donor_type": "restaurant",
                    "organization_name": "Verification Restaurant",
                },
                "NGO": {
                    "organization_name": "Verification NGO",
                    "registration_number": f"ADMIN-{RUN_ID}",
                    "ngo_type": "community_kitchen",
                    "beneficiary_group": "general",
                    "daily_capacity_meals": 500,
                    "current_beneficiaries": 300,
                    "accepted_food_categories": [
                        "vegetarian",
                        "vegan",
                    ],
                },
                "VOLUNTEER": {},
            }

            for role, profile_data in registrations.items():

                response = client.post(
                    f"{BASE_URL}/auth/register",
                    json={
                        "full_name": f"Verification {role}",
                        "email": EMAILS[role],
                        "password": PASSWORD,
                        "role": role,
                        **profile_data,
                    },
                )

                check(
                    f"Temporary {role} created",
                    response.status_code == 201,
                )

                if response.status_code != 201:
                    raise RuntimeError(
                        f"{role} registration failed."
                    )

                users[role] = find_user(EMAILS[role])

            # 2. Pending profile retrieval

            print("\n2. PENDING PROFILE RETRIEVAL")

            response = client.get(
                PENDING_URL,
                headers=admin_headers,
            )

            data = get_data(response)

            check(
                "Pending profiles retrieved",
                response.status_code == 200,
            )

            role_keys = {
                "DONOR": "donors",
                "NGO": "ngos",
                "VOLUNTEER": "volunteers",
            }

            for role, key in role_keys.items():

                check(
                    f"Pending {role} included",
                    any(
                        profile["user_id"] == str(users[role].id)
                        for profile in data.get(key, [])
                    ),
                )

            counts = data.get("counts", {})

            check(
                "Pending profile counts are correct",
                all(
                    counts.get(key) == len(data.get(key, []))
                    for key in role_keys.values()
                )
                and counts.get("total")
                == sum(
                    len(data.get(key, []))
                    for key in role_keys.values()
                ),
            )

            check(
                "Password hashes not exposed",
                "password_hash" not in str(data),
            )

            # 3. Incomplete profile rejection

            print("\n3. INCOMPLETE PROFILE VALIDATION")

            for role, user in users.items():

                response = client.patch(
                    verification_url(user.id),
                    headers=admin_headers,
                    json={"is_verified": True},
                )

                check(
                    f"Incomplete {role} approval rejected",
                    response.status_code == 409,
                )

            # 4. Profile configuration

            print("\n4. PROFILE CONFIGURATION")

            city = db.session.scalar(
                select(City).where(City.name == "Hyderabad")
            )

            if city is None:
                raise RuntimeError("Hyderabad city not found.")

            for role in ("DONOR", "NGO"):

                user = users[role]

                response = client.post(
                    f"{BASE_URL}/locations/addresses",
                    headers=get_headers(user),
                    json={
                        "city_id": str(city.id),
                        "address_line": f"Verification {role} Address",
                        "postal_code": "500081",
                        "latitude": 17.4483,
                        "longitude": 78.3915,
                    },
                )

                check(
                    f"{role} address configured",
                    response.status_code == 201,
                )

                profile = get_profile(user)

                if profile.address_id is not None:
                    address_ids.add(profile.address_id)

            volunteer = users["VOLUNTEER"]
            volunteer_headers = get_headers(volunteer)

            response = client.patch(
                f"{BASE_URL}/volunteers/me",
                headers=volunteer_headers,
                json={
                    "vehicle_type": "two_wheeler",
                    "vehicle_capacity_kg": 25,
                },
            )

            check(
                "Volunteer vehicle configured",
                response.status_code == 200,
            )

            # 5. Administrator approval

            print("\n5. ADMINISTRATOR APPROVAL")

            for role, user in users.items():

                response = client.patch(
                    verification_url(user.id),
                    headers=admin_headers,
                    json={"is_verified": True},
                )

                check(
                    f"{role} approved successfully",
                    response.status_code == 200
                    and get_data(response).get("is_verified") is True,
                )

            response = client.get(
                PENDING_URL,
                headers=admin_headers,
            )

            data = get_data(response)

            for role, key in role_keys.items():

                check(
                    f"Verified {role} removed from pending list",
                    response.status_code == 200
                    and not any(
                        profile["user_id"] == str(users[role].id)
                        for profile in data.get(key, [])
                    ),
                )

            # 6. Verification persistence

            print("\n6. VERIFICATION PERSISTENCE")

            profile_urls = {
                "DONOR": f"{BASE_URL}/donors/me",
                "NGO": f"{BASE_URL}/ngos/me",
                "VOLUNTEER": f"{BASE_URL}/volunteers/me",
            }

            for role, user in users.items():

                response = client.get(
                    profile_urls[role],
                    headers=get_headers(user),
                )

                check(
                    f"{role} verification persisted",
                    response.status_code == 200
                    and get_data(response).get("is_verified") is True,
                )

            check(
                "Approval does not automatically enable availability",
                get_data(response).get("is_available") is False,
            )

            # 7. Volunteer availability integration

            print("\n7. VOLUNTEER AVAILABILITY INTEGRATION")

            response = client.patch(
                f"{BASE_URL}/volunteers/availability",
                headers=volunteer_headers,
                json={"is_available": True},
            )

            check(
                "Verified volunteer still requires location",
                response.status_code == 409,
            )

            response = client.patch(
                f"{BASE_URL}/volunteers/location",
                headers=volunteer_headers,
                json={
                    "latitude": 17.4600,
                    "longitude": 78.3950,
                },
            )

            check(
                "Volunteer location configured",
                response.status_code == 200,
            )

            response = client.patch(
                f"{BASE_URL}/volunteers/availability",
                headers=volunteer_headers,
                json={"is_available": True},
            )

            check(
                "Verified volunteer becomes available",
                response.status_code == 200
                and get_data(response).get("is_available") is True,
            )

            # 8. Verification revocation

            print("\n8. VERIFICATION REVOCATION")

            for role, user in users.items():

                response = client.patch(
                    verification_url(user.id),
                    headers=admin_headers,
                    json={"is_verified": False},
                )

                check(
                    f"{role} verification revoked",
                    response.status_code == 200
                    and get_data(response).get("is_verified") is False,
                )

            check(
                "Volunteer revocation disables availability",
                get_data(response).get("is_available") is False,
            )

            response = client.get(
                PENDING_URL,
                headers=admin_headers,
            )

            data = get_data(response)

            for role, key in role_keys.items():

                check(
                    f"Revoked {role} returns to pending list",
                    response.status_code == 200
                    and any(
                        profile["user_id"] == str(users[role].id)
                        for profile in data.get(key, [])
                    ),
                )

            # 9. Request validation

            print("\n9. REQUEST VALIDATION")

            donor = users["DONOR"]

            invalid_payloads = [
                ("String boolean rejected", {"is_verified": "true"}),
                ("Integer boolean rejected", {"is_verified": 1}),
                ("Null verification rejected", {"is_verified": None}),
                ("Missing verification rejected", {}),
                (
                    "Unknown field rejected",
                    {
                        "is_verified": True,
                        "is_active": True,
                    },
                ),
            ]

            for name, payload in invalid_payloads:

                response = client.patch(
                    verification_url(donor.id),
                    headers=admin_headers,
                    json=payload,
                )

                check(name, response.status_code == 422)

            response = client.patch(
                verification_url(uuid4()),
                headers=admin_headers,
                json={"is_verified": True},
            )

            check(
                "Unknown user rejected",
                response.status_code == 404,
            )

            response = client.patch(
                verification_url(admin.id),
                headers=admin_headers,
                json={"is_verified": True},
            )

            check(
                "Administrator profile verification rejected",
                response.status_code == 409,
            )

            donor.is_active = False
            db.session.commit()

            response = client.patch(
                verification_url(donor.id),
                headers=admin_headers,
                json={"is_verified": True},
            )

            check(
                "Inactive user approval rejected",
                response.status_code == 409,
            )

            response = client.get(
                PENDING_URL,
                headers=admin_headers,
            )

            check(
                "Inactive user excluded from pending list",
                response.status_code == 200
                and not any(
                    profile["user_id"] == str(donor.id)
                    for profile in get_data(response).get("donors", [])
                ),
            )

            donor.is_active = True
            db.session.commit()

            # 10. Role-based access control

            print("\n10. ROLE-BASED ACCESS CONTROL")

            for role, user in users.items():

                headers = get_headers(user)

                response = client.get(
                    PENDING_URL,
                    headers=headers,
                )

                check(
                    f"{role} pending list access rejected",
                    response.status_code == 403,
                )

                response = client.patch(
                    verification_url(user.id),
                    headers=headers,
                    json={"is_verified": True},
                )

                check(
                    f"{role} self-verification rejected",
                    response.status_code == 403,
                )

            response = client.get(PENDING_URL)

            check(
                "Unauthenticated pending list access rejected",
                response.status_code == 401,
            )

            response = client.patch(
                verification_url(donor.id),
                json={"is_verified": True},
            )

            check(
                "Unauthenticated verification rejected",
                response.status_code == 401,
            )

        finally:

            # 11. Cleanup

            print("\n11. CLEANUP")

            db.session.rollback()

            for role, email in EMAILS.items():

                user = find_user(email)

                if user is not None:

                    profile = get_profile(user)

                    if profile is not None:

                        address_id = getattr(
                            profile,
                            "address_id",
                            None,
                        )

                        if address_id is not None:
                            address_ids.add(address_id)

                        db.session.delete(profile)
                        db.session.flush()

                    db.session.delete(user)
                    db.session.flush()

            for address_id in address_ids:

                address = db.session.get(Address, address_id)

                if address is not None:
                    db.session.delete(address)

            db.session.commit()

            check(
                "Temporary users removed",
                all(
                    find_user(email) is None
                    for email in EMAILS.values()
                ),
            )

            check(
                "Temporary addresses removed",
                all(
                    db.session.get(Address, address_id) is None
                    for address_id in address_ids
                ),
            )

    print("\n" + "=" * 50)
    print("ADMINISTRATOR MANAGEMENT VERIFICATION")
    print("=" * 50)

    print(f"Passed: {passed}")
    print(f"Failed: {failed}")
    print(f"Total:  {passed + failed}")

    if failed == 0 and passed == 54:
        print("STATUS: ADMIN_MANAGEMENT_VERIFIED")
    else:
        print("STATUS: ADMIN_MANAGEMENT_VERIFICATION_FAILED")
        raise SystemExit(1)


if __name__ == "__main__":
    main()