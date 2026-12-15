"""Read-only administrative aggregates and IST calendar reports."""

from datetime import UTC, datetime, time, timedelta

from sqlalchemy import Date, Numeric, case, cast, distinct, func, select

from app.extensions import db
from app.ml.features import IST
from app.models import (
    AgentExecution,
    Allocation,
    AllocationItem,
    DeliveryTask,
    Donation,
    DonationItem,
    DonationStatus,
    DonorProfile,
    NGOProfile,
    User,
    UserRole,
    VolunteerProfile,
)
from app.modules.agents.history import AGENT_NAMES, ERRORS, STATUSES
from app.modules.delivery.models import ACTIVE_DELIVERY_STATUSES, DELIVERY_STATUSES
from app.modules.delivery.services import active_delivery_exists
from app.modules.predictions.demand_history import get_local_date


def _groups(column, allowed, *conditions):
    values = dict(
        db.session.execute(
            select(column, func.count()).where(*conditions).group_by(column)
        ).all()
    )
    return {key: values.get(key, 0) for key in allowed}


def _count(model, *conditions):
    return db.session.scalar(select(func.count()).select_from(model).where(*conditions))


def _percent(numerator, denominator):
    return round(numerator * 100 / denominator, 2) if denominator else None


def _receipt():
    return (
        (Allocation.status == "COMPLETED")
        & (DeliveryTask.status == "CONFIRMED")
        & DeliveryTask.confirmed_at.is_not(None)
    )


def _volunteer_counts():
    active = active_delivery_exists(VolunteerProfile.id)
    available, assigned = db.session.execute(
        select(
            func.count().filter(
                User.is_active,
                VolunteerProfile.is_verified,
                VolunteerProfile.is_available,
                ~active,
            ),
            func.count().filter(active),
        )
        .select_from(VolunteerProfile)
        .join(User, User.id == VolunteerProfile.user_id)
    ).one()
    return {"available": available, "assigned": assigned}


def user_statistics() -> dict:
    active, inactive = db.session.execute(
        select(
            func.count().filter(User.is_active), func.count().filter(~User.is_active)
        )
    ).one()
    profiles = {}
    for name, model in (
        ("DONOR", DonorProfile),
        ("NGO", NGOProfile),
        ("VOLUNTEER", VolunteerProfile),
    ):
        verified, unverified, pending = db.session.execute(
            select(
                func.count().filter(model.is_verified),
                func.count().filter(~model.is_verified),
                func.count().filter(
                    ~model.is_verified, User.is_active, User.role == name
                ),
            )
            .select_from(model)
            .join(User, User.id == model.user_id)
        ).one()
        profiles[name] = {
            "verified": verified,
            "unverified": unverified,
            "pending": pending,
        }
    ngos = db.session.scalar(
        select(func.count())
        .select_from(NGOProfile)
        .join(User, User.id == NGOProfile.user_id)
        .where(NGOProfile.is_verified, NGOProfile.is_active, User.is_active)
    )
    return {
        "total": active + inactive,
        "active": active,
        "inactive": inactive,
        "by_role": _groups(User.role, [role.value for role in UserRole]),
        "profiles": profiles,
        "volunteers": _volunteer_counts(),
        "active_verified_ngos": ngos,
    }


def _food_totals(*criteria):
    """Separate source and reservation queries avoid multiplying donation items."""
    donated = db.session.execute(
        select(func.sum(DonationItem.meal_count), func.sum(DonationItem.quantity_kg))
        .join(Donation, Donation.id == DonationItem.donation_id)
        .where(*criteria)
    ).one()
    confirmed = _receipt()
    allocated_meals, allocated_kg, received_meals, received_kg = db.session.execute(
        select(
            func.sum(AllocationItem.allocated_meals),
            func.sum(AllocationItem.allocated_quantity_kg),
            func.sum(AllocationItem.allocated_meals).filter(confirmed),
            func.sum(AllocationItem.allocated_quantity_kg).filter(confirmed),
        )
        .join(Allocation, Allocation.id == AllocationItem.allocation_id)
        .join(Donation, Donation.id == Allocation.donation_id)
        .outerjoin(DeliveryTask, DeliveryTask.allocation_id == Allocation.id)
        .where(*criteria)
    ).one()
    meals, kg = (value or 0 for value in donated)
    allocated_meals, allocated_kg = allocated_meals or 0, allocated_kg or 0
    return {
        "donated_meals": meals,
        "donated_kg": f"{kg:.2f}",
        "allocated_meals": allocated_meals,
        "allocated_kg": f"{allocated_kg:.2f}",
        "confirmed_meals": received_meals or 0,
        "confirmed_kg": f"{received_kg or 0:.2f}",
        "unallocated_meals": meals - allocated_meals,
        "unallocated_kg": f"{kg - allocated_kg:.2f}",
    }


def _token_sum(key):
    value = AgentExecution.token_usage[key].as_string()
    return func.coalesce(
        func.sum(
            case((value.op("~")(r"^[0-9]{1,12}$"), cast(value, Numeric)), else_=0)
        ),
        0,
    )


