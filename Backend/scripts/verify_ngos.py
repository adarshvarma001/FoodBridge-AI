"""Verify FoodBridge AI NGO management APIs."""

from uuid import uuid4

from flask_jwt_extended import create_access_token
from sqlalchemy import select

from app import create_app
from app.extensions import db
from app.models import NGOProfile, User

app = create_app(
    config_overrides={
        "LOG_LEVEL": "WARNING",
        "RATELIMIT_ENABLED": False,
    },
    environment="development",
)

BASE_URL = "/api/v1"
NGO_URL = f"{BASE_URL}/ngos/me"

EMAIL = f"verify-ngo-{uuid4().hex}@example.com"
PASSWORD = "TestPassword123!"
REGISTRATION_NUMBER = f"TEST-{uuid4().hex}"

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


def main():

    with app.app_context():

        client = app.test_client()

        try:

            # 1. Temporary NGO setup

            print("\n1. ACCOUNT SETUP")

            response = client.post(
                f"{BASE_URL}/auth/register",
                json={
                    "full_name": "Verification NGO Coordinator",
                    "email": EMAIL,
                    "password": PASSWORD,
                    "role": "NGO",
                    "organization_name": "Verification Foundation",
                    "registration_number": REGISTRATION_NUMBER,
                    "ngo_type": "community_kitchen",
                    "beneficiary_group": "general",
                    "daily_capacity_meals": 500,
                    "current_beneficiaries": 300,
                    "accepted_food_categories": [
                        "vegetarian",
                        "vegan",
                    ],
                },
            )

            check(
                "Temporary NGO created",
                response.status_code == 201,
            )

            if response.status_code != 201:
                raise RuntimeError("NGO setup failed.")

            user = find_user(EMAIL)
            headers = get_headers(user)

            # 2. Profile retrieval

            print("\n2. PROFILE RETRIEVAL")

            response = client.get(
                NGO_URL,
                headers=headers,
            )

            data = get_data(response)

            check(
                "NGO profile retrieved",
                response.status_code == 200,
            )

            check(
                "Correct NGO identity",
                data.get("user_id") == str(user.id),
            )

            check(
                "Organization information included",
                data.get("organization_name")
                == "Verification Foundation",
            )

            check(
                "Registration number included",
                data.get("registration_number")
                == REGISTRATION_NUMBER,
            )

            check(
                "Daily capacity included",
                data.get("daily_capacity_meals") == 500,
            )

            check(
                "Beneficiary count included",
                data.get("current_beneficiaries") == 300,
            )

            check(
                "Food categories included",
                data.get("accepted_food_categories")
                == ["vegetarian", "vegan"],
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

            # 3. Operational updates

            print("\n3. OPERATIONAL UPDATES")

            profile = db.session.scalar(
                select(NGOProfile).where(
                    NGOProfile.user_id == user.id
                )
            )

            # Simulate administrator verification.
            profile.is_verified = True
            db.session.commit()

            response = client.patch(
                NGO_URL,
                headers=headers,
                json={
                    "daily_capacity_meals": 700,
                    "current_beneficiaries": 450,
                    "accepted_food_categories": [
                        "vegetarian",
                        "vegan",
                        "fruit",
                    ],
                },
            )

            data = get_data(response)

            check(
                "Operational update successful",
                response.status_code == 200,
            )

            check(
                "Daily capacity updated",
                data.get("daily_capacity_meals") == 700,
            )

            check(
                "Beneficiary count updated",
                data.get("current_beneficiaries") == 450,
            )

            check(
                "Food categories updated",
                data.get("accepted_food_categories")
                == ["vegetarian", "vegan", "fruit"],
            )

            check(
                "Operational update preserves verification",
                data.get("is_verified") is True,
            )

            response = client.get(
                NGO_URL,
                headers=headers,
            )

            data = get_data(response)

            check(
                "Operational changes persisted",
                response.status_code == 200
                and data.get("daily_capacity_meals") == 700
                and data.get("current_beneficiaries") == 450
                and data.get("accepted_food_categories")
                == ["vegetarian", "vegan", "fruit"],
            )

            # 4. Organization identity updates

            print("\n4. ORGANIZATION IDENTITY")

            response = client.patch(
                NGO_URL,
                headers=headers,
                json={
                    "organization_name": "Verification Foundation"
                },
            )

            check(
                "Unchanged identity preserves verification",
                response.status_code == 200
                and get_data(response).get("is_verified") is True,
            )

            response = client.patch(
                NGO_URL,
                headers=headers,
                json={
                    "organization_name": "Updated Foundation",
                    "ngo_type": "orphanage",
                    "beneficiary_group": "children",
                },
            )

            data = get_data(response)

            check(
                "Organization identity updated",
                response.status_code == 200
                and data.get("organization_name")
                == "Updated Foundation"
                and data.get("ngo_type") == "orphanage"
                and data.get("beneficiary_group") == "children",
            )

            check(
                "Identity change resets verification",
                data.get("is_verified") is False,
            )

            # 5. Registration number uniqueness

            print("\n5. REGISTRATION NUMBER")

            demo_ngo = find_user("ngo@foodbridge.example")

            if demo_ngo is None:
                raise RuntimeError("Demo NGO not found.")

            demo_profile = db.session.scalar(
                select(NGOProfile).where(
                    NGOProfile.user_id == demo_ngo.id
                )
            )

            if not demo_profile.registration_number:
                raise RuntimeError(
                    "Demo NGO registration number missing."
                )

            response = client.patch(
                NGO_URL,
                headers=headers,
                json={
                    "registration_number":
                        demo_profile.registration_number,
                },
            )

            check(
                "Duplicate registration number rejected",
                response.status_code == 409,
            )

            new_registration = f"UPDATED-{uuid4().hex}"

            response = client.patch(
                NGO_URL,
                headers=headers,
                json={
                    "registration_number": new_registration,
                },
            )

            check(
                "Unique registration number accepted",
                response.status_code == 200
                and get_data(response).get("registration_number")
                == new_registration,
            )

            # 6. Validation and security

            print("\n6. VALIDATION AND SECURITY")

            invalid_updates = [
                (
                    "Negative capacity rejected",
                    {"daily_capacity_meals": -100},
                ),
                (
                    "Negative beneficiary count rejected",
                    {"current_beneficiaries": -10},
                ),
                (
                    "Fractional meal capacity rejected",
                    {"daily_capacity_meals": 12.5},
                ),
                (
                    "Invalid food category rejected",
                    {"accepted_food_categories": ["invalid"]},
                ),
                (
                    "Duplicate food categories rejected",
                    {
                        "accepted_food_categories": [
                            "vegetarian",
                            "vegetarian",
                        ]
                    },
                ),
                (
                    "Empty organization name rejected",
                    {"organization_name": "  "},
                ),
                (
                    "Empty NGO type rejected",
                    {"ngo_type": " "},
                ),
                (
                    "Self-verification rejected",
                    {"is_verified": True},
                ),
                (
                    "Active status modification rejected",
                    {"is_active": False},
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
            ]

            for name, payload in invalid_updates:

                response = client.patch(
                    NGO_URL,
                    headers=headers,
                    json=payload,
                )

                check(name, response.status_code == 422)

            response = client.get(NGO_URL)

            check(
                "Unauthenticated access rejected",
                response.status_code == 401,
            )

            # 7. Role-based access control

            print("\n7. ROLE-BASED ACCESS CONTROL")

            accounts = {
                "DONOR": "test.donor@example.com",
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
                    NGO_URL,
                    headers=other_headers,
                )

                check(
                    f"{role} NGO retrieval rejected",
                    response.status_code == 403,
                )

                response = client.patch(
                    NGO_URL,
                    headers=other_headers,
                    json={"daily_capacity_meals": 100},
                )

                check(
                    f"{role} NGO update rejected",
                    response.status_code == 403,
                )

            # 8. Address integration and ownership

            print("\n8. ADDRESS INTEGRATION")

            response = client.get(
                NGO_URL,
                headers=get_headers(demo_ngo),
            )

            data = get_data(response)
            address = data.get("address")

            check(
                "Existing NGO address included",
                response.status_code == 200
                and isinstance(address, dict)
                and bool(address.get("id")),
            )

            check(
                "NGO profiles remain isolated",
                response.status_code == 200
                and data.get("user_id") == str(demo_ngo.id)
                and data.get("user_id") != str(user.id),
            )

        finally:

            # 9. Cleanup

            print("\n9. CLEANUP")

            db.session.rollback()

            user = find_user(EMAIL)

            if user is not None:

                profile = db.session.scalar(
                    select(NGOProfile).where(
                        NGOProfile.user_id == user.id
                    )
                )

                if profile is not None:
                    db.session.delete(profile)
                    db.session.flush()

                db.session.delete(user)
                db.session.commit()

            check(
                "Temporary NGO removed",
                find_user(EMAIL) is None,
            )

    print("\n" + "=" * 50)
    print("NGO MANAGEMENT VERIFICATION")
    print("=" * 50)

    print(f"Passed: {passed}")
    print(f"Failed: {failed}")
    print(f"Total:  {passed + failed}")

    if failed == 0 and passed == 44:
        print("STATUS: NGO_MANAGEMENT_VERIFIED")
    else:
        print("STATUS: NGO_MANAGEMENT_VERIFICATION_FAILED")
        raise SystemExit(1)


if __name__ == "__main__":
    main()