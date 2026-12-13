"""Functional verification of donation retrieval and filtering."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import select

from app.extensions import db
from app.models import (
    Address,
    City,
    Donation,
    DonorProfile,
)
from scripts.verify_donation_creation import (
    app,
    build_payload,
    find_user,
    get_data,
    get_headers,
)

BASE_URL = "/api/v1"
DONATION_URL = f"{BASE_URL}/donations"

passed = 0
failed = 0

temporary_emails = []
temporary_addresses = []


def check(name, condition):
    global passed, failed

    if condition:
        passed += 1
        print(f"[PASS] {name}")
    else:
        failed += 1
        print(f"[FAIL] {name}")


def create_donor(client, name, admin_headers):

    email = f"retrieval-{uuid4().hex}@example.com"
    temporary_emails.append(email)

    response = client.post(
        f"{BASE_URL}/auth/register",
        json={
            "full_name": name,
            "email": email,
            "password": "TestPassword123!",
            "role": "DONOR",
            "donor_type": "restaurant",
            "organization_name": name,
        },
    )

    if response.status_code != 201:
        raise RuntimeError(response.get_json())

    user = find_user(email)
    headers = get_headers(user)

    city = db.session.scalar(
        select(City).where(City.name == "Hyderabad")
    )

    response = client.post(
        f"{BASE_URL}/locations/addresses",
        headers=headers,
        json={
            "city_id": str(city.id),
            "address_line": f"{name} Pickup Address",
            "postal_code": "500081",
            "latitude": 17.4483,
            "longitude": 78.3915,
        },
    )

    if response.status_code != 201:
        raise RuntimeError(response.get_json())

    donor = db.session.scalar(
        select(DonorProfile).where(
            DonorProfile.user_id == user.id
        )
    )

    temporary_addresses.append(donor.address_id)

    response = client.patch(
        f"{BASE_URL}/admin/profiles/{user.id}/verify",
        headers=admin_headers,
        json={"is_verified": True},
    )

    if response.status_code != 200:
        raise RuntimeError(response.get_json())

    return user, donor, headers


def create_test_donation(client, headers, notes):

    payload = build_payload()
    payload["notes"] = notes

    response = client.post(
        DONATION_URL,
        headers=headers,
        json=payload,
    )

    if response.status_code != 201:
        raise RuntimeError(response.get_json())

    return get_data(response)


def main():

    with app.app_context():

        client = app.test_client()

        try:

            # 1. Account setup

            print("\n1. ACCOUNT SETUP")

            admin = find_user("admin@foodbridge.example")
            admin_headers = get_headers(admin)

            user_a, donor_a, headers_a = create_donor(
                client,
                "Retrieval Donor A",
                admin_headers,
            )

            _user_b, donor_b, headers_b = create_donor(
                client,
                "Retrieval Donor B",
                admin_headers,
            )

            check(
                "Two temporary donors created",
                donor_a.id != donor_b.id,
            )

            # 2. Empty donation history

            print("\n2. EMPTY DONATION HISTORY")

            response = client.get(
                DONATION_URL,
                headers=headers_a,
            )

            data = get_data(response)

            check(
                "Empty donation history retrieved",
                response.status_code == 200,
            )

            check(
                "Empty donation list returned",
                data.get("donations") == [],
            )

            check(
                "Empty pagination total correct",
                data.get("pagination", {}).get("total") == 0,
            )

            # 3. Test donation creation

            print("\n3. TEST DONATION CREATION")

            donations_a = [
                create_test_donation(
                    client,
                    headers_a,
                    f"Donor A Donation {index}",
                )
                for index in range(1, 6)
            ]

            donations_b = [
                create_test_donation(
                    client,
                    headers_b,
                    f"Donor B Donation {index}",
                )
                for index in range(1, 3)
            ]

            check(
                "Five donations created for Donor A",
                len(donations_a) == 5,
            )

            check(
                "Two donations created for Donor B",
                len(donations_b) == 2,
            )

            # Configure deterministic timestamps and statuses.
            # These are test fixtures, not lifecycle API actions.

            now = datetime.now(UTC)

            records = db.session.scalars(
                select(Donation).where(
                    Donation.donor_id == donor_a.id
                )
            ).all()

            record_map = {
                str(record.id): record
                for record in records
            }

            for index, donation in enumerate(donations_a):

                record = record_map[donation["id"]]

                record.created_at = (
                    now - timedelta(minutes=10 - index)
                )

                if index < 3:
                    record.status = "CREATED"
                elif index == 3:
                    record.status = "CANCELLED"
                else:
                    record.status = "COMPLETED"

            db.session.commit()

            # 4. Donation listing

            print("\n4. DONATION LISTING")

            response = client.get(
                DONATION_URL,
                headers=headers_a,
            )

            data = get_data(response)
            records = data.get("donations", [])
            pagination = data.get("pagination", {})

            check(
                "Donation listing successful",
                response.status_code == 200,
            )

            check(
                "Correct number of donations returned",
                len(records) == 5,
            )

            check(
                "Correct total donation count",
                pagination.get("total") == 5,
            )

            check(
                "Default page is one",
                pagination.get("page") == 1,
            )

            check(
                "Default page size is ten",
                pagination.get("per_page") == 10,
            )

            check(
                "Only owned donations returned",
                all(
                    record["donor_id"] == str(donor_a.id)
                    for record in records
                ),
            )

            check(
                "Food items included in listing",
                all(
                    len(record["items"]) == 2
                    for record in records
                ),
            )

            check(
                "Pickup addresses included",
                all(
                    record["pickup_address"] is not None
                    for record in records
                ),
            )

            check(
                "Calculated meal totals included",
                all(
                    record["total_meals"] == 75
                    for record in records
                ),
            )

            # 5. Individual donation retrieval

            print("\n5. INDIVIDUAL DONATION RETRIEVAL")

            donation_id = donations_a[0]["id"]

            response = client.get(
                f"{DONATION_URL}/{donation_id}",
                headers=headers_a,
            )

            data = get_data(response)

            check(
                "Individual donation retrieved",
                response.status_code == 200,
            )

            check(
                "Correct donation ID returned",
                data.get("id") == donation_id,
            )

            check(
                "Correct donor returned",
                data.get("donor_id") == str(donor_a.id),
            )

            check(
                "Complete food items returned",
                len(data.get("items", [])) == 2,
            )

            check(
                "Correct total food quantity",
                data.get("total_quantity_kg") == 20.0,
            )

            check(
                "Correct total meal count",
                data.get("total_meals") == 75,
            )

            check(
                "Donation notes returned",
                data.get("notes") == "Donor A Donation 1",
            )

            # 6. Status filtering

            print("\n6. STATUS FILTERING")

            for status, expected_count in [
                ("CREATED", 3),
                ("CANCELLED", 1),
                ("COMPLETED", 1),
                ("EXPIRED", 0),
            ]:

                response = client.get(
                    DONATION_URL,
                    headers=headers_a,
                    query_string={"status": status},
                )

                data = get_data(response)
                records = data.get("donations", [])

                check(
                    f"{status} filter returns correct count",
                    response.status_code == 200
                    and len(records) == expected_count
                    and data.get("pagination", {}).get("total")
                    == expected_count,
                )

                check(
                    f"{status} filter returns correct statuses",
                    all(
                        record["status"] == status
                        for record in records
                    ),
                )

            # 7. Sorting

            print("\n7. SORTING")

            for order in ("asc", "desc"):

                response = client.get(
                    DONATION_URL,
                    headers=headers_a,
                    query_string={"sort_order": order},
                )

                data = get_data(response)

                actual_ids = [
                    record["id"]
                    for record in data.get("donations", [])
                ]

                expected_ids = [
                    record["id"]
                    for record in donations_a
                ]

                if order == "desc":
                    expected_ids.reverse()

                check(
                    f"{order} sorting correct",
                    response.status_code == 200
                    and actual_ids == expected_ids,
                )

            # 8. Pagination

            print("\n8. PAGINATION")

            page_ids = []

            for page, expected_count in [
                (1, 2),
                (2, 2),
                (3, 1),
                (4, 0),
            ]:

                response = client.get(
                    DONATION_URL,
                    headers=headers_a,
                    query_string={
                        "page": page,
                        "per_page": 2,
                    },
                )

                data = get_data(response)
                records = data.get("donations", [])
                pagination = data.get("pagination", {})

                check(
                    f"Page {page} returns correct records",
                    response.status_code == 200
                    and len(records) == expected_count,
                )

                check(
                    f"Page {page} pagination metadata correct",
                    pagination.get("page") == page
                    and pagination.get("total") == 5
                    and pagination.get("total_pages") == 3
                    and pagination.get("per_page") == 2,
                )

                page_ids.extend(
                    record["id"] for record in records
                )

            check(
                "No duplicate records across pages",
                len(page_ids) == len(set(page_ids)) == 5,
            )

            check(
                "All donations retrieved across pages",
                set(page_ids)
                == {
                    record["id"]
                    for record in donations_a
                },
            )

            response = client.get(
                DONATION_URL,
                headers=headers_a,
                query_string={
                    "status": "CREATED",
                    "page": 2,
                    "per_page": 2,
                },
            )

            data = get_data(response)

            check(
                "Filtering and pagination work together",
                response.status_code == 200
                and len(data.get("donations", [])) == 1
                and data.get("pagination", {}).get("total") == 3,
            )

            # 9. Ownership isolation

            print("\n9. OWNERSHIP ISOLATION")

            response = client.get(
                DONATION_URL,
                headers=headers_b,
            )

            data = get_data(response)

            check(
                "Donor B sees only two donations",
                response.status_code == 200
                and len(data.get("donations", [])) == 2,
            )

            check(
                "Donor B records remain isolated",
                all(
                    record["donor_id"] == str(donor_b.id)
                    for record in data.get("donations", [])
                ),
            )

            response = client.get(
                f"{DONATION_URL}/{donations_b[0]['id']}",
                headers=headers_a,
            )

            check(
                "Donor A cannot access Donor B donation",
                response.status_code == 404,
            )

            response = client.get(
                f"{DONATION_URL}/{donations_a[0]['id']}",
                headers=headers_b,
            )

            check(
                "Donor B cannot access Donor A donation",
                response.status_code == 404,
            )

            response = client.get(
                f"{DONATION_URL}/{uuid4()}",
                headers=headers_a,
            )

            check(
                "Unknown donation ID returns 404",
                response.status_code == 404,
            )

            response = client.get(
                f"{DONATION_URL}/invalid-uuid",
                headers=headers_a,
            )

            check(
                "Invalid donation UUID returns 404",
                response.status_code == 404,
            )

            # 10. Query validation

            print("\n10. QUERY VALIDATION")

            invalid_queries = [
                ("Invalid status", {"status": "UNKNOWN"}),
                ("Zero page", {"page": 0}),
                ("Negative page", {"page": -1}),
                ("Non-integer page", {"page": "abc"}),
                ("Fractional page", {"page": "1.5"}),
                ("Zero page size", {"per_page": 0}),
                ("Excessive page size", {"per_page": 101}),
                ("Invalid sorting", {"sort_order": "random"}),
                ("Unknown parameter", {"unknown": "value"}),
                ("Excessive page number", {"page": 1000001}),
            ]

            for name, query in invalid_queries:

                response = client.get(
                    DONATION_URL,
                    headers=headers_a,
                    query_string=query,
                )

                check(
                    f"{name} rejected",
                    response.status_code == 422,
                )

            # 11. Role-based access control

            print("\n11. ROLE-BASED ACCESS CONTROL")

            demo_accounts = {
                "NGO": "ngo@foodbridge.example",
                "VOLUNTEER": "volunteer@foodbridge.example",
                "ADMIN": "admin@foodbridge.example",
            }

            for role, email in demo_accounts.items():

                account = find_user(email)
                headers = get_headers(account)

                response = client.get(
                    DONATION_URL,
                    headers=headers,
                )

                check(
                    f"{role} donation listing rejected",
                    response.status_code == 403,
                )

                response = client.get(
                    f"{DONATION_URL}/{donation_id}",
                    headers=headers,
                )

                check(
                    f"{role} donation details rejected",
                    response.status_code == 403,
                )

            response = client.get(DONATION_URL)

            check(
                "Unauthenticated listing rejected",
                response.status_code == 401,
            )

            response = client.get(
                f"{DONATION_URL}/{donation_id}"
            )

            check(
                "Unauthenticated details rejected",
                response.status_code == 401,
            )

            # 12. Historical access after verification revocation

            print("\n12. HISTORICAL ACCESS")

            response = client.patch(
                f"{BASE_URL}/admin/profiles/{user_a.id}/verify",
                headers=admin_headers,
                json={"is_verified": False},
            )

            check(
                "Temporary donor verification revoked",
                response.status_code == 200,
            )

            response = client.get(
                DONATION_URL,
                headers=headers_a,
            )

            check(
                "Unverified donor can view donation history",
                response.status_code == 200
                and len(get_data(response).get("donations", [])) == 5,
            )

            response = client.get(
                f"{DONATION_URL}/{donation_id}",
                headers=headers_a,
            )

            check(
                "Unverified donor can view donation details",
                response.status_code == 200,
            )

        finally:

            # 13. Cleanup

            print("\n13. CLEANUP")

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

                address = db.session.get(Address, address_id)

                if address is not None:
                    db.session.delete(address)

            db.session.commit()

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
                    db.session.get(Address, address_id) is None
                    for address_id in temporary_addresses
                ),
            )

    print("\n" + "=" * 50)
    print("DONATION RETRIEVAL VERIFICATION")
    print("=" * 50)

    print(f"Passed: {passed}")
    print(f"Failed: {failed}")
    print(f"Total:  {passed + failed}")

    if failed == 0 and passed == 72:
        print("STATUS: DONATION_RETRIEVAL_VERIFIED")
    else:
        print("STATUS: DONATION_RETRIEVAL_VERIFICATION_FAILED")
        raise SystemExit(1)


if __name__ == "__main__":
    main()