"""Read-only operational exceptions with a single paginated SQL union."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import (
    BigInteger,
    String,
    case,
    cast,
    column,
    func,
    literal,
    select,
    table,
    union_all,
)
from sqlalchemy.dialects.postgresql import BIT

from app.extensions import db
from app.models import AgentExecution, Allocation, DeliveryTask, Donation, DonationItem
from app.modules.agents.orchestrator import WORKFLOW_SECONDS
from app.modules.donations.lifecycle import PRE_PICKUP_STATUSES

EXCEPTION_TYPES = (
    "EXPIRED_DONATION",
    "UNASSIGNED_ACCEPTED_ALLOCATION",
    "EXPIRED_PENDING_ALLOCATION",
    "FAILED_DELIVERY",
    "UNRESOLVED_CUSTODY",
    "ABANDONED_WORKFLOW",
    "POTENTIALLY_STALLED_WORKFLOW",
)


def _advisory_lock_present():
    # PostgreSQL exposes this project's bigint advisory key as two unsigned halves.
    locks = table(
        "pg_locks",
        column("locktype"),
        column("classid"),
        column("objid"),
        column("objsubid"),
        column("granted"),
        column("database"),
        schema="pg_catalog",
    )
    databases = table(
        "pg_database", column("oid"), column("datname"), schema="pg_catalog"
    )
    value = func.replace(cast(AgentExecution.donation_id, String), "-", "")
    high, low = (
        cast(cast(func.concat("x", func.substr(value, start, 8)), BIT(32)), BigInteger)
        for start in (1, 9)
    )
    return (
        select(1)
        .select_from(locks)
        .where(
            locks.c.locktype == "advisory",
            locks.c.objsubid == 1,
            locks.c.granted,
            cast(locks.c.classid, BigInteger) == high,
            cast(locks.c.objid, BigInteger) == low,
            locks.c.database
            == select(databases.c.oid)
            .where(databases.c.datname == func.current_database())
            .scalar_subquery(),
        )
        .exists()
    )


def list_exceptions(filters: dict) -> dict:
    now = datetime.now(UTC)
    expired = (Donation.pickup_deadline <= now) | select(DonationItem.id).where(
        DonationItem.donation_id == Donation.id, DonationItem.usable_until <= now
    ).exists()
    failed_kind = case(
        (
            (DeliveryTask.picked_up_at.is_not(None))
            & (Allocation.status == "IN_DELIVERY"),
            "UNRESOLVED_CUSTODY",
        ),
        else_="FAILED_DELIVERY",
    )

    def entry(category, identity, donation, time):
        return select(
            category.label("category"),
            identity.label("resource_id"),
            donation.label("donation_id"),
            time.label("recorded_at"),
        )

    def fixed(category, identity, donation, time):
        return entry(literal(category), identity, donation, time)

    workflow_kind = case(
        (AgentExecution.error_category == "ABANDONED_EXECUTION", "ABANDONED_WORKFLOW"),
        else_="POTENTIALLY_STALLED_WORKFLOW",
    )
    rows = union_all(
        fixed(
            "EXPIRED_DONATION", Donation.id, Donation.id, Donation.pickup_deadline
        ).where(
            Donation.status.in_([state.value for state in PRE_PICKUP_STATUSES]), expired
        ),
        fixed(
            "UNASSIGNED_ACCEPTED_ALLOCATION",
            Allocation.id,
            Allocation.donation_id,
            Allocation.accepted_at,
        ).where(
            Allocation.status == "ACCEPTED",
            ~select(DeliveryTask.id)
            .where(DeliveryTask.allocation_id == Allocation.id)
            .exists(),
        ),
        fixed(
            "EXPIRED_PENDING_ALLOCATION",
            Allocation.id,
            Allocation.donation_id,
            Donation.pickup_deadline,
        )
        .join(Donation, Donation.id == Allocation.donation_id)
        .where(
            Allocation.status == "PENDING", (Donation.status == "EXPIRED") | expired
        ),
        entry(
            failed_kind,
            DeliveryTask.id,
            Allocation.donation_id,
            DeliveryTask.updated_at,
        )
        .join(Allocation, Allocation.id == DeliveryTask.allocation_id)
        .where(DeliveryTask.status == "FAILED"),
        entry(
            workflow_kind,
            AgentExecution.id,
            AgentExecution.donation_id,
            AgentExecution.updated_at,
        ).where(
            AgentExecution.action == "workflow",
            (
                (AgentExecution.error_category == "ABANDONED_EXECUTION")
                & (AgentExecution.status != "RUNNING")
            )
            | (
                (AgentExecution.status == "RUNNING")
                & (
                    AgentExecution.created_at
                    < now - timedelta(seconds=WORKFLOW_SECONDS)
                )
                & ~_advisory_lock_present()
            ),
        ),
    ).subquery()
    # Flask-SQLAlchemy pagination is designed for ORM scalar entities. These are SQL rows.
    query = select(rows)
    if "category" in filters:
        query = query.where(rows.c.category == filters["category"])
    page, per_page = filters.get("page", 1), filters.get("per_page", 20)
    total = db.session.scalar(select(func.count()).select_from(query.subquery()))
    selected = db.session.execute(
        query.order_by(
            rows.c.recorded_at.desc().nulls_last(), rows.c.category, rows.c.resource_id
        )
        .limit(per_page)
        .offset((page - 1) * per_page)
    )
    return {
        "exceptions": [
            {
                "category": row.category,
                "resource_id": str(row.resource_id),
                "donation_id": str(row.donation_id) if row.donation_id else None,
                "recorded_at": row.recorded_at.isoformat() if row.recorded_at else None,
            }
            for row in selected
        ],
        "pagination": {
            "page": page,
            "per_page": per_page,
            "total": total,
            "total_pages": (total + per_page - 1) // per_page,
        },
    }
