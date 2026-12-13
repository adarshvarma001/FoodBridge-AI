"""Functional verification of FoodBridge AI donation creation."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from flask_jwt_extended import create_access_token
from sqlalchemy import func, select

from app import create_app
from app.extensions import db
from app.models import (
    Address,
    City,
    Donation,
    DonationItem,
    DonorProfile,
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
DONATION_URL = f"{BASE_URL}/donations"

EMAIL = f"verify-donation-{uuid4().hex}@example.com"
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


def donation_count(donor_id):
    return db.session.scalar(
        select(func.count(Donation.id)).where(
            Donation.donor_id == donor_id
        )
    )


def build_payload():
    now = datetime.now(UTC)

    return {
        "pickup_deadline": (
            now + timedelta(hours=2)
        ).isoformat(),
        "notes": "Verification donation",
        "items": [
            {
                "food_type": "rice_based",
                "food_category": "vegetarian",
                "quantity_kg": 15.0,
                "meal_count": 50,
                "prepared_at": (
                    now - timedelta(hours=1)
                ).isoformat(),
                "usable_until": (
                    now + timedelta(hours=5)
                ).isoformat(),
                "storage_condition": "insulated",
                "packaging_type": "covered_container",
            },
            {
                "food_type": "bread_bakery",
                "food_category": "bakery",
                "quantity_kg": 5.0,
                "meal_count": 25,
                "prepared_at": (
                    now - timedelta(hours=2)
                ).isoformat(),
                "usable_until": (
                    now + timedelta(hours=8)
                ).isoformat(),
                "storage_condition": "ambient",
                "packaging_type": "sealed",
            },
        ],
    }


def main():

    with app.app_context():

        client = app.test_client()

        donor_id = None
        address_id = None

        try:

            # 1. Account setup

            print("\n1. ACCOUNT SETUP")

            response = client.post(
                f"{BASE_URL}/auth/register",
                json={
                    "full_name": "Donation Verification Donor",
                    "email": EMAIL,
                    "password": PASSWORD,
                    "role": "DONOR",
                    "donor_type": "restaurant",
                    "organization_name": "Verification Restaurant",
                },
            )

            check(
                "Temporary donor created",
                response.status_code == 201,
            )

            if response.status_code != 201:
                raise RuntimeError(response.get_json())

            user = find_user(EMAIL)

            donor = db.session.scalar(
                select(DonorProfile).where(
                    DonorProfile.user_id == user.id
                )
            )

            donor_id = donor.id
            headers = get_headers(user)

            admin = find_user("admin@foodbridge.example")

            if admin is None:
                raise RuntimeError("Demo administrator not found.")

            admin_headers = get_headers(admin)

            payload = build_payload()

            # 2. Donor eligibility

            print("\n2. DONOR ELIGIBILITY")

            response = client.post(
                DONATION_URL,
                headers=headers,
                json=payload,
            )

            check(
                "Unverified donor rejected",
                response.status_code == 403,
            )

            response = client.patch(
                f"{BASE_URL}/admin/profiles/{user.id}/verify",
                headers=admin_headers,
                json={"is_verified": True},
            )

            check(
                "Donor without address cannot be verified",
                response.status_code == 409,
            )

            city = db.session.scalar(
                select(City).where(
                    City.name == "Hyderabad"
                )
            )

            if city is None:
                raise RuntimeError("Hyderabad city not found.")

            response = client.post(
                f"{BASE_URL}/locations/addresses",
                headers=headers,
                json={
                    "city_id": str(city.id),
                    "address_line": "Verification Pickup Address",
                    "postal_code": "500081",
                    "latitude": 17.4483,
                    "longitude": 78.3915,
                },
            )

            check(
                "Donor pickup address configured",
                response.status_code == 201,
            )

            db.session.refresh(donor)
            address_id = donor.address_id

            response = client.patch(
                f"{BASE_URL}/admin/profiles/{user.id}/verify",
                headers=admin_headers,
                json={"is_verified": True},
            )

            check(
                "Donor verified by administrator",
                response.status_code == 200
                and get_data(response).get("is_verified") is True,
            )

            # 3. Multiple item donation

            print("\n3. MULTIPLE ITEM DONATION")

            response = client.post(
                DONATION_URL,
                headers=headers,
                json=payload,
            )

            data = get_data(response)

            check(
                "Donation created successfully",
                response.status_code == 201,
            )

            if response.status_code != 201:
                raise RuntimeError(response.get_json())

            check(
                "Donation ID generated",
                bool(data.get("id")),
            )

            check(
                "Correct donor assigned",
                data.get("donor_id") == str(donor_id),
            )

            check(
                "Correct pickup address assigned",
                data.get("pickup_address_id") == str(address_id),
            )

            check(
                "Pickup address included",
                data.get("pickup_address") is not None,
            )

            check(
                "Initial status is CREATED",
                data.get("status") == "CREATED",
            )

            check(
                "Both food items included",
                len(data.get("items", [])) == 2,
            )

            check(
                "Total item count correct",
                data.get("total_items") == 2,
            )

            check(
                "Total weight correct",
                data.get("total_quantity_kg") == 20.0,
            )

            check(
                "Total meal count correct",
                data.get("total_meals") == 75,
            )

            check(
                "Donation notes included",
                data.get("notes") == payload["notes"],
            )

            check(
                "Food item IDs generated",
                all(
                    item.get("id")
                    for item in data.get("items", [])
                ),
            )

            check(
                "Food items reference correct donation",
                all(
                    item.get("donation_id") == data["id"]
                    for item in data.get("items", [])
                ),
            )

            # 4. Database persistence

            print("\n4. DATABASE PERSISTENCE")

            stored = db.session.scalar(
                select(Donation).where(
                    Donation.donor_id == donor_id
                )
            )

            check(
                "Donation persisted in PostgreSQL",
                stored is not None,
            )

            check(
                "Donation items persisted",
                stored is not None
                and len(stored.items) == 2,
            )

            check(
                "Database donation status correct",
                stored is not None
                and stored.status == "CREATED",
            )

            check(
                "Database total meals correct",
                stored is not None
                and sum(
                    item.meal_count
                    for item in stored.items
                ) == 75,
            )

            # 5. Single item donation

            print("\n5. SINGLE ITEM DONATION")

            single = build_payload()
            single["items"] = single["items"][:1]
            single.pop("notes")

            response = client.post(
                DONATION_URL,
                headers=headers,
                json=single,
            )

            data = get_data(response)

            check(
                "Single item donation created",
                response.status_code == 201,
            )

            check(
                "Single item count correct",
                data.get("total_items") == 1,
            )

            check(
                "Optional notes handled",
                data.get("notes") is None,
            )

            check(
                "Both donations persisted",
                donation_count(donor_id) == 2,
            )

            # 6. Input validation

            print("\n6. INPUT VALIDATION")

            baseline = donation_count(donor_id)

            def reject(name, invalid_payload):
                response = client.post(
                    DONATION_URL,
                    headers=headers,
                    json=invalid_payload,
                )

                check(
                    name,
                    response.status_code == 422,
                )

            invalid = build_payload()
            invalid["items"] = []
            reject("Empty item list rejected", invalid)

            invalid = build_payload()
            invalid["items"] = [
                deepcopy(invalid["items"][0])
                for _ in range(51)
            ]
            reject("Excessive item count rejected", invalid)

            item_cases = [
                (
                    "Zero quantity rejected",
                    "quantity_kg",
                    0,
                ),
                (
                    "Negative quantity rejected",
                    "quantity_kg",
                    -5,
                ),
                (
                    "Excessive quantity rejected",
                    "quantity_kg",
                    100000000,
                ),
                (
                    "Zero meal count rejected",
                    "meal_count",
                    0,
                ),
                (
                    "Negative meal count rejected",
                    "meal_count",
                    -10,
                ),
                (
                    "Fractional meal count rejected",
                    "meal_count",
                    10.5,
                ),
                (
                    "Invalid food type rejected",
                    "food_type",
                    "unknown_food",
                ),
                (
                    "Invalid food category rejected",
                    "food_category",
                    "unknown_category",
                ),
                (
                    "Invalid storage condition rejected",
                    "storage_condition",
                    "unknown_storage",
                ),
                (
                    "Invalid packaging type rejected",
                    "packaging_type",
                    "unknown_packaging",
                ),
            ]

            for name, field, value in item_cases:

                invalid = build_payload()
                invalid["items"][0][field] = value

                reject(name, invalid)

            invalid = build_payload()
            invalid["items"][0].pop("food_type")
            reject("Missing food type rejected", invalid)

            invalid = build_payload()
            invalid["notes"] = "x" * 1001
            reject("Excessive notes rejected", invalid)

            invalid = build_payload()
            invalid.pop("pickup_deadline")
            reject("Missing pickup deadline rejected", invalid)

            # 7. Timestamp validation

            print("\n7. TIMESTAMP VALIDATION")

            now = datetime.now(UTC)

            invalid = build_payload()
            invalid["pickup_deadline"] = (
                now - timedelta(hours=1)
            ).isoformat()

            reject("Past pickup deadline rejected", invalid)

            invalid = build_payload()
            invalid["items"][0]["prepared_at"] = (
                now + timedelta(hours=1)
            ).isoformat()

            reject("Future preparation rejected", invalid)

            invalid = build_payload()
            invalid["items"][0]["prepared_at"] = (
                now - timedelta(hours=4)
            ).isoformat()
            invalid["items"][0]["usable_until"] = (
                now - timedelta(hours=1)
            ).isoformat()

            reject("Expired food rejected", invalid)

            invalid = build_payload()
            invalid["items"][0]["usable_until"] = (
                now - timedelta(hours=3)
            ).isoformat()

            reject("Expiry before preparation rejected", invalid)

            invalid = build_payload()
            invalid["items"][0]["usable_until"] = (
                now + timedelta(hours=1)
            ).isoformat()

            reject("Expiry before pickup rejected", invalid)

            invalid = build_payload()
            invalid["items"][0]["usable_until"] = (
                invalid["pickup_deadline"]
            )

            reject("Expiry equal to pickup rejected", invalid)

            invalid = build_payload()
            invalid["pickup_deadline"] = (
                now.replace(tzinfo=None)
                + timedelta(hours=2)
            ).isoformat()

            reject("Timezone-free timestamp rejected", invalid)

            # 8. Protected fields

            print("\n8. PROTECTED FIELDS")

            protected_fields = [
                ("donor_id", str(uuid4())),
                ("pickup_address_id", str(uuid4())),
                ("status", "COMPLETED"),
                ("is_verified", True),
                ("id", str(uuid4())),
            ]

            for field, value in protected_fields:

                invalid = build_payload()
                invalid[field] = value

                reject(
                    f"Client-supplied {field} rejected",
                    invalid,
                )

            invalid = build_payload()
            invalid["items"][0]["donation_id"] = str(uuid4())

            reject("Client-supplied item donation ID rejected", invalid)

            # 9. Role-based access control

            print("\n9. ROLE-BASED ACCESS CONTROL")

            demo_accounts = {
                "NGO": "ngo@foodbridge.example",
                "VOLUNTEER": "volunteer@foodbridge.example",
                "ADMIN": "admin@foodbridge.example",
            }

            for role, email in demo_accounts.items():

                account = find_user(email)

                if account is None:
                    raise RuntimeError(
                        f"Demo {role} account not found."
                    )

                response = client.post(
                    DONATION_URL,
                    headers=get_headers(account),
                    json=build_payload(),
                )

                check(
                    f"{role} donation creation rejected",
                    response.status_code == 403,
                )

            response = client.post(
                DONATION_URL,
                json=build_payload(),
            )

            check(
                "Unauthenticated donation rejected",
                response.status_code == 401,
            )

            # 10. Transaction integrity

            print("\n10. TRANSACTION INTEGRITY")

            invalid = build_payload()
            invalid["items"][1]["quantity_kg"] = -10

            reject(
                "Donation containing invalid second item rejected",
                invalid,
            )

            check(
                "Rejected requests created no donations",
                donation_count(donor_id) == baseline,
            )

            item_count = db.session.scalar(
                select(func.count(DonationItem.id))
                .join(
                    Donation,
                    DonationItem.donation_id == Donation.id,
                )
                .where(Donation.donor_id == donor_id)
            )

            check(
                "Rejected requests created no additional items",
                item_count == 3,
            )

        finally:

            # 11. Cleanup

            print("\n11. CLEANUP")

            db.session.rollback()

            user = find_user(EMAIL)

            if user is not None:

                donor = db.session.scalar(
                    select(DonorProfile).where(
                        DonorProfile.user_id == user.id
                    )
                )

                if donor is not None:

                    donor_id = donor.id

                    if donor.address_id is not None:
                        address_id = donor.address_id

                    donations = db.session.scalars(
                        select(Donation).where(
                            Donation.donor_id == donor_id
                        )
                    ).all()

                    for donation in donations:
                        db.session.delete(donation)

                    db.session.flush()

                    db.session.delete(donor)
                    db.session.flush()

                db.session.delete(user)
                db.session.flush()

            if address_id is not None:

                address = db.session.get(
                    Address,
                    address_id,
                )

                if address is not None:
                    db.session.delete(address)

            db.session.commit()

            check(
                "Temporary donations removed",
                donor_id is None
                or donation_count(donor_id) == 0,
            )

            check(
                "Temporary donor removed",
                find_user(EMAIL) is None,
            )

            check(
                "Temporary address removed",
                address_id is None
                or db.session.get(Address, address_id) is None,
            )

    print("\n" + "=" * 50)
    print("DONATION CREATION VERIFICATION")
    print("=" * 50)

    print(f"Passed: {passed}")
    print(f"Failed: {failed}")
    print(f"Total:  {passed + failed}")

    if failed == 0 and passed == 64:
        print("STATUS: DONATION_CREATION_VERIFIED")
    else:
        print("STATUS: DONATION_CREATION_VERIFICATION_FAILED")
        raise SystemExit(1)


if __name__ == "__main__":
    main()