"""HTTP validation and read scopes on SQLite; real writer tests use PostGIS."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from flask_jwt_extended import create_access_token

from app.extensions import db
from app.models import (
    Allocation,
    AllocationItem,
    Donation,
    DonationItem,
    DonorProfile,
    NGOProfile,
    User,
)

pytestmark = pytest.mark.api
PREFIX = "/api/v1/allocations"


@pytest.fixture
def allocation_data(app):
    with app.app_context():
        for model in (
            User,
            DonorProfile,
            NGOProfile,
            Donation,
            DonationItem,
            Allocation,
            AllocationItem,
        ):
            model.__table__.create(db.engine)
        users = {}
        for name, role in (
            ("donor", "DONOR"),
            ("other-donor", "DONOR"),
            ("ngo", "NGO"),
            ("other-ngo", "NGO"),
            ("admin", "ADMIN"),
            ("volunteer", "VOLUNTEER"),
            ("inactive", "DONOR"),
        ):
            users[name] = User(
                full_name=name,
                email=f"{name}@foodbridge.example",
                role=role,
                password_hash="unused-test-fixture",
                is_active=name != "inactive",
            )
            db.session.add(users[name])
        db.session.flush()
        donor = DonorProfile(
            user_id=users["donor"].id,
            donor_type="restaurant",
            organization_name="Fixture",
            is_verified=True,
        )
        other = DonorProfile(
            user_id=users["other-donor"].id,
            donor_type="restaurant",
            organization_name="Other fixture",
            is_verified=True,
        )
        ngo = NGOProfile(
            user_id=users["ngo"].id,
            organization_name="Assigned fixture",
            ngo_type="community_kitchen",
            beneficiary_group="general",
            current_beneficiaries=10,
            daily_capacity_meals=20,
            accepted_food_categories=["vegetarian"],
            is_verified=True,
            is_active=True,
        )
        other_ngo = NGOProfile(
            user_id=users["other-ngo"].id,
            organization_name="Other NGO",
            ngo_type="community_kitchen",
            beneficiary_group="general",
            current_beneficiaries=10,
            daily_capacity_meals=20,
            accepted_food_categories=["vegetarian"],
            is_verified=True,
            is_active=True,
        )
        db.session.add_all([donor, other, ngo, other_ngo])
        db.session.flush()
        now = datetime.now(UTC)
        donation = Donation(
            donor_id=donor.id,
            pickup_address_id=uuid4(),
            status="ALLOCATED",
            pickup_deadline=now + timedelta(hours=2),
        )
        item = DonationItem(
            food_type="rice_based",
            food_category="vegetarian",
            meal_count=10,
            quantity_kg=Decimal("2.50"),
            prepared_at=now - timedelta(hours=1),
            usable_until=now + timedelta(hours=4),
            storage_condition="insulated",
            packaging_type="sealed",
        )
        donation.items.append(item)
        db.session.add(donation)
        db.session.flush()
        allocation = Allocation(
            donation_id=donation.id,
            ngo_id=ngo.id,
            status="PENDING",
            matching_score=0.8,
            distance_km=2.0,
        )
        allocation.items.append(
            AllocationItem(
                donation_item_id=item.id,
                allocated_meals=5,
                allocated_quantity_kg=Decimal("1.25"),
            )
        )
        db.session.add(allocation)
        db.session.commit()
        headers = {
            name: {
                "Authorization": f"Bearer {create_access_token(identity=str(user.id))}"
            }
            for name, user in users.items()
        }
        return {
            "headers": headers,
            "allocation_id": str(allocation.id),
            "donation_id": str(donation.id),
        }


@pytest.mark.parametrize(
    "method,path",
    [
        ("GET", ""),
        ("GET", "/00000000-0000-0000-0000-000000000001"),
        ("POST", "/donations/00000000-0000-0000-0000-000000000001"),
    ],
)
def test_allocation_authentication_required(client, method, path):
    assert client.open(PREFIX + path, method=method).status_code == 401


@pytest.mark.parametrize(
    "role,expected",
    [
        ("donor", 200),
        ("ngo", 200),
        ("admin", 200),
        ("other-donor", 404),
        ("other-ngo", 404),
        ("volunteer", 403),
        ("inactive", 403),
    ],
)
def test_allocation_detail_authorization(client, allocation_data, role, expected):
    response = client.get(
        f"{PREFIX}/{allocation_data['allocation_id']}",
        headers=allocation_data["headers"][role],
    )
    assert response.status_code == expected
    if expected == 200:
        data = response.get_json()["data"]
        assert data["allocated_quantity_kg"] == "1.25" and data["status"] == "PENDING"
        assert "password_hash" not in str(data) and "email" not in data


@pytest.mark.parametrize(
    "query",
    [
        "?page=0",
        "?per_page=101",
        "?page=1&page=2",
        "?status=UNKNOWN",
        "?ngo_id=bad",
        "?unknown=1",
    ],
)
def test_allocation_list_validation(client, allocation_data, query):
    assert (
        client.get(
            PREFIX + query, headers=allocation_data["headers"]["donor"]
        ).status_code
        == 422
    )


def test_scoped_lists_and_donation_results(client, allocation_data):
    for name, expected in (
        ("donor", 1),
        ("ngo", 1),
        ("admin", 1),
        ("other-donor", 0),
        ("other-ngo", 0),
    ):
        data = client.get(PREFIX, headers=allocation_data["headers"][name]).get_json()[
            "data"
        ]
        assert data["pagination"]["total"] == expected
    data = client.get(
        f"{PREFIX}/donations/{allocation_data['donation_id']}",
        headers=allocation_data["headers"]["ngo"],
    ).get_json()["data"]
    assert len(data["allocations"]) == 1


@pytest.mark.parametrize(
    "body",
    [
        {"radius_km": True},
        {"radius_km": 0},
        {"candidate_limit": True},
        {"candidate_limit": 101},
        {"ngo_id": "forbidden"},
        [],
    ],
)
def test_initial_allocation_body_validation(client, allocation_data, body):
    response = client.post(
        f"{PREFIX}/donations/{allocation_data['donation_id']}",
        json=body,
        headers=allocation_data["headers"]["donor"],
    )
    assert response.status_code == 422


@pytest.mark.parametrize("operation", ["accept", "reject"])
def test_response_body_cannot_set_status(client, allocation_data, operation):
    response = client.post(
        f"{PREFIX}/{allocation_data['allocation_id']}/{operation}",
        json={"status": "ACCEPTED"},
        headers=allocation_data["headers"]["ngo"],
    )
    assert response.status_code == 422
