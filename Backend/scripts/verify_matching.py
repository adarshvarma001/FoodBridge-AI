"""Verify matching with real urgency inference and rollback-only PostGIS fixtures.

Run from Backend with ``python -m scripts.verify_matching``. The existing demo
donor and NGO provide profile context; no existing records are committed or seeded.
Stored demand forecasts below are test fixtures, not demand model inference.
"""

import json
from contextlib import contextmanager
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from math import isclose
from unittest.mock import patch
from uuid import UUID, uuid4

from geoalchemy2.elements import WKTElement
from sqlalchemy import event, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import scoped_session, sessionmaker

from app import create_app
from app.core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from app.extensions import db
from app.ml.loader import get_urgency_predictor
from app.models import (
    Address,
    Allocation,
    AllocationItem,
    DemandPrediction,
    Donation,
    DonationItem,
    DonorProfile,
    NGOInventory,
    NGOProfile,
    UrgencyPrediction,
    User,
)
from app.modules.allocation import matching
from app.modules.allocation.demand import BENEFICIARY_FALLBACK, ML_PREDICTION
from app.modules.allocation.geospatial import find_nearby_ngos_for_donation
from app.modules.predictions.demand import MODEL_VERSION
from app.modules.predictions.demand_history import get_local_date
from app.modules.predictions.urgency import predict_donation_urgency

passed = 0
failed = 0


def check(condition, message):
    global passed, failed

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
    print(f"\n{title}\n{'=' * 65}")


def food_item(category, meals):
    return DonationItem(
        food_type="rice_based" if category == "vegetarian" else "vegetables",
        food_category=category,
        quantity_kg=Decimal(meals) * Decimal("0.25"),
        meal_count=meals,
        prepared_at=datetime.now(UTC) - timedelta(hours=2),
        usable_until=datetime.now(UTC) + timedelta(hours=5),
        storage_condition="insulated",
        packaging_type="covered_container",
    )


