"""Functional verification of donation updates and cancellation."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import select

from app.extensions import db
from app.models import (
    Address,
    Donation,
    DonationItem,
    DonationStatus,
    DonorProfile,
)
from scripts.verify_donation_creation import (
    app,
    build_payload,
    find_user,
    get_data,
    get_headers,
)
from scripts.verify_donation_retrieval import (
    create_donor,
    create_test_donation,
    temporary_addresses,
    temporary_emails,
)

BASE_URL = "/api/v1"
DONATION_URL = f"{BASE_URL}/donations"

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


def get_record(donation_id):

    return db.session.get(
        Donation,
        UUID(str(donation_id)),
    )


def set_status(donation_id, status):

    record = get_record(donation_id)
    record.status = status

    db.session.commit()


def main():

    with app.app_context():

        client = app.test_client()

        temporary_emails.clear()
        temporary_addresses.clear()

        donation_ids = []

        try:

            # 1. Account setup

            print("\n1. ACCOUNT SETUP")

            admin = find_user("admin@foodbridge.example")
            admin_headers = get_headers(admin)

            user_a, donor_a, headers_a = create_donor(
                client,
                "Modification Donor A",
                admin_headers,
            )

            _user_b, donor_b, headers_b = create_donor(
                client,
                "Modification Donor B",
                admin_headers,
            )

            check(
                "Temporary donors created",
                donor_a.id != donor_b.id,
            )

            donation = create_test_donation(
                client,
                headers_a,
                "Original pickup instructions",
            )

            donation_id = donation["id"]
            donation_ids.append(donation_id)

            url = f"{DONATION_URL}/{donation_id}"
            cancel_url = f"{url}/cancel"

            original_item_ids = {
                item["id"]
                for item in donation["items"]
            }

            check(
                "Temporary donation created",
                donation["status"] == "CREATED",
            )

            # 2. Partial updates

            print("\n2. PARTIAL UPDATES")

            response = client.patch(
                url,
                headers=headers_a,
                json={
                    "notes": "Updated pickup instructions"
                },
            )

            data = get_data(response)

            check(
                "Notes update successful",
                response.status_code == 200,
            )

            check(
                "Updated notes returned",
                data.get("notes")
                == "Updated pickup instructions",
            )

            check(
                "Donation ID preserved",
                data.get("id") == donation_id,
            )

            check(
                "Donation status preserved",
                data.get("status") == "CREATED",
            )

            check(
                "Existing food items preserved",
                {
                    item["id"]
                    for item in data.get("items", [])
                }
                == original_item_ids,
            )

            check(
                "Existing quantity preserved",
                data.get("total_quantity_kg") == 20.0,
            )

            check(
                "Existing meal count preserved",
                data.get("total_meals") == 75,
            )

            new_deadline = (
                datetime.now(UTC)
                + timedelta(hours=3)
            )

            response = client.patch(
                url,
                headers=headers_a,
                json={
                    "pickup_deadline": new_deadline.isoformat()
                },
            )

            data = get_data(response)

            check(
                "Pickup deadline update successful",
                response.status_code == 200,
            )

            check(
                "Updated pickup deadline correct",
                response.status_code == 200
                and datetime.fromisoformat(
                    data["pickup_deadline"]
                ) == new_deadline,
            )

            response = client.patch(
                url,
                headers=headers_a,
                json={"notes": None},
            )

            check(
                "Optional notes can be cleared",
                response.status_code == 200
                and get_data(response).get("notes") is None,
            )

            # 3. Food item replacement

            print("\n3. FOOD ITEM REPLACEMENT")

            replacement = build_payload()["items"][:1]

            replacement[0]["quantity_kg"] = 30.0
            replacement[0]["meal_count"] = 100

            response = client.patch(
                url,
                headers=headers_a,
                json={"items": replacement},
            )

            data = get_data(response)

            check(
                "Food item replacement successful",
                response.status_code == 200,
            )

            check(
                "Replacement item count correct",
                data.get("total_items") == 1,
            )

            check(
                "Replacement quantity correct",
                data.get("total_quantity_kg") == 30.0,
            )

            check(
                "Replacement meal count correct",
                data.get("total_meals") == 100,
            )

            check(
                "Replacement item receives new ID",
                len(data.get("items", [])) == 1
                and data["items"][0]["id"]
                not in original_item_ids,
            )

            check(
                "Old food items removed from database",
                all(
                    db.session.get(DonationItem, UUID(str(item_id)))
                    is None
                    for item_id in original_item_ids
                ),
            )

            # 4. Database persistence

            print("\n4. DATABASE PERSISTENCE")

            response = client.get(
                url,
                headers=headers_a,
            )

            data = get_data(response)

            check(
                "Updated donation retrieved",
                response.status_code == 200,
            )

            check(
                "Updated food quantity persisted",
                data.get("total_quantity_kg") == 30.0,
            )

            check(
                "Updated meal count persisted",
                data.get("total_meals") == 100,
            )

            check(
                "Updated item count persisted",
                data.get("total_items") == 1,
            )

            baseline = data

            # 5. Invalid update validation

            print("\n5. INVALID UPDATE VALIDATION")

            now = datetime.now(UTC)

            invalid_cases = [
                (
                    "Empty update",
                    {},
                ),
                (
                    "Protected donation ID",
                    {"id": str(uuid4())},
                ),
                (
                    "Protected donor ID",
                    {"donor_id": str(uuid4())},
                ),
                (
                    "Protected pickup address",
                    {"pickup_address_id": str(uuid4())},
                ),
                (
                    "Protected status",
                    {"status": "COMPLETED"},
                ),
                (
                    "Empty food item list",
                    {"items": []},
                ),
                (
                    "Excessive notes",
                    {"notes": "x" * 1001},
                ),
                (
                    "Past pickup deadline",
                    {
                        "pickup_deadline": (
                            now - timedelta(hours=1)
                        ).isoformat()
                    },
                ),
                (
                    "Pickup deadline after food expiry",
                    {
                        "pickup_deadline": (
                            now + timedelta(days=1)
                        ).isoformat()
                    },
                ),
                (
                    "Timezone-free deadline",
                    {
                        "pickup_deadline": (
                            now + timedelta(hours=1)
                        ).replace(tzinfo=None).isoformat()
                    },
                ),
            ]

            invalid_items = build_payload()["items"]
            invalid_items[0]["quantity_kg"] = -10

            invalid_cases.append(
                (
                    "Negative replacement quantity",
                    {"items": invalid_items},
                )
            )

            for name, payload in invalid_cases:

                response = client.patch(
                    url,
                    headers=headers_a,
                    json=payload,
                )

                check(
                    f"{name} rejected",
                    response.status_code == 422,
                )

            response = client.get(
                url,
                headers=headers_a,
            )

            check(
                "Rejected updates leave donation unchanged",
                response.status_code == 200
                and get_data(response) == baseline,
            )

            # 6. Ownership isolation

            print("\n6. OWNERSHIP ISOLATION")

            response = client.patch(
                url,
                headers=headers_b,
                json={"notes": "Unauthorized update"},
            )

            check(
                "Another donor cannot update donation",
                response.status_code == 404,
            )

            response = client.post(
                cancel_url,
                headers=headers_b,
            )

            check(
                "Another donor cannot cancel donation",
                response.status_code == 404,
            )

            unknown_url = f"{DONATION_URL}/{uuid4()}"

            response = client.patch(
                unknown_url,
                headers=headers_a,
                json={"notes": "Unknown donation"},
            )

            check(
                "Unknown donation update returns 404",
                response.status_code == 404,
            )

            response = client.post(
                f"{unknown_url}/cancel",
                headers=headers_a,
            )

            check(
                "Unknown donation cancellation returns 404",
                response.status_code == 404,
            )

            # 7. Update status restrictions

            print("\n7. UPDATE STATUS RESTRICTIONS")

            for status in DonationStatus:

                if status == DonationStatus.CREATED:
                    continue

                set_status(
                    donation_id,
                    status.value,
                )

                response = client.patch(
                    url,
                    headers=headers_a,
                    json={"notes": "Restricted update"},
                )

                check(
                    f"{status.value} update rejected",
                    response.status_code == 409,
                )

            set_status(donation_id, "CREATED")

            # 8. Expired donation restrictions

            print("\n8. EXPIRED DONATION RESTRICTIONS")

            record = get_record(donation_id)

            original_deadline = record.pickup_deadline

            record.pickup_deadline = (
                datetime.now(UTC)
                - timedelta(minutes=1)
            )

            db.session.commit()

            response = client.patch(
                url,
                headers=headers_a,
                json={"notes": "Expired donation update"},
            )

            check(
                "Passed pickup deadline prevents update",
                response.status_code == 409,
            )

            record = get_record(donation_id)
            record.pickup_deadline = original_deadline

            db.session.commit()

            # 9. Donor verification restrictions

            print("\n9. DONOR VERIFICATION RESTRICTIONS")

            response = client.patch(
                f"{BASE_URL}/admin/profiles/{user_a.id}/verify",
                headers=admin_headers,
                json={"is_verified": False},
            )

            check(
                "Donor verification revoked",
                response.status_code == 200,
            )

            response = client.patch(
                url,
                headers=headers_a,
                json={"notes": "Unverified donor update"},
            )

            check(
                "Unverified donor update rejected",
                response.status_code == 403,
            )

            response = client.post(
                cancel_url,
                headers=headers_a,
            )

            check(
                "Unverified donor can cancel own donation",
                response.status_code == 200
                and get_data(response).get("status")
                == "CANCELLED",
            )

            response = client.patch(
                f"{BASE_URL}/admin/profiles/{user_a.id}/verify",
                headers=admin_headers,
                json={"is_verified": True},
            )

            check(
                "Donor verification restored",
                response.status_code == 200,
            )

            # 10. Cancellation lifecycle restrictions

            print("\n10. CANCELLATION STATUS RESTRICTIONS")

            allowed_statuses = {
                "CREATED",
                "PRIORITIZED",
                "MATCHED",
                "CANCELLED",
            }

            for status in DonationStatus:

                set_status(
                    donation_id,
                    status.value,
                )

                response = client.post(
                    cancel_url,
                    headers=headers_a,
                )

                if status.value in allowed_statuses:

                    check(
                        f"{status.value} cancellation allowed",
                        response.status_code == 200
                        and get_data(response).get("status")
                        == "CANCELLED",
                    )

                else:

                    check(
                        f"{status.value} cancellation rejected",
                        response.status_code == 409,
                    )

            # 11. Cancellation persistence

            print("\n11. CANCELLATION PERSISTENCE")

            set_status(donation_id, "CREATED")

            response = client.post(
                cancel_url,
                headers=headers_a,
            )

            data = get_data(response)

            check(
                "Donation cancelled successfully",
                response.status_code == 200,
            )

            check(
                "Cancellation status correct",
                data.get("status") == "CANCELLED",
            )

            check(
                "Cancelled donation ID preserved",
                data.get("id") == donation_id,
            )

            check(
                "Cancelled donation food items preserved",
                data.get("total_items") == 1,
            )

            response = client.get(
                url,
                headers=headers_a,
            )

            check(
                "Cancelled donation remains accessible",
                response.status_code == 200
                and get_data(response).get("status")
                == "CANCELLED",
            )

            response = client.get(
                DONATION_URL,
                headers=headers_a,
                query_string={"status": "CANCELLED"},
            )

            check(
                "Cancelled donation appears in history",
                response.status_code == 200
                and any(
                    item["id"] == donation_id
                    for item in get_data(response).get(
                        "donations", []
                    )
                ),
            )

            # 12. Repeated cancellation

            print("\n12. REPEATED CANCELLATION")

            response = client.get(
                url,
                headers=headers_a,
            )

            cancelled_snapshot = get_data(response)

            response = client.post(
                cancel_url,
                headers=headers_a,
            )

            check(
                "Repeated cancellation successful",
                response.status_code == 200,
            )

            check(
                "Repeated cancellation changes no data",
                get_data(response) == cancelled_snapshot,
            )

            response = client.patch(
                url,
                headers=headers_a,
                json={"notes": "Modify cancelled donation"},
            )

            check(
                "Cancelled donation cannot be updated",
                response.status_code == 409,
            )

            # 13. Role-based access control

            print("\n13. ROLE-BASED ACCESS CONTROL")

            accounts = {
                "NGO": "ngo@foodbridge.example",
                "VOLUNTEER": "volunteer@foodbridge.example",
                "ADMIN": "admin@foodbridge.example",
            }

            for role, email in accounts.items():

                account = find_user(email)
                headers = get_headers(account)

                response = client.patch(
                    url,
                    headers=headers,
                    json={"notes": "Unauthorized"},
                )

                check(
                    f"{role} update rejected",
                    response.status_code == 403,
                )

                response = client.post(
                    cancel_url,
                    headers=headers,
                )

                check(
                    f"{role} cancellation rejected",
                    response.status_code == 403,
                )

            response = client.patch(
                url,
                json={"notes": "Unauthenticated"},
            )

            check(
                "Unauthenticated update rejected",
                response.status_code == 401,
            )

            response = client.post(cancel_url)

            check(
                "Unauthenticated cancellation rejected",
                response.status_code == 401,
            )

        finally:

            # 14. Cleanup

            print("\n14. CLEANUP")

            db.session.rollback()

            for email in temporary_emails:

                user = find_user(email)

                if user is None:
                    continue

                donor = db.session.scalar(
                    select(DonorProfile).where(
                        DonorProfile.user_id == user.id
                    )
                )

                if donor is not None:

                    if donor.address_id is not None:
                        temporary_addresses.append(
                            donor.address_id
                        )

                    donations = db.session.scalars(
                        select(Donation).where(
                            Donation.donor_id == donor.id
                        )
                    ).all()

                    for donation in donations:
                        db.session.delete(donation)

                    db.session.flush()

                    db.session.delete(donor)
                    db.session.flush()

                db.session.delete(user)
                db.session.flush()

            for address_id in set(temporary_addresses):

                address = db.session.get(
                    Address,
                    address_id,
                )

                if address is not None:
                    db.session.delete(address)

            db.session.commit()

            check(
                "Temporary donations removed",
                all(
                    get_record(donation_id) is None
                    for donation_id in donation_ids
                ),
            )

            check(
                "Temporary donor accounts removed",
                all(
                    find_user(email) is None
                    for email in temporary_emails
                ),
            )

            check(
                "Temporary addresses removed",
                all(
                    db.session.get(Address, address_id)
                    is None
                    for address_id in temporary_addresses
                ),
            )

    print("\n" + "=" * 50)
    print("DONATION MODIFICATION VERIFICATION")
    print("=" * 50)

    print(f"Passed: {passed}")
    print(f"Failed: {failed}")
    print(f"Total:  {passed + failed}")

    if failed == 0 and passed == 90:
        print("STATUS: DONATION_MODIFICATION_VERIFIED")
    else:
        print("STATUS: DONATION_MODIFICATION_VERIFICATION_FAILED")
        raise SystemExit(1)


if __name__ == "__main__":
    main()