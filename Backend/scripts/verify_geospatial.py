"""Verify FoodBridge AI geospatial service integration."""

from datetime import UTC, datetime, timedelta
from math import isclose
from uuid import uuid4

from geoalchemy2.elements import WKTElement
from sqlalchemy import func, select

from app import create_app
from app.core.exceptions import (
    ConflictError,
    NotFoundError,
    ValidationError,
)
from app.extensions import db
from app.models import (
    Address,
    Donation,
    DonationStatus,
    DonorProfile,
    NGOProfile,
    User,
)
from app.modules.allocation.geospatial import (
    calculate_address_distance,
    calculate_coordinate_distance,
    calculate_donation_ngo_distance,
    find_nearby_ngos_by_address,
    find_nearby_ngos_by_coordinates,
    find_nearby_ngos_for_donation,
    get_address_location,
    validate_candidate_limit,
    validate_coordinates,
    validate_search_radius,
)

MODELS = (
    User,
    Address,
    DonorProfile,
    NGOProfile,
    Donation,
)


def table_counts():
    """Capture database record counts."""

    return {
        model.__tablename__: db.session.scalar(select(func.count()).select_from(model))
        for model in MODELS
    }


def candidate_ids(candidates):
    """Extract ordered NGO identifiers."""

    return [candidate["ngo_id"] for candidate in candidates]


