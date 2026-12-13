"""Verify FoodBridge AI donor management APIs."""

from uuid import uuid4

from flask_jwt_extended import create_access_token
from sqlalchemy import select

from app import create_app
from app.extensions import db
from app.models import DonorProfile, User

app = create_app(
    config_overrides={
        "LOG_LEVEL": "WARNING",
        "RATELIMIT_ENABLED": False,
    },
    environment="development",
)

BASE_URL = "/api/v1"
DONOR_URL = f"{BASE_URL}/donors/me"

EMAIL = f"verify-donor-{uuid4().hex}@example.com"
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


def get_headers(user):
    token = create_access_token(
        identity=str(user.id),
        additional_claims={"role": user.role},
    )

    return {"Authorization": f"Bearer {token}"}


def get_data(response):
    return (response.get_json() or {}).get("data") or {}


def find_user(email):
    return db.session.scalar(
        select(User).where(User.email == email)
    )


def main():

    with app.app_context():

        client = app.test_client()

        try:

            # 1. Temporary donor setup

            print("\n1. ACCOUNT SETUP")

            response = client.post(
                f"{BASE_URL}/auth/register",
                json={
                    "full_name": "Verification Donor",
                    "email": EMAIL,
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

            user = find_user(EMAIL)
            headers = get_headers(user)

            # 2. Donor profile retrieval

            print("\n2. PROFILE RETRIEVAL")

            response = client.get(
                DONOR_URL,
                headers=headers,
            )

            data = get_data(response)

            check(
                "Donor profile retrieved",
                response.status_code == 200,
            )

            check(
                "Correct donor identity",
                data.get("user_id") == str(user.id),
            )

            check(
                "Correct donor type",
                data.get("donor_type") == "individual",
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
                "Missing address handled",
                "address" in data and data["address"] is None,
            )

            # 3. Profile updates

            print("\n3. PROFILE UPDATE")

            response = client.patch(
                DONOR_URL,
                headers=headers,
                json={
                    "donor_type": "restaurant",
                    "organization_name": "Test Restaurant",
                },
            )

            data = get_data(response)

            check(
                "Donor profile updated",
                response.status_code == 200,
            )

            check(
                "Donor type updated",
                data.get("donor_type") == "restaurant",
            )

            check(
                "Organization name updated",
                data.get("organization_name")
                == "Test Restaurant",
            )

            response = client.get(
                DONOR_URL,
                headers=headers,
            )

            data = get_data(response)

            check(
                "Profile changes persisted",
                response.status_code == 200
                and data.get("donor_type") == "restaurant"
                and data.get("organization_name")
                == "Test Restaurant",
            )

            # 4. Verification status management

            print("\n4. VERIFICATION STATUS")

            profile = db.session.scalar(
                select(DonorProfile).where(
                    DonorProfile.user_id == user.id
                )
            )

            profile.is_verified = True
            db.session.commit()

            response = client.patch(
                DONOR_URL,
                headers=headers,
                json={
                    "organization_name": "Test Restaurant"
                },
            )

            data = get_data(response)

            check(
                "Unchanged information preserves verification",
                response.status_code == 200
                and data.get("is_verified") is True,
            )

            response = client.patch(
                DONOR_URL,
                headers=headers,
                json={
                    "organization_name": "Updated Restaurant"
                },
            )

            data = get_data(response)

            check(
                "Changed information resets verification",
                response.status_code == 200
                and data.get("is_verified") is False,
            )

            # 5. Validation and security

            print("\n5. VALIDATION AND SECURITY")

            invalid_updates = [
                (
                    "Self-verification rejected",
                    {"is_verified": True},
                ),
                (
                    "User ID modification rejected",
                    {"user_id": str(uuid4())},
                ),
                (
                    "Address ID modification rejected",
                    {"address_id": str(uuid4())},
                ),
                (
                    "Empty update rejected",
                    {},
                ),
                (
                    "Invalid donor type rejected",
                    {"donor_type": " "},
                ),
            ]

            for name, payload in invalid_updates:

                response = client.patch(
                    DONOR_URL,
                    headers=headers,
                    json=payload,
                )

                check(name, response.status_code == 422)

            response = client.get(DONOR_URL)

            check(
                "Unauthenticated access rejected",
                response.status_code == 401,
            )

            # 6. Role-based access control

            print("\n6. ROLE-BASED ACCESS CONTROL")

            accounts = {
                "NGO": "test.ngo@example.com",
                "VOLUNTEER": "test.volunteer@example.com",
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
                    DONOR_URL,
                    headers=other_headers,
                )

                check(
                    f"{role} donor retrieval rejected",
                    response.status_code == 403,
                )

                response = client.patch(
                    DONOR_URL,
                    headers=other_headers,
                    json={"donor_type": "restaurant"},
                )

                check(
                    f"{role} donor update rejected",
                    response.status_code == 403,
                )

            # 7. Existing donor address integration

            print("\n7. ADDRESS INTEGRATION")

            demo_donor = find_user(
                "donor@foodbridge.example"
            )

            if demo_donor is None:
                raise RuntimeError("Demo donor not found.")

            response = client.get(
                DONOR_URL,
                headers=get_headers(demo_donor),
            )

            data = get_data(response)
            address = data.get("address")

            check(
                "Existing pickup address included",
                response.status_code == 200
                and isinstance(address, dict)
                and bool(address.get("id")),
            )

            check(
                "Donor profiles remain isolated",
                response.status_code == 200
                and data.get("user_id") == str(demo_donor.id)
                and data.get("user_id") != str(user.id),
            )

        finally:

            # 8. Cleanup

            print("\n8. CLEANUP")

            db.session.rollback()

            user = find_user(EMAIL)

            if user is not None:

                profile = db.session.scalar(
                    select(DonorProfile).where(
                        DonorProfile.user_id == user.id
                    )
                )

                if profile is not None:
                    db.session.delete(profile)
                    db.session.flush()

                db.session.delete(user)
                db.session.commit()

            check(
                "Temporary donor removed",
                find_user(EMAIL) is None,
            )

    print("\n" + "=" * 50)
    print("DONOR MANAGEMENT VERIFICATION")
    print("=" * 50)

    print(f"Passed: {passed}")
    print(f"Failed: {failed}")
    print(f"Total:  {passed + failed}")

    if failed == 0 and passed == 28:
        print("STATUS: DONOR_MANAGEMENT_VERIFIED")
    else:
        print("STATUS: DONOR_MANAGEMENT_VERIFICATION_FAILED")
        raise SystemExit(1)


if __name__ == "__main__":
    main()