def verify_functional():
    section("1. COMPATIBILITY, WEIGHTED SCORING AND RANKING")
    donation = Donation(items=[food_item("vegetarian", 60), food_item("vegan", 40)])
    for categories, meals, quantity in [
        (["vegetarian", "vegan"], 100, "25.00"),
        (["vegetarian"], 60, "15.00"),
        (["non_vegetarian"], 0, "0.00"),
    ]:
        result = matching.calculate_food_compatibility(donation, categories)
        check(
            result["compatible_meals"] == meals
            and result["compatible_quantity_kg"] == quantity
            and result["compatibility_ratio"] == meals / 100
            and result["is_compatible"] == (meals > 0)
            and result["fully_compatible"] == (meals == 100),
            f"Compatibility for {categories}: meals, quantity and flags",
        )

    score = matching.calculate_matching_score(100, 60, 50, 2, 10)
    check(isclose(score["matching_score"], 0.625), "Known weighted score equals 0.625")
    check(
        score["weights"] == {"demand": 0.45, "proximity": 0.35, "compatibility": 0.20}
        and score["algorithm_version"] == "weighted_matching_v1",
        "Weights and algorithm contract preserved",
    )
    check(
        (score["demand_score"], score["proximity_score"], score["compatibility_score"])
        == (0.5, 0.8, 0.6)
        and isclose(
            sum(
                score[k]
                for k in (
                    "demand_contribution",
                    "proximity_contribution",
                    "compatibility_contribution",
                )
            ),
            score["matching_score"],
            abs_tol=0.000001,
        ),
        "Normalized scores and contributions are consistent",
    )
    for values, expected in [((100, 0, 0, 10, 10), 0), ((100, 100, 200, 0, 10), 1)]:
        check(
            matching.calculate_matching_score(*values)["matching_score"] == expected,
            f"Score boundary {expected} and demand saturation",
        )
    for values in [
        (0, 0, 0, 0, 10),
        (100, 101, 50, 0, 10),
        (100, 60, -1, 0, 10),
        (True, 1, 1, 0, 10),
        (100, 60, 50, float("nan"), 10),
        (100, 60, 50, 11, 10),
        (100, 60, 50, 0, float("inf")),
    ]:
        expect_error(
            lambda values=values: matching.calculate_matching_score(*values),
            ValidationError,
            f"Invalid score input rejected: {values}",
        )
    check(
        matching.calculate_allocatable_meals(60, 25) == 25
        and matching.calculate_allocatable_meals(60, 100) == 60,
        "Allocatable meals bounded by compatible meals and demand",
    )

    candidates = [
        {
            "ngo_id": str(UUID(int=i)),
            "matching_score": score,
            "distance_km": distance,
            "score_breakdown": {"matching_score": score},
        }
        for i, score, distance in [(4, 0.7, 1), (3, 0.9, 3), (2, 0.9, 2), (1, 0.9, 2)]
    ]
    context = {
        "candidates": candidates,
        "incompatible_candidates": [{"reason": "fixture"}],
    }
    original = deepcopy(context)
    ranked = matching.rank_scored_candidates(context)
    check(
        [c["ngo_id"] for c in ranked["candidates"]]
        == [str(UUID(int=i)) for i in range(1, 5)],
        "Ranking: descending score, ascending distance, ascending UUID",
    )
    check(
        [c["rank"] for c in ranked["candidates"]] == [1, 2, 3, 4], "Consecutive ranks"
    )
    check(
        context == original
        and all("rank" not in c for c in candidates)
        and all(a is not b for a in candidates for b in ranked["candidates"]),
        "Ranking preserves original context and copies candidate dictionaries",
    )
    check(
        all(
            {k: v for k, v in c.items() if k != "rank"} == candidates[4 - c["rank"]]
            for c in ranked["candidates"]
        )
        and ranked["incompatible_candidates"] == original["incompatible_candidates"],
        "Ranking preserves breakdowns and exclusions",
    )
    check(
        matching.rank_scored_candidates(
            {**context, "candidates": list(reversed(candidates))}
        )
        == ranked
        == matching.rank_scored_candidates(context),
        "Repeated and reordered input produces deterministic results",
    )
    for subset in ([], candidates[:1]):
        result = matching.rank_scored_candidates({"candidates": subset})
        check(
            result["ranked_candidate_count"]
            == result["eligible_candidate_count"]
            == len(subset)
            and [c["rank"] for c in result["candidates"]]
            == list(range(1, len(subset) + 1)),
            f"Ranking handles {len(subset)} candidates",
        )


def database_snapshot(connection):
    """Hash application rows inside PostgreSQL; never print their private values."""
    result = {}
    for table in db.metadata.sorted_tables:
        quoted = connection.dialect.identifier_preparer.quote(table.name)
        result[table.name] = tuple(
            connection.exec_driver_sql(
                "SELECT count(*), md5(COALESCE(string_agg("
                "row_to_json(t)::text, E'\\n' ORDER BY row_to_json(t)::text), '')) "
                f"FROM {quoted} AS t"
            ).one()
        )
    return result


@contextmanager
def temporary_database():
    """Contain even service commits in savepoints and restore session on failure."""
    original_session = db.session
    with db.engine.connect() as connection:
        outer = connection.begin()
        baseline = database_snapshot(connection)
        session = scoped_session(
            sessionmaker(bind=connection, join_transaction_mode="create_savepoint")
        )
        try:
            db.session = session
            yield connection
        finally:
            try:
                session.remove()
            finally:
                db.session = original_session
                check(outer.is_active, "Outer transaction remains rollback-protected")
                outer.rollback()
                check(
                    db.session is original_session,
                    "Original session configuration restored",
                )
                check(
                    database_snapshot(connection) == baseline,
                    "Original table counts and complete row fingerprints preserved",
                )


