"""Verify FoodBridge AI volunteer management APIs."""

from uuid import uuid4

from flask_jwt_extended import create_access_token
from sqlalchemy import select

from app import create_app
from app.extensions import db
from app.models import User, VolunteerProfile

app = create_app(
    config_overrides={
        "LOG_LEVEL": "WARNING",
        "RATELIMIT_ENABLED": False,
    },
    environment="development",
)

BASE_URL = "/api/v1"
PROFILE_URL = f"{BASE_URL}/volunteers/me"
AVAILABILITY_URL = f"{BASE_URL}/volunteers/availability"
LOCATION_URL = f"{BASE_URL}/volunteers/location"

EMAIL = f"verify-volunteer-{uuid4().hex}@example.com"
PASSWORD = "TestPassword123!"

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


def find_profile(user):
    return db.session.scalar(
        select(VolunteerProfile).where(
            VolunteerProfile.user_id == user.id
        )
    )


def main():

    with app.app_context():

        client = app.test_client()

        try:

            # 1. Temporary volunteer setup

            print("\n1. ACCOUNT SETUP")

            response = client.post(
                f"{BASE_URL}/auth/register",
                json={
                    "full_name": "Verification Volunteer",
                    "email": EMAIL,
                    "password": PASSWORD,
                    "role": "VOLUNTEER",
                },
            )

            check(
                "Temporary volunteer created",
                response.status_code == 201,
            )

            if response.status_code != 201:
                raise RuntimeError("Volunteer setup failed.")

            user = find_user(EMAIL)
            headers = get_headers(user)

            # 2. Profile retrieval

            print("\n2. PROFILE RETRIEVAL")

            response = client.get(
                PROFILE_URL,
                headers=headers,
            )

            data = get_data(response)

            check(
                "Volunteer profile retrieved",
                response.status_code == 200,
            )

            check(
                "Correct volunteer identity",
                data.get("user_id") == str(user.id),
            )

            check(
                "Personal information included",
                data.get("user", {}).get("email") == EMAIL,
            )

            check(
                "Password hash not exposed",
                "password_hash" not in data
                and "password_hash" not in data.get("user", {}),
            )

            check(
                "Default vehicle capacity is zero",
                data.get("vehicle_capacity_kg") == 0,
            )

            check(
                "Default availability is false",
                data.get("is_available") is False,
            )

            check(
                "Default verification is false",
                data.get("is_verified") is False,
            )

            check(
                "Missing location handled",
                "current_location" in data
                and data["current_location"] is None,
            )

            # 3. Vehicle management

            print("\n3. VEHICLE MANAGEMENT")

            response = client.patch(
                PROFILE_URL,
                headers=headers,
                json={
                    "vehicle_type": "two_wheeler",
                    "vehicle_capacity_kg": 25.5,
                },
            )

            data = get_data(response)

            check(
                "Vehicle profile updated",
                response.status_code == 200,
            )

            check(
                "Vehicle type updated",
                data.get("vehicle_type") == "two_wheeler",
            )

            check(
                "Vehicle capacity updated",
                data.get("vehicle_capacity_kg") == 25.5,
            )

            response = client.get(
                PROFILE_URL,
                headers=headers,
            )

            data = get_data(response)

            check(
                "Vehicle information persisted",
                response.status_code == 200
                and data.get("vehicle_type") == "two_wheeler"
                and data.get("vehicle_capacity_kg") == 25.5,
            )

            # 4. Availability eligibility

            print("\n4. AVAILABILITY ELIGIBILITY")

            response = client.patch(
                AVAILABILITY_URL,
                headers=headers,
                json={"is_available": True},
            )

            check(
                "Unverified volunteer cannot become available",
                response.status_code == 409,
            )

            # Simulate administrator verification.

            profile = find_profile(user)
            profile.is_verified = True
            db.session.commit()

            response = client.patch(
                AVAILABILITY_URL,
                headers=headers,
                json={"is_available": True},
            )

            check(
                "Missing location prevents availability",
                response.status_code == 409,
            )

            # 5. Location management

            print("\n5. LOCATION MANAGEMENT")

            response = client.patch(
                LOCATION_URL,
                headers=headers,
                json={
                    "latitude": 17.4600,
                    "longitude": 78.3950,
                },
            )

            data = get_data(response)
            location = data.get("current_location") or {}

            check(
                "Volunteer location updated",
                response.status_code == 200,
            )

            check(
                "Latitude stored correctly",
                location.get("latitude") == 17.4600,
            )

            check(
                "Longitude stored correctly",
                location.get("longitude") == 78.3950,
            )

            check(
                "Location update preserves verification",
                data.get("is_verified") is True,
            )

            response = client.get(
                PROFILE_URL,
                headers=headers,
            )

            check(
                "Location persisted",
                response.status_code == 200
                and get_data(response).get("current_location")
                == {
                    "latitude": 17.4600,
                    "longitude": 78.3950,
                },
            )

            # 6. Availability management

            print("\n6. AVAILABILITY MANAGEMENT")

            response = client.patch(
                AVAILABILITY_URL,
                headers=headers,
                json={"is_available": True},
            )

            check(
                "Eligible volunteer becomes available",
                response.status_code == 200
                and get_data(response).get("is_available") is True,
            )

            response = client.patch(
                AVAILABILITY_URL,
                headers=headers,
                json={"is_available": False},
            )

            check(
                "Volunteer becomes unavailable",
                response.status_code == 200
                and get_data(response).get("is_available") is False,
            )

            check(
                "Availability update preserves verification",
                get_data(response).get("is_verified") is True,
            )

            response = client.patch(
                AVAILABILITY_URL,
                headers=headers,
                json={"is_available": True},
            )

            check(
                "Volunteer becomes available again",
                response.status_code == 200
                and get_data(response).get("is_available") is True,
            )

            # 7. Vehicle changes and verification

            print("\n7. VERIFICATION MANAGEMENT")

            response = client.patch(
                PROFILE_URL,
                headers=headers,
                json={
                    "vehicle_type": "two_wheeler",
                    "vehicle_capacity_kg": 25.5,
                },
            )

            check(
                "Unchanged vehicle preserves verification",
                response.status_code == 200
                and get_data(response).get("is_verified") is True,
            )

            check(
                "Unchanged vehicle preserves availability",
                get_data(response).get("is_available") is True,
            )

            response = client.patch(
                PROFILE_URL,
                headers=headers,
                json={
                    "vehicle_type": "car",
                    "vehicle_capacity_kg": 100,
                },
            )

            data = get_data(response)

            check(
                "Vehicle information changed",
                response.status_code == 200
                and data.get("vehicle_type") == "car"
                and data.get("vehicle_capacity_kg") == 100,
            )

            check(
                "Vehicle change resets verification",
                data.get("is_verified") is False,
            )

            check(
                "Vehicle change disables availability",
                data.get("is_available") is False,
            )

            # 8. Additional eligibility checks

            print("\n8. CAPACITY AND VEHICLE ELIGIBILITY")

            profile = find_profile(user)
            profile.is_verified = True
            profile.vehicle_capacity_kg = 0
            db.session.commit()

            response = client.patch(
                AVAILABILITY_URL,
                headers=headers,
                json={"is_available": True},
            )

            check(
                "Zero capacity prevents availability",
                response.status_code == 409,
            )

            profile = find_profile(user)
            profile.vehicle_capacity_kg = 100
            profile.vehicle_type = None
            db.session.commit()

            response = client.patch(
                AVAILABILITY_URL,
                headers=headers,
                json={"is_available": True},
            )

            check(
                "Missing vehicle prevents availability",
                response.status_code == 409,
            )

            # 9. Validation and security

            print("\n9. VALIDATION AND SECURITY")

            invalid_requests = [
                (
                    "Negative capacity rejected",
                    PROFILE_URL,
                    {"vehicle_capacity_kg": -10},
                ),
                (
                    "Excessive capacity rejected",
                    PROFILE_URL,
                    {"vehicle_capacity_kg": 100000000},
                ),
                (
                    "Self-verification rejected",
                    PROFILE_URL,
                    {"is_verified": True},
                ),
                (
                    "Direct availability modification rejected",
                    PROFILE_URL,
                    {"is_available": True},
                ),
                (
                    "User ID modification rejected",
                    PROFILE_URL,
                    {"user_id": str(uuid4())},
                ),
                (
                    "Empty profile update rejected",
                    PROFILE_URL,
                    {},
                ),
                (
                    "Invalid latitude rejected",
                    LOCATION_URL,
                    {"latitude": 100, "longitude": 78},
                ),
                (
                    "Invalid longitude rejected",
                    LOCATION_URL,
                    {"latitude": 17, "longitude": 200},
                ),
                (
                    "Incomplete coordinates rejected",
                    LOCATION_URL,
                    {"latitude": 17},
                ),
                (
                    "Invalid availability value rejected",
                    AVAILABILITY_URL,
                    {"is_available": "invalid"},
                ),
                (
                    "Missing availability value rejected",
                    AVAILABILITY_URL,
                    {},
                ),
            ]

            for name, url, payload in invalid_requests:

                response = client.patch(
                    url,
                    headers=headers,
                    json=payload,
                )

                check(name, response.status_code == 422)

            response = client.get(PROFILE_URL)

            check(
                "Unauthenticated access rejected",
                response.status_code == 401,
            )

            # 10. Role-based access control

            print("\n10. ROLE-BASED ACCESS CONTROL")

            accounts = {
                "DONOR": "test.donor@example.com",
                "NGO": "test.ngo@example.com",
                "ADMIN": "admin@foodbridge.example",
            }

            for role, email in accounts.items():

                other_user = find_user(email)

                if other_user is None:
                    raise RuntimeError(
                        f"{role} test account not found."
                    )

                other_headers = get_headers(other_user)

                response = client.get(
                    PROFILE_URL,
                    headers=other_headers,
                )

                check(
                    f"{role} profile retrieval rejected",
                    response.status_code == 403,
                )

                requests = [
                    (
                        "profile update",
                        PROFILE_URL,
                        {"vehicle_type": "car"},
                    ),
                    (
                        "availability update",
                        AVAILABILITY_URL,
                        {"is_available": True},
                    ),
                    (
                        "location update",
                        LOCATION_URL,
                        {
                            "latitude": 17.4,
                            "longitude": 78.4,
                        },
                    ),
                ]

                for action, url, payload in requests:

                    response = client.patch(
                        url,
                        headers=other_headers,
                        json=payload,
                    )

                    check(
                        f"{role} {action} rejected",
                        response.status_code == 403,
                    )

            # 11. Existing volunteer and ownership

            print("\n11. PROFILE OWNERSHIP")

            demo_volunteer = find_user(
                "volunteer@foodbridge.example"
            )

            if demo_volunteer is None:
                raise RuntimeError("Demo volunteer not found.")

            response = client.get(
                PROFILE_URL,
                headers=get_headers(demo_volunteer),
            )

            data = get_data(response)

            check(
                "Existing volunteer profile retrieved",
                response.status_code == 200,
            )

            check(
                "Existing geographical location included",
                isinstance(data.get("current_location"), dict),
            )

            check(
                "Volunteer profiles remain isolated",
                data.get("user_id") == str(demo_volunteer.id)
                and data.get("user_id") != str(user.id),
            )

        finally:

            # 12. Cleanup

            print("\n12. CLEANUP")

            db.session.rollback()

            user = find_user(EMAIL)

            if user is not None:

                profile = find_profile(user)

                if profile is not None:
                    db.session.delete(profile)
                    db.session.flush()

                db.session.delete(user)
                db.session.commit()

            check(
                "Temporary volunteer removed",
                find_user(EMAIL) is None,
            )

    print("\n" + "=" * 50)
    print("VOLUNTEER MANAGEMENT VERIFICATION")
    print("=" * 50)

    print(f"Passed: {passed}")
    print(f"Failed: {failed}")
    print(f"Total:  {passed + failed}")

    if failed == 0 and passed == 59:
        print("STATUS: VOLUNTEER_MANAGEMENT_VERIFIED")
    else:
        print("STATUS: VOLUNTEER_MANAGEMENT_VERIFICATION_FAILED")
        raise SystemExit(1)


if __name__ == "__main__":
    main()