def agent_report() -> dict:
    """Report recorded execution rows separately from workflow parents."""
    by_status = _groups(AgentExecution.status, STATUSES)
    workflow = _groups(
        AgentExecution.status, STATUSES, AgentExecution.action == "workflow"
    )
    rows = db.session.execute(
        select(AgentExecution.agent_name, AgentExecution.status, func.count()).group_by(
            AgentExecution.agent_name, AgentExecution.status
        )
    )
    by_agent = {}
    for name, status, number in rows:
        key = name if name in AGENT_NAMES else "UNKNOWN"
        counts = by_agent.setdefault(key, dict.fromkeys(STATUSES, 0))
        counts[status] += number
    # Tool rows have no provider usage. Sum workflow records independently.
    mean, prompt, completion = db.session.execute(
        select(
            func.avg(AgentExecution.execution_time_ms),
            _token_sum("prompt_tokens"),
            _token_sum("completion_tokens"),
        ).where(AgentExecution.status != "RUNNING")
    ).one()
    failures = {}
    for category, count in db.session.execute(
        select(AgentExecution.error_category, func.count())
        .where(AgentExecution.status == "FAILED")
        .group_by(AgentExecution.error_category)
    ):
        key = category if category in ERRORS else "UNKNOWN_ERROR"
        failures[key] = failures.get(key, 0) + count
    finished = sum(by_status[key] for key in ("COMPLETED", "FAILED", "BLOCKED"))
    return {
        "total": sum(by_status.values()),
        "workflow_total": sum(workflow.values()),
        "tool_action_total": sum(by_status.values()) - sum(workflow.values()),
        "by_status": by_status,
        "workflows_by_status": workflow,
        "by_agent": by_agent,
        "successful": by_status["COMPLETED"],
        "failed": by_status["FAILED"],
        "success_rate_percent": _percent(by_status["COMPLETED"], finished),
        "failure_rate_percent": _percent(by_status["FAILED"], finished),
        "rate_denominator": "terminal execution records including blocked",
        "average_execution_ms": round(float(mean), 2) if mean is not None else None,
        "recorded_input_tokens": int(prompt),
        "recorded_output_tokens": int(completion),
        "failure_categories": failures,
    }


def logistics_report() -> dict:
    statuses = _groups(DeliveryTask.status, DELIVERY_STATUSES)
    valid = (
        DeliveryTask.status == "CONFIRMED",
        DeliveryTask.picked_up_at.is_not(None),
        DeliveryTask.delivered_at >= DeliveryTask.picked_up_at,
    )
    pickup_elapsed, delivery_elapsed = db.session.execute(
        select(
            func.avg(
                func.extract(
                    "epoch", DeliveryTask.picked_up_at - DeliveryTask.assigned_at
                )
            ).filter(DeliveryTask.picked_up_at >= DeliveryTask.assigned_at),
            func.avg(
                func.extract(
                    "epoch", DeliveryTask.delivered_at - DeliveryTask.picked_up_at
                )
            ),
        ).where(*valid)
    ).one()
    confirmed = statuses["CONFIRMED"]
    failed = statuses["FAILED"]
    return {
        "by_status": statuses,
        "active_assignments": sum(statuses[s] for s in ACTIVE_DELIVERY_STATUSES),
        "confirmed_receipts": confirmed,
        "failed_deliveries": failed,
        "volunteers": _volunteer_counts(),
        "unresolved_post_pickup_failures": _count(
            DeliveryTask,
            DeliveryTask.status == "FAILED",
            DeliveryTask.picked_up_at.is_not(None),
            DeliveryTask.allocation_id.in_(
                select(Allocation.id).where(Allocation.status == "IN_DELIVERY")
            ),
        ),
        "success_rate_percent": _percent(confirmed, confirmed + failed),
        "rate_denominator": "confirmed plus failed delivery tasks",
        "average_assignment_to_pickup_seconds": round(float(pickup_elapsed), 2)
        if pickup_elapsed is not None
        else None,
        "average_pickup_to_delivery_seconds": round(float(delivery_elapsed), 2)
        if delivery_elapsed is not None
        else None,
    }


def dashboard_summary() -> dict:
    donations = _groups(Donation.status, [status.value for status in DonationStatus])
    return {
        "users": user_statistics(),
        "donations": {
            "total": sum(donations.values()),
            "by_status": donations,
            **_food_totals(),
        },
        "logistics": logistics_report(),
        "agents": agent_report(),
    }


def _window(filters):
    end = filters.get("end_date", get_local_date())
    start = filters.get("start_date", end - timedelta(days=29))
    return (
        start,
        end,
        datetime.combine(start, time.min, IST).astimezone(UTC),
        datetime.combine(end + timedelta(days=1), time.min, IST).astimezone(UTC),
    )


