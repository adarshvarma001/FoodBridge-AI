"""Verify FoodBridge AI user management APIs."""

from uuid import uuid4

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

EMAIL = f"verify-user-{uuid4().hex}@example.com"
OLD_PASSWORD = "TestPassword123!"
NEW_PASSWORD = "UpdatedPassword456!"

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


def main():

    with app.app_context():

        client = app.test_client()

        try:
            # 1. Create temporary account

            print("\n1. ACCOUNT SETUP")

            response = client.post(
                f"{BASE_URL}/auth/register",
                json={
                    "full_name": "Verification User",
                    "email": EMAIL,
                    "password": OLD_PASSWORD,
                    "role": "DONOR",
                    "donor_type": "individual",
                },
            )

            check(
                "Temporary account created",
                response.status_code == 201,
            )

            if response.status_code != 201:
                raise RuntimeError("Account setup failed.")

            response = client.post(
                f"{BASE_URL}/auth/login",
                json={
                    "email": EMAIL,
                    "password": OLD_PASSWORD,
                },
            )

            check(
                "Temporary account login",
                response.status_code == 200,
            )

            if response.status_code != 200:
                raise RuntimeError("Login failed.")

            token = response.get_json()["data"]["access_token"]

            headers = {
                "Authorization": f"Bearer {token}"
            }

            # 2. Personal information updates

            print("\n2. PROFILE UPDATE")

            response = client.patch(
                f"{BASE_URL}/users/me",
                headers=headers,
                json={
                    "full_name": "Updated Verification User",
                    "phone": "9876543210",
                },
            )

            data = (response.get_json() or {}).get("data") or {}

            check(
                "Profile updated successfully",
                response.status_code == 200,
            )

            check(
                "Full name updated",
                data.get("full_name") == "Updated Verification User",
            )

            check(
                "Phone number updated",
                data.get("phone") == "9876543210",
            )

            response = client.get(
                f"{BASE_URL}/auth/me",
                headers=headers,
            )

            data = (response.get_json() or {}).get("data") or {}

            check(
                "Updated information persisted",
                response.status_code == 200
                and data.get("full_name") == "Updated Verification User"
                and data.get("phone") == "9876543210",
            )

            # 3. Security and validation

            print("\n3. PROFILE SECURITY")

            invalid_updates = [
                ("Role modification rejected", {"role": "ADMIN"}),
                ("Email modification rejected", {"email": "new@example.com"}),
                ("Account status modification rejected", {"is_active": False}),
                ("Empty update rejected", {}),
                ("Invalid name rejected", {"full_name": " "}),
            ]

            for name, payload in invalid_updates:

                response = client.patch(
                    f"{BASE_URL}/users/me",
                    headers=headers,
                    json=payload,
                )

                check(name, response.status_code == 422)

            response = client.patch(
                f"{BASE_URL}/users/me",
                json={"full_name": "Unauthorized Update"},
            )

            check(
                "Unauthenticated update rejected",
                response.status_code == 401,
            )

            # 4. Password validation

            print("\n4. PASSWORD VALIDATION")

            response = client.post(
                f"{BASE_URL}/users/change-password",
                headers=headers,
                json={
                    "current_password": "WrongPassword!",
                    "new_password": NEW_PASSWORD,
                    "confirm_password": NEW_PASSWORD,
                },
            )

            check(
                "Incorrect current password rejected",
                response.status_code == 401,
            )

            response = client.post(
                f"{BASE_URL}/users/change-password",
                headers=headers,
                json={
                    "current_password": OLD_PASSWORD,
                    "new_password": NEW_PASSWORD,
                    "confirm_password": "DifferentPassword!",
                },
            )

            check(
                "Password mismatch rejected",
                response.status_code == 422,
            )

            response = client.post(
                f"{BASE_URL}/users/change-password",
                headers=headers,
                json={
                    "current_password": OLD_PASSWORD,
                    "new_password": OLD_PASSWORD,
                    "confirm_password": OLD_PASSWORD,
                },
            )

            check(
                "Current password reuse rejected",
                response.status_code == 422,
            )

            # 5. Password change

            print("\n5. PASSWORD CHANGE")

            response = client.post(
                f"{BASE_URL}/users/change-password",
                headers=headers,
                json={
                    "current_password": OLD_PASSWORD,
                    "new_password": NEW_PASSWORD,
                    "confirm_password": NEW_PASSWORD,
                },
            )

            check(
                "Password changed successfully",
                response.status_code == 200,
            )

            response = client.post(
                f"{BASE_URL}/auth/login",
                json={
                    "email": EMAIL,
                    "password": OLD_PASSWORD,
                },
            )

            check(
                "Old password rejected",
                response.status_code == 401,
            )

            response = client.post(
                f"{BASE_URL}/auth/login",
                json={
                    "email": EMAIL,
                    "password": NEW_PASSWORD,
                },
            )

            check(
                "New password accepted",
                response.status_code == 200,
            )

        finally:

            # Remove temporary verification account

            print("\n6. CLEANUP")

            db.session.rollback()

            user = db.session.scalar(
                select(User).where(User.email == EMAIL)
            )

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

            remaining_user = db.session.scalar(
                select(User).where(User.email == EMAIL)
            )

            check(
                "Temporary account removed",
                remaining_user is None,
            )

    print("\n" + "=" * 50)
    print("USER MANAGEMENT VERIFICATION")
    print("=" * 50)

    print(f"Passed: {passed}")
    print(f"Failed: {failed}")
    print(f"Total:  {passed + failed}")

    if failed == 0 and passed == 19:
        print("STATUS: USER_MANAGEMENT_VERIFIED")
    else:
        print("STATUS: USER_MANAGEMENT_VERIFICATION_FAILED")
        raise SystemExit(1)


if __name__ == "__main__":
    main()