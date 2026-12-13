"""Final authentication verification for FoodBridge AI."""

from datetime import timedelta
from uuid import uuid4

from flask_jwt_extended import (
    create_access_token,
    create_refresh_token,
)
from sqlalchemy import select

from app import create_app
from app.extensions import db
from app.models import User

app = create_app(
    config_overrides={
        "LOG_LEVEL": "WARNING",
        "RATELIMIT_ENABLED": False,
    },
    environment="development",
)

BASE_URL = "/api/v1/auth"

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


def headers(token):
    return {"Authorization": f"Bearer {token}"}


def main():

    with app.app_context():

        client = app.test_client()

        # -------------------------------------
        # 1. Registration rejection tests
        # -------------------------------------

        print("\n1. REGISTRATION VALIDATION")

        donor_payload = {
            "full_name": "Test Donor",
            "email": "test.donor@example.com",
            "password": "TestPassword123!",
            "role": "DONOR",
            "donor_type": "individual",
        }

        response = client.post(
            f"{BASE_URL}/register",
            json=donor_payload,
        )

        check(
            "Duplicate email rejected",
            response.status_code == 409,
        )

        admin_payload = {
            "full_name": "Unauthorized Admin",
            "email": f"admin-{uuid4().hex}@example.com",
            "password": "TestPassword123!",
            "role": "ADMIN",
        }

        response = client.post(
            f"{BASE_URL}/register",
            json=admin_payload,
        )

        check(
            "Public admin registration rejected",
            response.status_code == 422,
        )

        response = client.post(
            f"{BASE_URL}/register",
            json={
                "email": "invalid-email",
                "password": "123",
            },
        )

        check(
            "Invalid registration data rejected",
            response.status_code == 422,
        )

        # -------------------------------------
        # 2. Login verification
        # -------------------------------------

        print("\n2. LOGIN VERIFICATION")

        accounts = {
            "DONOR": "test.donor@example.com",
            "NGO": "test.ngo@example.com",
            "VOLUNTEER": "test.volunteer@example.com",
        }

        for role, email in accounts.items():

            response = client.post(
                f"{BASE_URL}/login",
                json={
                    "email": email,
                    "password": "TestPassword123!",
                },
            )

            data = (response.get_json() or {}).get("data") or {}

            check(
                f"{role} login",
                response.status_code == 200
                and data.get("user", {}).get("role") == role,
            )

            check(
                f"{role} access token generated",
                bool(data.get("access_token")),
            )

            check(
                f"{role} refresh token generated",
                bool(data.get("refresh_token")),
            )

        # -------------------------------------
        # 3. Prepare JWT test tokens
        # -------------------------------------

        user = db.session.scalar(
            select(User).where(
                User.email == "test.donor@example.com"
            )
        )

        if user is None:
            raise RuntimeError("Test donor account not found.")

        identity = str(user.id)

        access_token = create_access_token(
            identity=identity,
            additional_claims={"role": user.role},
        )

        refresh_token = create_refresh_token(
            identity=identity,
        )

        expired_token = create_access_token(
            identity=identity,
            expires_delta=timedelta(seconds=-60),
        )

        # -------------------------------------
        # 4. JWT security validation
        # -------------------------------------

        print("\n3. JWT SECURITY VALIDATION")

        response = client.get(f"{BASE_URL}/me")

        check(
            "Missing token rejected",
            response.status_code == 401,
        )

        response = client.get(
            f"{BASE_URL}/me",
            headers=headers("invalid.jwt.token"),
        )

        check(
            "Invalid token rejected",
            response.status_code == 401,
        )

        response = client.get(
            f"{BASE_URL}/me",
            headers=headers(expired_token),
        )

        check(
            "Expired token rejected",
            response.status_code == 401,
        )

        response = client.get(
            f"{BASE_URL}/me",
            headers=headers(refresh_token),
        )

        check(
            "Refresh token rejected by access endpoint",
            response.status_code == 401,
        )

        response = client.post(
            f"{BASE_URL}/refresh",
            headers=headers(access_token),
        )

        check(
            "Access token rejected by refresh endpoint",
            response.status_code == 401,
        )

        # -------------------------------------
        # 5. Valid authentication requests
        # -------------------------------------

        print("\n4. VALID AUTHENTICATION REQUESTS")

        response = client.get(
            f"{BASE_URL}/me",
            headers=headers(access_token),
        )

        data = (response.get_json() or {}).get("data") or {}

        check(
            "Current user retrieved",
            response.status_code == 200
            and data.get("id") == identity,
        )

        check(
            "Password hash not exposed",
            response.status_code == 200
            and "password_hash" not in data,
        )

        response = client.post(
            f"{BASE_URL}/refresh",
            headers=headers(refresh_token),
        )

        data = (response.get_json() or {}).get("data") or {}
        new_token = data.get("access_token")

        check(
            "Access token refreshed",
            response.status_code == 200
            and bool(new_token)
            and new_token != access_token,
        )

        response = client.get(
            f"{BASE_URL}/me",
            headers=headers(new_token),
        )

        check(
            "Refreshed token accepted",
            response.status_code == 200,
        )

        # -------------------------------------
        # 6. Nonexistent JWT identity
        # -------------------------------------

        print("\n5. USER IDENTITY VALIDATION")

        unknown_user_token = create_access_token(
            identity=str(uuid4()),
        )

        response = client.get(
            f"{BASE_URL}/me",
            headers=headers(unknown_user_token),
        )

        check(
            "Nonexistent user identity rejected",
            response.status_code == 401,
        )

        invalid_identity_token = create_access_token(
            identity="invalid-uuid",
        )

        response = client.get(
            f"{BASE_URL}/me",
            headers=headers(invalid_identity_token),
        )

        check(
            "Invalid UUID identity rejected",
            response.status_code == 401,
        )

    # -------------------------------------
    # Final summary
    # -------------------------------------

    print("\n" + "=" * 50)
    print("AUTHENTICATION VERIFICATION SUMMARY")
    print("=" * 50)

    print(f"Passed: {passed}")
    print(f"Failed: {failed}")
    print(f"Total:  {passed + failed}")

    if failed == 0 and passed == 23:
        print("STATUS: AUTHENTICATION_VERIFIED")
    else:
        print("STATUS: AUTHENTICATION_VERIFICATION_FAILED")
        raise SystemExit(1)


if __name__ == "__main__":
    main()