def dashboard_trends(filters: dict) -> dict:
    start, end, lower, upper = _window(filters)
    buckets = {
        start + timedelta(days=offset): dict.fromkeys(
            (
                "new_users",
                "donations_created",
                "meals_donated",
                "meals_confirmed",
                "deliveries_confirmed",
            ),
            0,
        )
        for offset in range((end - start).days + 1)
    }
    for name, timestamp, statement in (
        ("new_users", User.created_at, select(func.count()).select_from(User)),
        (
            "donations_created",
            Donation.created_at,
            select(func.count()).select_from(Donation),
        ),
        (
            "meals_donated",
            Donation.created_at,
            select(func.sum(DonationItem.meal_count)).join(
                Donation, Donation.id == DonationItem.donation_id
            ),
        ),
        (
            "deliveries_confirmed",
            DeliveryTask.confirmed_at,
            select(func.count())
            .select_from(DeliveryTask)
            .where(DeliveryTask.status == "CONFIRMED"),
        ),
        (
            "meals_confirmed",
            DeliveryTask.confirmed_at,
            select(func.sum(AllocationItem.allocated_meals))
            .join(Allocation, Allocation.id == AllocationItem.allocation_id)
            .join(DeliveryTask, DeliveryTask.allocation_id == Allocation.id)
            .where(
                DeliveryTask.status == "CONFIRMED", Allocation.status == "COMPLETED"
            ),
        ),
    ):
        local_day = cast(func.timezone("Asia/Kolkata", timestamp), Date)
        for value, day in db.session.execute(
            statement.add_columns(local_day)
            .where(timestamp >= lower, timestamp < upper)
            .group_by(local_day)
        ):
            buckets[day][name] = value
    return {
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "timezone": "Asia/Kolkata",
        "days": [
            {"date": day.isoformat(), **counts} for day, counts in buckets.items()
        ],
    }


def impact_report(filters: dict) -> dict:
    """Report a donation-creation cohort and separate receipt-event trends."""
    _, _, lower, upper = _window(filters)
    cohort = (Donation.created_at >= lower, Donation.created_at < upper)
    stats = _food_totals(*cohort)
    donors = db.session.scalar(
        select(func.count(distinct(Donation.donor_id))).where(*cohort)
    )
    ngos, receiving_ngos = db.session.execute(
        select(
            func.count(distinct(Allocation.ngo_id)),
            func.count(distinct(Allocation.ngo_id)).filter(_receipt()),
        )
        .join(Donation, Donation.id == Allocation.donation_id)
        .outerjoin(DeliveryTask, DeliveryTask.allocation_id == Allocation.id)
        .where(*cohort)
    ).one()
    categories = db.session.execute(
        select(
            DonationItem.food_category,
            func.sum(DonationItem.meal_count),
            func.sum(DonationItem.quantity_kg),
        )
        .join(Donation, Donation.id == DonationItem.donation_id)
        .where(*cohort)
        .group_by(DonationItem.food_category)
        .order_by(DonationItem.food_category)
    )
    amounts = {
        row[0]: row[1:]
        for row in db.session.execute(
            select(
                DonationItem.food_category,
                func.sum(AllocationItem.allocated_meals),
                func.sum(AllocationItem.allocated_quantity_kg),
                func.sum(AllocationItem.allocated_meals).filter(_receipt()),
                func.sum(AllocationItem.allocated_quantity_kg).filter(_receipt()),
            )
            .join(AllocationItem, AllocationItem.donation_item_id == DonationItem.id)
            .join(Allocation, Allocation.id == AllocationItem.allocation_id)
            .join(Donation, Donation.id == DonationItem.donation_id)
            .outerjoin(DeliveryTask, DeliveryTask.allocation_id == Allocation.id)
            .where(*cohort)
            .group_by(DonationItem.food_category)
        )
    }
    breakdown = []
    for category, meals, kg in categories:
        allocated, allocated_kg, confirmed, confirmed_kg = (
            value or 0 for value in amounts.get(category, (0, 0, 0, 0))
        )
        breakdown.append(
            {
                "food_category": category,
                "donated_meals": meals,
                "donated_kg": f"{kg:.2f}",
                "allocated_meals": allocated,
                "allocated_kg": f"{allocated_kg:.2f}",
                "confirmed_meals": confirmed,
                "confirmed_kg": f"{confirmed_kg:.2f}",
                "unallocated_meals": meals - allocated,
                "unallocated_kg": f"{kg - allocated_kg:.2f}",
            }
        )
    return {
        **stats,
        "participating_donors": donors,
        "allocated_ngos": ngos,
        "receiving_ngos": receiving_ngos,
        "allocation_coverage_percent": _percent(
            stats["allocated_meals"], stats["donated_meals"]
        ),
        "confirmed_redistribution_percent": _percent(
            stats["confirmed_meals"], stats["donated_meals"]
        ),
        "cohort_basis": "donation creation date in IST, with current allocation and receipt outcomes",
        "allocation_basis": "all recorded allocations including expired or failed commitments; source food is not returned",
        "trend_receipt_basis": "receipt confirmation date in IST, independent of donation cohort",
        "food_categories": breakdown,
        "trends": dashboard_trends(filters),
    }