@contextmanager
def read_only_matching(connection):
    """Fail immediately on ORM flush, SQL writes, or session/connection commits."""

    def reject_transaction(*args):
        raise AssertionError("Matching attempted a flush or commit")

    def reject_sql(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().split(None, 1)[0].upper() != "SELECT":
            raise AssertionError("Matching attempted non-read SQL")

    # Establish the savepoint before installing the SQL guard.
    session = db.session()
    session.execute(select(1))
    event.listen(session, "before_flush", reject_transaction)
    event.listen(session, "before_commit", reject_transaction)
    event.listen(connection, "commit", reject_transaction)
    event.listen(connection, "before_cursor_execute", reject_sql)
    try:
        yield
    finally:
        event.remove(connection, "before_cursor_execute", reject_sql)
        event.remove(connection, "commit", reject_transaction)
        event.remove(session, "before_commit", reject_transaction)
        event.remove(session, "before_flush", reject_transaction)


@contextmanager
def fixture_case():
    """Roll back one invalid-input scenario without losing the primary fixture."""
    savepoint = db.session.begin_nested()
    try:
        yield
    finally:
        savepoint.rollback()
        db.session.expire_all()


def create_fixtures():
    donor = db.session.scalar(
        select(DonorProfile).where(DonorProfile.organization_name == "Demo Restaurant")
    )
    template = db.session.scalar(
        select(NGOProfile).where(NGOProfile.organization_name == "Demo NGO")
    )
    if donor is None or template is None:
        raise RuntimeError("Seeded Demo Restaurant and Demo NGO are required")
    reference = db.session.get(Address, donor.address_id)
    # A remote synthetic origin avoids depending on the development city's NGOs.
    origin = Address(
        city_id=reference.city_id,
        address_line="Temporary matching origin",
        postal_code="000000",
        location=WKTElement("POINT(0 0)", srid=4326),
    )
    db.session.add(origin)
    db.session.flush()

    def donation():
        result = Donation(
            donor_id=donor.id,
            pickup_address_id=origin.id,
            status="CREATED",
            pickup_deadline=datetime.now(UTC) + timedelta(hours=2),
            items=[food_item("vegetarian", 60), food_item("vegan", 40)],
        )
        db.session.add(result)
        db.session.flush()
        return result

    primary = donation()
    reservation_source = donation()
    profiles = {}
    specs = [
        ("full", 1000, ["vegetarian", "vegan"], 300, 500),
        ("tie", 1000, ["vegetarian", "vegan"], 300, 500),
        ("forecast-partial", 2000, ["vegetarian"], 300, 200),
        ("capacity-limited", 3000, ["vegetarian", "vegan"], 100, 40),
        ("incompatible", 1500, ["non_vegetarian"], 300, 500),
        ("no-demand", 2500, ["vegetarian", "vegan"], 0, 500),
        ("full-capacity", 3500, ["vegetarian", "vegan"], 300, 20),
        ("outside", 20000, ["vegetarian", "vegan"], 300, 500),
        ("unverified", 1000, ["vegetarian", "vegan"], 300, 500),
        ("inactive", 1000, ["vegetarian", "vegan"], 300, 500),
        ("inactive-account", 1000, ["vegetarian", "vegan"], 300, 500),
    ]
    for name, metres, categories, beneficiaries, capacity in specs:
        user = User(
            full_name="Temporary matching verifier",
            role="NGO",
            email=f"matching-{uuid4().hex}@foodbridge.example",
            password_hash="unused-verification-fixture",
            is_active=name != "inactive-account",
        )
        address = Address(
            city_id=reference.city_id,
            address_line=f"Temporary matching {name}",
            postal_code="000000",
            location=db.session.scalar(
                select(db.func.ST_Project(Address.location, metres, 0.0)).where(
                    Address.id == origin.id
                )
            ),
        )
        db.session.add_all([user, address])
        db.session.flush()
        profile = NGOProfile(
            user_id=user.id,
            organization_name=f"Matching fixture {name}",
            ngo_type=template.ngo_type,
            beneficiary_group=template.beneficiary_group,
            address_id=address.id,
            accepted_food_categories=categories,
            current_beneficiaries=beneficiaries,
            daily_capacity_meals=capacity,
            is_verified=name != "unverified",
            is_active=name != "inactive",
        )
        db.session.add(profile)
        db.session.flush()
        profiles[name] = profile

    for name, meals in [
        ("full", 20),
        ("forecast-partial", 20),
        ("capacity-limited", 10),
        ("full-capacity", 20),
    ]:
        db.session.add(
            NGOInventory(
                ngo_id=profiles[name].id,
                food_category="vegetarian",
                available_meals=meals,
                quantity_kg=Decimal(meals) / 4,
                expires_at=datetime.now(UTC) + timedelta(hours=5),
            )
        )
    for name, meals in [
        ("full", 30),
        ("forecast-partial", 10),
        ("capacity-limited", 5),
    ]:
        allocation = Allocation(
            donation_id=reservation_source.id,
            ngo_id=profiles[name].id,
            status="PENDING",
            distance_km=1.0,
            matching_score=0.5,
        )
        allocation.items.append(
            AllocationItem(
                donation_item_id=reservation_source.items[0].id,
                allocated_meals=meals,
                allocated_quantity_kg=Decimal(meals) / 4,
            )
        )
        db.session.add(allocation)

    # Deliberately a stored forecast fixture, not a fabricated inference claim.
    db.session.add(
        DemandPrediction(
            ngo_id=profiles["forecast-partial"].id,
            forecast_date=get_local_date(),
            predicted_meal_demand=80.2,
            input_features={"verification_fixture": True},
            model_version=MODEL_VERSION,
            predicted_at=datetime.now(UTC),
        )
    )
    db.session.flush()
    prediction = predict_donation_urgency(primary.id, apply_lifecycle=True)
    check(
        prediction["summary"]["eligibility_status"] == "ELIGIBLE"
        and all(p["probabilities"] for p in prediction["items"]),
        "Actual trained urgency predictor accepts both food categories",
    )
    return primary.id, donor.id, {k: v.id for k, v in profiles.items()}


def verify_pipeline(connection, donation_id, profile_ids):
    section("2. REAL POSTGIS, DEMAND, RANKED DISCOVERY AND RESPONSE")
    prepared = database_snapshot(connection)
    predictor = get_urgency_predictor()
    with (
        read_only_matching(connection),
        patch.object(predictor, "predict", wraps=predictor.predict) as inference,
    ):
        context = matching.discover_ranked_candidates(
            donation_id, radius_km=10, candidate_limit=100
        )
        original = deepcopy({k: v for k, v in context.items() if k != "donation"})
        response = matching.build_matching_response(context)
        repeated = matching.match_donation(
            donation_id, radius_km=10, candidate_limit=100
        )
        check(
            inference.call_count == 4,
            "Real urgency model revalidates each item on each matching call",
        )
        check(
            context["donation"] is db.session.get(Donation, donation_id),
            "Internal donation ORM retained",
        )
        nearby = find_nearby_ngos_for_donation(
            donation_id, radius_km=10, candidate_limit=100
        )
    check(
        original == {k: v for k, v in context.items() if k != "donation"}
        and response["candidates"] == original["candidates"]
        and response["incompatible_candidates"] == original["incompatible_candidates"]
        and response["demand_excluded_candidates"]
        == original["demand_excluded_candidates"],
        "Serialization preserves input, full candidate payloads and exclusion details",
    )
    check(
        response["matching_algorithm"] == "weighted_matching_v1"
        and response["matching_weights"]
        == {"demand": 0.45, "proximity": 0.35, "compatibility": 0.20}
        and response["search_radius_km"] == 10
        and response["candidate_limit"] == 100
        and datetime.fromisoformat(response["demand_evaluated_at"]).tzinfo is not None
        and response["urgency"]["model_version"] == matching.URGENCY_MODEL_VERSION
        and response["urgency"]["predicted_at"]
        == context["urgency_prediction"]["predicted_at"],
        "Matching and urgency metadata retain their contracts and timestamps",
    )
    by_id = {c["ngo_id"]: c for c in response["candidates"]}
    nearby_by_id = {c["ngo_id"]: c for c in nearby}
    check(
        len(nearby) == 7,
        "Controlled origin discovers only seven eligible nearby profiles",
    )
    check(
        all(
            str(profile_ids[k]) not in nearby_by_id
            for k in ("outside", "unverified", "inactive", "inactive-account")
        ),
        "Outside, unverified, inactive NGO and inactive-account NGOs excluded",
    )
    check(
        len(by_id) == 4,
        "Four NGOs remain eligible after compatibility and demand filtering",
    )
    for name, expected_meals in [
        ("full", 100),
        ("tie", 100),
        ("forecast-partial", 51),
        ("capacity-limited", 25),
    ]:
        candidate = by_id[str(profile_ids[name])]
        check(
            candidate["allocatable_meals"] == expected_meals,
            f"Correct allocatable meals: {name}",
        )
        check(
            candidate["distance_km"]
            == nearby_by_id[candidate["ngo_id"]]["distance_km"],
            f"Geographical distance preserved: {name}",
        )
    full = by_id[str(profile_ids["full"])]["demand"]
    forecast = by_id[str(profile_ids["forecast-partial"])]["demand"]
    limited = by_id[str(profile_ids["capacity-limited"])]["demand"]
    check(
        full["demand_source"] == BENEFICIARY_FALLBACK
        and full["gross_demand_meals"] == 300,
        "Beneficiary fallback uses real profile, not invented inference",
    )
    check(
        full["available_inventory_meals"] == 20
        and full["incoming_reserved_meals"] == 30
        and full["effective_demand_meals"] == 250,
        "Inventory and existing reservations reduce demand",
    )
    check(
        forecast["demand_source"] == ML_PREDICTION
        and forecast["gross_demand_meals"] == 81
        and forecast["effective_demand_meals"] == 51,
        "Stored forecast fixture rounded and adjusted, not inferred",
    )
    check(
        limited["remaining_capacity_meals"] == limited["effective_demand_meals"] == 25,
        "Remaining capacity constrains effective demand",
    )
    check(
        [
            response[k]
            for k in (
                "discovered_candidate_count",
                "compatible_candidate_count",
                "incompatible_candidate_count",
                "demand_excluded_candidate_count",
                "eligible_candidate_count",
                "ranked_candidate_count",
            )
        ]
        == [7, 6, 1, 2, 4, 4],
        "Candidate accounting matches every pipeline stage",
    )
    check(
        response["incompatible_candidates"][0]["ngo_id"]
        == str(profile_ids["incompatible"])
        and response["incompatible_candidates"][0]["exclusion_reason"]
        == "NO_COMPATIBLE_FOOD_CATEGORIES",
        "Incompatible NGO and exclusion details preserved",
    )
    reasons = {
        c["ngo_id"]: c["exclusion_reason"]
        for c in response["demand_excluded_candidates"]
    }
    check(
        reasons
        == {
            str(profile_ids["no-demand"]): "DEMAND_ALREADY_SATISFIED",
            str(profile_ids["full-capacity"]): "NO_REMAINING_CAPACITY",
        },
        "Zero demand and zero capacity have correct exclusion reasons",
    )
    candidates = response["candidates"]
    check(
        candidates
        == sorted(
            candidates,
            key=lambda c: (-c["matching_score"], c["distance_km"], c["ngo_id"]),
        ),
        "Real pipeline ranks by score, distance and UUID",
    )
    check(
        [c["rank"] for c in candidates] == [1, 2, 3, 4],
        "Real pipeline ranks consecutive",
    )
    check(
        [c["ngo_id"] for c in candidates[:2]]
        == sorted(str(profile_ids[k]) for k in ("full", "tie")),
        "Equal real scores and distances use UUID order",
    )
    check(
        [(c["ngo_id"], c["rank"], c["matching_score"]) for c in candidates]
        == [
            (c["ngo_id"], c["rank"], c["matching_score"])
            for c in repeated["candidates"]
        ],
        "Repeated real discovery preserves rank and score (live cutoffs may advance)",
    )
    check(
        response == matching.build_matching_response(context),
        "Same-context response is deterministic",
    )
    check(
        all(
            isclose(c["matching_score"], c["score_breakdown"]["matching_score"])
            and c["compatibility"]
            and c["demand"]
            for c in candidates
        ),
        "Compatibility, effective demand and score breakdowns retained",
    )
    check(
        response["best_candidate"]["ngo_id"] == candidates[0]["ngo_id"]
        and set(response["best_candidate"]) < set(candidates[0]),
        "Best summary references first result without full duplication",
    )
    check(
        response["donation"]["total_items"] == 2
        and response["donation"]["total_meals"] == 100
        and response["donation"]["total_quantity_kg"] == 25.0,
        "Donation totals serialize correctly",
    )
    check(
        json.loads(json.dumps(response, allow_nan=False)) == response,
        "Public response contains only native JSON values, no ORM objects",
    )
    check(
        not any(
            key in json.dumps(response)
            for key in ("password_hash", "@foodbridge.example", "input_features")
        ),
        "Public response excludes sensitive accounts and prediction feature payloads",
    )
    check(
        response["donation"]["status"]
        == db.session.get(Donation, donation_id).status
        == "PRIORITIZED",
        "Matching leaves donation PRIORITIZED",
    )
    after = database_snapshot(connection)
    for table in (
        Allocation,
        AllocationItem,
        NGOInventory,
        UrgencyPrediction,
        DemandPrediction,
    ):
        check(
            after[table.__tablename__] == prepared[table.__tablename__],
            f"Matching creates or modifies no {table.__tablename__} rows",
        )
    check(
        after == prepared,
        "Guarded matching performs no writes or commits; all row fingerprints unchanged",
    )
    print(
        "RANKED FIXTURES:",
        json.dumps(
            [
                {
                    k: c[k]
                    for k in (
                        "rank",
                        "organization_name",
                        "distance_km",
                        "matching_score",
                        "allocatable_meals",
                    )
                }
                for c in candidates
            ]
        ),
    )

    for eligible_names in [("full",), ()]:
        with fixture_case():
            for name in ("full", "tie", "forecast-partial", "capacity-limited"):
                db.session.get(NGOProfile, profile_ids[name]).is_active = (
                    name in eligible_names
                )
            db.session.flush()
            with read_only_matching(connection):
                result = matching.match_donation(
                    donation_id, radius_km=10, candidate_limit=100
                )
            check(
                len(result["candidates"])
                == result["ranked_candidate_count"]
                == len(eligible_names),
                f"Real pipeline supports {len(eligible_names)} eligible candidates",
            )
            check(
                (result["best_candidate"] is None) == (not eligible_names),
                "Best is null exactly when no eligible NGO exists",
            )
            if eligible_names:
                check(
                    result["candidates"][0]["rank"]
                    == result["best_candidate"]["rank"]
                    == 1,
                    "Single-candidate response starts at rank one",
                )
    check(
        database_snapshot(connection) == prepared,
        "Single and empty scenarios restore their fixture changes",
    )


def verify_rejections(connection, donation_id, donor_id):
    section("3. REAL STORED PREDICTION AND ELIGIBILITY REJECTIONS")

    def invalid_case(message, change, error_type=ConflictError):
        with fixture_case():
            change()
            db.session.flush()
            before = database_snapshot(connection)
            with read_only_matching(connection):
                expect_error(
                    lambda: matching.match_donation(donation_id), error_type, message
                )
            check(
                database_snapshot(connection) == before,
                f"Rejected match is read-only: {message}",
            )

    def donation():
        return db.session.get(Donation, donation_id)

    def predictions():
        return db.session.scalars(
            select(UrgencyPrediction)
            .join(DonationItem)
            .where(DonationItem.donation_id == donation_id)
        ).all()

    invalid_case(
        "Invalid donation status", lambda: setattr(donation(), "status", "CREATED")
    )
    invalid_case(
        "Expired pickup deadline",
        lambda: setattr(
            donation(), "pickup_deadline", datetime.now(UTC) - timedelta(minutes=1)
        ),
    )
    invalid_case(
        "Expired food item",
        lambda: setattr(
            donation().items[0],
            "usable_until",
            datetime.now(UTC) - timedelta(minutes=1),
        ),
    )
    invalid_case(
        "Missing urgency predictions",
        lambda: [db.session.delete(p) for p in predictions()],
    )
    invalid_case(
        "Incomplete urgency batch", lambda: db.session.delete(predictions()[0])
    )
    invalid_case(
        "Stale urgency after deadline change",
        lambda: setattr(
            donation(), "pickup_deadline", datetime.now(UTC) + timedelta(hours=3)
        ),
    )
    invalid_case(
        "Unsupported stored urgency version",
        lambda: setattr(
            predictions()[0], "model_version", "unsupported-verification-version"
        ),
    )

    def ineligible_prediction():
        prediction = predictions()[0]
        prediction.eligibility_status = "REJECTED"
        prediction.urgency_level = prediction.confidence = prediction.probabilities = (
            None
        )

    invalid_case("Stored ineligible food rejected", ineligible_prediction)
    invalid_case(
        "Real model rejects insufficient remaining food time",
        lambda: setattr(
            donation().items[0],
            "usable_until",
            datetime.now(UTC) + timedelta(minutes=1),
        ),
    )
    invalid_case(
        "Unverified donor",
        lambda: setattr(db.session.get(DonorProfile, donor_id), "is_verified", False),
        ForbiddenError,
    )
    invalid_case(
        "Inactive donor account",
        lambda: setattr(
            db.session.get(User, db.session.get(DonorProfile, donor_id).user_id),
            "is_active",
            False,
        ),
        ForbiddenError,
    )
    with read_only_matching(connection):
        expect_error(
            lambda: matching.match_donation(uuid4()),
            NotFoundError,
            "Unknown donation rejected",
        )
        expect_error(
            lambda: matching.match_donation(donation_id, radius_km=0),
            ValidationError,
            "Invalid search radius rejected",
        )
        expect_error(
            lambda: matching.match_donation(donation_id, candidate_limit=0),
            ValidationError,
            "Invalid candidate limit rejected",
        )


def verify_postgresql():
    with temporary_database() as connection:
        donation_id, donor_id, profile_ids = create_fixtures()
        verify_pipeline(connection, donation_id, profile_ids)
        verify_rejections(connection, donation_id, donor_id)
        with fixture_case(), read_only_matching(connection):
            expect_error(
                db.session.commit,
                AssertionError,
                "Read-only guard detects a session commit",
            )
            expect_error(
                lambda: db.session.execute(
                    User.__table__.update()
                    .where(User.id == uuid4())
                    .values(is_active=False)
                ),
                AssertionError,
                "Read-only guard detects SQL writes before execution",
            )
    section("4. FAILURE-PATH ROLLBACK AND CONFIGURATION RESTORATION")
    try:
        with temporary_database():
            fixture = User(
                full_name="Temporary failure-path verifier",
                role="NGO",
                email=f"failure-{uuid4().hex}@foodbridge.example",
                password_hash="unused-verification-fixture",
            )
            db.session.add(fixture)
            db.session.commit()  # Releases only our savepoint, never the outer transaction.
            raise RuntimeError("Intentional verification failure")
    except RuntimeError as exc:
        if str(exc) != "Intentional verification failure":
            raise
        check(
            True,
            "Intentional verification exception cleaned up committed savepoint fixtures",
        )


def main():
    global passed, failed
    passed = failed = 0
    functional = (0, 0)
    try:
        verify_functional()
        functional = (passed, failed)
        app = create_app(config_overrides={"LOG_LEVEL": "WARNING"})
        with app.app_context():
            verify_postgresql()
    except (SQLAlchemyError, RuntimeError, AssertionError) as exc:
        # Avoid printing driver exceptions containing private connection information.
        check(
            False,
            f"Verification aborted: {type(exc).__name__}; inspect the last section",
        )
    section("FINAL MATCHING ENGINE VERIFICATION")
    print(f"Functional: {functional[0]} passed, {functional[1]} failed")
    print(
        f"PostgreSQL: {passed - functional[0]} passed, {failed - functional[1]} failed"
    )
    print(f"Passed: {passed}\nFailed: {failed}\nTotal:  {passed + failed}")
    if failed == 0:
        print("STATUS: MATCHING_ENGINE_VERIFIED")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