def run_verification():
    app = create_app()

    passed = 0
    failed = 0

    def check(condition, message):
        nonlocal passed, failed

        if condition:
            passed += 1
            print(f"[PASS] {message}")
        else:
            failed += 1
            print(f"[FAIL] {message}")

    def expect_error(operation, error_type, message):
        try:
            operation()
        except error_type:
            check(True, message)
        else:
            check(False, message)

    def section(title):
        print(f"\n{title}")
        print("=" * 65)

    with app.app_context():
        original_counts = table_counts()

        donor = db.session.scalar(
            select(DonorProfile).where(
                DonorProfile.organization_name == "Demo Restaurant"
            )
        )

        ngo = db.session.scalar(
            select(NGOProfile).where(NGOProfile.organization_name == "Demo NGO")
        )

        if donor is None or ngo is None:
            raise RuntimeError("Demo donor and NGO are required.")

        if donor.address_id is None or ngo.address_id is None:
            raise RuntimeError("Demo addresses are required.")

        donor_id = donor.id
        ngo_id = ngo.id

        original_donor_address = donor.address_id
        original_ngo_address = ngo.address_id
        original_verification = ngo.is_verified

        origin_address = db.session.get(
            Address,
            original_donor_address,
        )

        original_candidates = find_nearby_ngos_by_address(
            original_donor_address,
            candidate_limit=100,
        )

        temporary_address_ids = []
        temporary_donation_ids = []

        def create_address(point, description):
            address = Address(
                city_id=origin_address.city_id,
                address_line=description,
                postal_code="500081",
                location=WKTElement(
                    point,
                    srid=4326,
                ),
            )

            db.session.add(address)
            db.session.flush()

            temporary_address_ids.append(address.id)

            return address

        def create_donation(address_id):
            donation = Donation(
                donor_id=donor_id,
                pickup_address_id=address_id,
                status=DonationStatus.CREATED.value,
                pickup_deadline=(datetime.now(UTC) + timedelta(hours=3)),
                notes="Temporary geospatial verification",
            )

            db.session.add(donation)
            db.session.flush()

            temporary_donation_ids.append(donation.id)

            return donation

        try:
            section("1. GEOSPATIAL FOUNDATION")

            version = db.session.scalar(select(func.PostGIS_Version()))

            print(f"PostGIS version: {version}")

            check(
                bool(version),
                "PostGIS extension available",
            )

            check(
                validate_coordinates(
                    17.4483,
                    78.3915,
                )
                == (17.4483, 78.3915),
                "Coordinate validation working",
            )

            check(
                validate_search_radius(10) == 10,
                "Search radius validation working",
            )

            check(
                validate_candidate_limit(20) == 20,
                "Candidate limit validation working",
            )

            reference_distance = calculate_coordinate_distance(
                17.4483,
                78.3915,
                17.4849,
                78.3996,
            )

            check(
                isclose(
                    reference_distance,
                    4.141047,
                    abs_tol=0.00001,
                ),
                "Reference distance preserved",
            )

            section("2. DONATION-BASED DISCOVERY")

            donation = create_donation(original_donor_address)

            donation_id = donation.id

            check(
                donation.id is not None,
                "Temporary donation created",
            )

            candidates = find_nearby_ngos_for_donation(
                donation_id,
                radius_km=10,
                candidate_limit=100,
            )

            check(
                str(ngo_id) in candidate_ids(candidates),
                "Demo NGO discovered from donation",
            )

            check(
                candidates == original_candidates,
                "Donation and address searches identical",
            )

            coordinate_candidates = find_nearby_ngos_by_coordinates(
                17.4483,
                78.3915,
                radius_km=10,
                candidate_limit=100,
            )

            check(
                candidates == coordinate_candidates,
                "Donation and coordinate searches identical",
            )

            distance = calculate_donation_ngo_distance(
                donation_id,
                ngo_id,
            )

            check(
                isclose(
                    distance,
                    reference_distance,
                    abs_tol=0.000001,
                ),
                "Donation-to-NGO distance correct",
            )

            check(
                isclose(
                    distance,
                    calculate_address_distance(
                        original_donor_address,
                        original_ngo_address,
                    ),
                    abs_tol=0.000001,
                ),
                "Donation and stored address distances match",
            )

            section("3. DONATION RADIUS AND LIMITS")

            for radius, expected in [
                (1, False),
                (4, False),
                (4.15, True),
                (10, True),
                (100, True),
            ]:
                results = find_nearby_ngos_for_donation(
                    donation_id,
                    radius_km=radius,
                    candidate_limit=100,
                )

                check(
                    (str(ngo_id) in candidate_ids(results)) == expected,
                    f"Donation search radius {radius} km",
                )

            for limit in [1, 2, 20, 100]:
                results = find_nearby_ngos_for_donation(
                    donation_id,
                    candidate_limit=limit,
                )

                check(
                    results == candidates[:limit],
                    f"Donation candidate limit {limit}",
                )

            section("4. HISTORICAL PICKUP ADDRESS")

            remote_address = create_address(
                "POINT(77.5946 12.9716)",
                "Temporary remote address",
            )

            donor.address_id = remote_address.id
            db.session.flush()

            check(
                donor.address_id != original_donor_address,
                "Donor profile address temporarily changed",
            )

            check(
                donation.pickup_address_id == original_donor_address,
                "Donation pickup address preserved",
            )

            check(
                find_nearby_ngos_for_donation(
                    donation_id,
                    candidate_limit=100,
                )
                == candidates,
                "Historical donation discovery unchanged",
            )

            check(
                isclose(
                    calculate_donation_ngo_distance(
                        donation_id,
                        ngo_id,
                    ),
                    reference_distance,
                    abs_tol=0.000001,
                ),
                "Historical donation distance unchanged",
            )

            check(
                str(ngo_id)
                not in candidate_ids(
                    find_nearby_ngos_by_address(
                        remote_address.id,
                        candidate_limit=100,
                    )
                ),
                "Remote profile address gives different results",
            )

            donor.address_id = original_donor_address
            db.session.flush()

            section("5. OPERATIONAL ELIGIBILITY")

            ngo.is_verified = False
            db.session.flush()

            check(
                str(ngo_id)
                not in candidate_ids(
                    find_nearby_ngos_for_donation(
                        donation_id,
                        candidate_limit=100,
                    )
                ),
                "Unverified NGO excluded from donation search",
            )

            ngo.is_verified = original_verification
            db.session.flush()

            check(
                str(ngo_id)
                in candidate_ids(
                    find_nearby_ngos_for_donation(
                        donation_id,
                        candidate_limit=100,
                    )
                ),
                "Restored NGO discovered again",
            )

            ngo.address_id = None
            db.session.flush()

            check(
                str(ngo_id)
                not in candidate_ids(
                    find_nearby_ngos_for_donation(
                        donation_id,
                        candidate_limit=100,
                    )
                ),
                "NGO without address excluded",
            )

            expect_error(
                lambda: calculate_donation_ngo_distance(
                    donation_id,
                    ngo_id,
                ),
                ConflictError,
                "Distance to NGO without address rejected",
            )

            ngo.address_id = original_ngo_address
            db.session.flush()

            section("6. EMPTY GEOGRAPHY HANDLING")

            empty_address = create_address(
                "POINT EMPTY",
                "Temporary empty geography",
            )

            expect_error(
                lambda: get_address_location(empty_address.id),
                ConflictError,
                "Empty address geography rejected",
            )

            expect_error(
                lambda: find_nearby_ngos_by_address(empty_address.id),
                ConflictError,
                "Empty search origin rejected",
            )

            expect_error(
                lambda: calculate_address_distance(
                    original_donor_address,
                    empty_address.id,
                ),
                ConflictError,
                "Distance to empty geography rejected",
            )

            ngo.address_id = empty_address.id
            db.session.flush()

            check(
                str(ngo_id)
                not in candidate_ids(
                    find_nearby_ngos_for_donation(
                        donation_id,
                        candidate_limit=100,
                    )
                ),
                "NGO with empty geography excluded",
            )

            expect_error(
                lambda: calculate_donation_ngo_distance(
                    donation_id,
                    ngo_id,
                ),
                ConflictError,
                "Empty NGO location rejected for distance",
            )

            ngo.address_id = original_ngo_address
            db.session.flush()

            empty_donation = create_donation(empty_address.id)

            expect_error(
                lambda: find_nearby_ngos_for_donation(empty_donation.id),
                ConflictError,
                "Donation with empty pickup location rejected",
            )

            section("7. ERROR HANDLING")

            expect_error(
                lambda: find_nearby_ngos_for_donation(uuid4()),
                NotFoundError,
                "Unknown donation rejected",
            )

            expect_error(
                lambda: calculate_donation_ngo_distance(
                    uuid4(),
                    ngo_id,
                ),
                NotFoundError,
                "Unknown donation distance rejected",
            )

            expect_error(
                lambda: calculate_donation_ngo_distance(
                    donation_id,
                    uuid4(),
                ),
                NotFoundError,
                "Unknown NGO rejected",
            )

            expect_error(
                lambda: find_nearby_ngos_for_donation(
                    donation_id,
                    radius_km=0,
                ),
                ValidationError,
                "Invalid donation search radius rejected",
            )

            expect_error(
                lambda: find_nearby_ngos_for_donation(
                    donation_id,
                    candidate_limit=0,
                ),
                ValidationError,
                "Invalid donation candidate limit rejected",
            )

            expect_error(
                lambda: find_nearby_ngos_for_donation(
                    donation_id,
                    candidate_limit=True,
                ),
                ValidationError,
                "Boolean candidate limit rejected",
            )

            section("8. EMPTY SEARCH RESULTS")

            remote_donation = create_donation(remote_address.id)

            check(
                str(ngo_id)
                not in candidate_ids(
                    find_nearby_ngos_for_donation(
                        remote_donation.id,
                        radius_km=10,
                    )
                ),
                "Remote donation excludes Demo NGO",
            )

            check(
                find_nearby_ngos_by_coordinates(
                    0,
                    0,
                    radius_km=1,
                )
                == [],
                "Remote coordinates return empty list",
            )

            section("9. RESPONSE REGRESSION")

            final_candidates = find_nearby_ngos_for_donation(
                donation_id,
                candidate_limit=100,
            )

            check(
                final_candidates == candidates,
                "Original candidate response preserved",
            )

            check(
                all(
                    candidate["is_verified"]
                    and candidate["is_active"]
                    and candidate["daily_capacity_meals"] > 0
                    for candidate in final_candidates
                ),
                "Operational conditions preserved",
            )

            check(
                final_candidates
                == sorted(
                    final_candidates,
                    key=lambda candidate: (
                        candidate["distance_km"],
                        candidate["ngo_id"],
                    ),
                ),
                "Deterministic ordering preserved",
            )

        finally:
            db.session.rollback()
            db.session.expire_all()

        section("10. DATABASE PRESERVATION")

        check(
            table_counts() == original_counts,
            "Original database counts preserved",
        )

        check(
            all(
                db.session.get(Address, address_id) is None
                for address_id in temporary_address_ids
            ),
            "Temporary addresses removed",
        )

        check(
            all(
                db.session.get(Donation, donation_id) is None
                for donation_id in temporary_donation_ids
            ),
            "Temporary donations removed",
        )

        restored_donor = db.session.get(
            DonorProfile,
            donor_id,
        )

        restored_ngo = db.session.get(
            NGOProfile,
            ngo_id,
        )

        check(
            restored_donor.address_id == original_donor_address,
            "Original donor address preserved",
        )

        check(
            restored_ngo.address_id == original_ngo_address,
            "Original NGO address preserved",
        )

        check(
            restored_ngo.is_verified == original_verification,
            "Original NGO verification preserved",
        )

        check(
            find_nearby_ngos_by_address(
                original_donor_address,
                candidate_limit=100,
            )
            == original_candidates,
            "Original geographical candidates preserved",
        )

        db.session.rollback()

    section("FINAL GEOSPATIAL INTEGRATION VERIFICATION")

    print(f"Passed: {passed}")
    print(f"Failed: {failed}")
    print(f"Total:  {passed + failed}")

    if failed == 0:
        print("STATUS: GEOSPATIAL_MODULE_VERIFIED")

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(run_verification())
