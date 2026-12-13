"""Verify FoodBridge AI role-based access control."""

from flask import g
from flask_jwt_extended import create_access_token
from sqlalchemy import select

from app import create_app
from app.extensions import db
from app.models import User, UserRole
from app.modules.auth.decorators import (
    authenticated_required,
    roles_required,
)

app = create_app(environment="development")


@app.get("/verify/authenticated")
@authenticated_required
def authenticated_endpoint():
    return {"role": g.current_user.role}


@app.get("/verify/donor")
@roles_required(UserRole.DONOR)
def donor_endpoint():
    return {"role": g.current_user.role}


@app.get("/verify/ngo")
@roles_required(UserRole.NGO)
def ngo_endpoint():
    return {"role": g.current_user.role}


@app.get("/verify/volunteer")
@roles_required(UserRole.VOLUNTEER)
def volunteer_endpoint():
    return {"role": g.current_user.role}


@app.get("/verify/admin")
@roles_required(UserRole.ADMIN)
def admin_endpoint():
    return {"role": g.current_user.role}


def main():
    passed = 0
    failed = 0

    accounts = {
        "DONOR": "test.donor@example.com",
        "NGO": "test.ngo@example.com",
        "VOLUNTEER": "test.volunteer@example.com",
        "ADMIN": "admin@foodbridge.example",
    }

    endpoints = {
        "DONOR": "/verify/donor",
        "NGO": "/verify/ngo",
        "VOLUNTEER": "/verify/volunteer",
        "ADMIN": "/verify/admin",
    }

    with app.app_context():
        client = app.test_client()

        for role, email in accounts.items():

            user = db.session.scalar(
                select(User).where(User.email == email)
            )

            if user is None or user.role != role:
                print(f"[FAIL] Invalid account: {email}")
                failed += 1
                continue

            token = create_access_token(
                identity=str(user.id),
                additional_claims={"role": user.role},
            )

            headers = {
                "Authorization": f"Bearer {token}"
            }

            print(f"\nTesting role: {role}")

            for required_role, endpoint in endpoints.items():

                expected = 200 if role == required_role else 403

                response = client.get(
                    endpoint,
                    headers=headers,
                )

                if response.status_code == expected:
                    passed += 1
                    print(
                        f"[PASS] {role} -> {required_role}: "
                        f"{response.status_code}"
                    )
                else:
                    failed += 1
                    print(
                        f"[FAIL] {role} -> {required_role}: "
                        f"Expected {expected}, "
                        f"received {response.status_code}"
                    )

            response = client.get(
                "/verify/authenticated",
                headers=headers,
            )

            if response.status_code == 200:
                passed += 1
                print("[PASS] Authenticated access: 200")
            else:
                failed += 1
                print("[FAIL] Authenticated access")

        print("\nTesting unauthenticated access")

        response = client.get("/verify/admin")

        if response.status_code == 401:
            passed += 1
            print("[PASS] Missing token rejected: 401")
        else:
            failed += 1
            print("[FAIL] Missing token validation")

    print("\n" + "=" * 45)
    print("RBAC VERIFICATION SUMMARY")
    print("=" * 45)
    print(f"Passed: {passed}")
    print(f"Failed: {failed}")
    print(f"Total:  {passed + failed}")

    if failed == 0 and passed == 21:
        print("STATUS: RBAC_VERIFIED")
    else:
        print("STATUS: RBAC_VERIFICATION_FAILED")
        raise SystemExit(1)


if __name__ == "__main__":
    main()