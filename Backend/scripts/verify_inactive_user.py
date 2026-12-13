"""Verify inactive account authentication restrictions."""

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


def main():
    passed = 0

    with app.app_context():

        user = db.session.scalar(
            select(User).where(
                User.email == "test.donor@example.com"
            )
        )

        if user is None:
            raise RuntimeError("Test donor not found.")

        if not user.is_active:
            raise RuntimeError("Test donor is already inactive.")

        identity = str(user.id)

        access_token = create_access_token(
            identity=identity,
            additional_claims={"role": user.role},
        )

        refresh_token = create_refresh_token(
            identity=identity,
        )

        client = app.test_client()

        try:
            user.is_active = False
            db.session.flush()

            response = client.post(
                "/api/v1/auth/login",
                json={
                    "email": "test.donor@example.com",
                    "password": "TestPassword123!",
                },
            )

            if response.status_code == 403:
                passed += 1
                print("[PASS] Inactive user login rejected")
            else:
                print("[FAIL] Inactive user login")

            response = client.get(
                "/api/v1/auth/me",
                headers={
                    "Authorization": f"Bearer {access_token}"
                },
            )

            if response.status_code == 403:
                passed += 1
                print("[PASS] Inactive user access rejected")
            else:
                print("[FAIL] Inactive user access")

            response = client.post(
                "/api/v1/auth/refresh",
                headers={
                    "Authorization": f"Bearer {refresh_token}"
                },
            )

            if response.status_code == 403:
                passed += 1
                print("[PASS] Inactive user refresh rejected")
            else:
                print("[FAIL] Inactive user refresh")

        finally:
            db.session.rollback()

        restored_user = db.session.get(User, user.id)

        if restored_user is not None and restored_user.is_active:
            passed += 1
            print("[PASS] Original account status preserved")
        else:
            print("[FAIL] Account status verification")

    print("\n" + "=" * 45)
    print("INACTIVE ACCOUNT VERIFICATION")
    print("=" * 45)
    print(f"Passed: {passed}/4")

    if passed == 4:
        print("STATUS: INACTIVE_ACCOUNT_VERIFIED")
    else:
        raise SystemExit(1)


if __name__ == "__main__":
    main()