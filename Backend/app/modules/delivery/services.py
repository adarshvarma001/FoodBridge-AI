"""Authorized PostGIS assignment and atomic delivery lifecycle operations."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import aliased

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError
from app.extensions import db
from app.models import (
    Address,
    Allocation,
    DeliveryEvent,
    DeliveryTask,
    Donation,
    DonorProfile,
    NGOInventory,
    NGOProfile,
    User,
    VolunteerProfile,
)
from app.modules.allocation import matching
from app.modules.allocation.services import (
    _allocation_payloads,
    _allocation_scope,
    _lock_donation_for_allocation,
    _rollback_allocation,
    resolve_remaining_donation_supply,
)
from app.modules.delivery.models import ACTIVE_DELIVERY_STATUSES
from app.modules.donations.lifecycle import is_donation_expired, transition_donation
from app.modules.locations.services import serialize_address
from app.modules.notifications.donation_events import transition_with_notification
from app.modules.notifications.services import create_notification, create_notifications

SUPPORTED_VEHICLES = frozenset(
    {"bicycle", "two_wheeler", "three_wheeler", "car", "van", "truck"}
)
PICKUP_STATES = {"ACCEPTED", "VOLUNTEER_ASSIGNED", "PICKED_UP", "IN_TRANSIT"}
PROGRESS = (
    "ACCEPTED",
    "VOLUNTEER_ASSIGNED",
    "PICKED_UP",
    "IN_TRANSIT",
    "DELIVERED",
    "COMPLETED",
)
TASK_PROGRESS = dict(
    zip(
        ("ASSIGNED", "PICKED_UP", "IN_TRANSIT", "DELIVERED", "CONFIRMED"),
        range(1, 6),
        strict=True,
    )
)


def _allocation(allocation_id, *, lock=False):
    donation_id = db.session.scalar(
        select(Allocation.donation_id).where(Allocation.id == allocation_id)
    )
    if donation_id is None:
        raise NotFoundError("Allocation not found.")
    donation = (
        _lock_donation_for_allocation(donation_id)
        if lock
        else db.session.get(Donation, donation_id, populate_existing=True)
    )
    allocation = db.session.get(Allocation, allocation_id, populate_existing=True)
    return allocation, donation


def _dispatcher(actor, donation):
    user, profile = _allocation_scope(actor)
    if user.role == "ADMIN":
        return
    if user.role != "DONOR":
        raise ForbiddenError("Only the donor or an admin can dispatch food.")
    if profile.id != donation.donor_id:
        raise NotFoundError("Allocation not found.")


def _accepted(donation):
    return db.session.scalars(
        select(Allocation)
        .where(
            Allocation.donation_id == donation.id,
            Allocation.accepted_at.is_not(None),
        )
        .execution_options(populate_existing=True)
    ).all()


def _source_items(allocation, donation):
    sources = {item.id: item for item in donation.items}
    if not allocation.items:
        raise ConflictError("Allocation has no food items.")
    result = []
    for line in allocation.items:
        source = sources.get(line.donation_item_id)
        if (
            source is None
            or line.allocated_meals <= 0
            or not (Decimal(0) < line.allocated_quantity_kg <= source.quantity_kg)
            or line.allocated_meals > source.meal_count
        ):
            raise ConflictError("Allocation item ownership or quantity is invalid.")
        result.append((line, source))
    return result


def _pickup_eligible(allocation, donation):
    if allocation.status != "ACCEPTED" or donation.status not in PICKUP_STATES:
        raise ConflictError("The NGO acceptance phase must settle before dispatch.")
    if is_donation_expired(donation) or donation.pickup_deadline <= datetime.now(UTC):
        raise ConflictError("Food has expired before pickup.")
    if any(
        source.usable_until <= datetime.now(UTC)
        for _, source in _source_items(allocation, donation)
    ):
        raise ConflictError("Allocated food has expired.")
    matching.validate_matching_donor(donation)
    matching.resolve_matching_urgency(donation)
    matching.validate_current_food_eligibility(donation)
    ngo = db.session.get(NGOProfile, allocation.ngo_id, populate_existing=True)
    if (
        ngo is None
        or not ngo.is_active
        or not ngo.is_verified
        or any(
            source.food_category not in ngo.accepted_food_categories
            for _, source in _source_items(allocation, donation)
        )
    ):
        raise ConflictError("The recipient is no longer eligible for this food.")


def _lock_ngo(ngo_id):
    return db.session.scalar(
        select(NGOProfile)
        .where(NGOProfile.id == ngo_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def active_delivery_exists(volunteer_id: UUID):
    return (
        select(DeliveryTask.id)
        .where(
            DeliveryTask.volunteer_id == volunteer_id,
            DeliveryTask.status.in_(ACTIVE_DELIVERY_STATUSES),
        )
        .exists()
    )


def _candidate_rows(allocation, donation, volunteer_id=None):
    weight = sum(
        (line.allocated_quantity_kg for line, _ in _source_items(allocation, donation)),
        Decimal(0),
    )
    pickup, destination = aliased(Address), aliased(Address)
    approach = func.ST_Distance(VolunteerProfile.current_location, pickup.location)
    onward = func.ST_Distance(pickup.location, destination.location)
    statement = (
        select(
            VolunteerProfile.id,
            VolunteerProfile.vehicle_type,
            VolunteerProfile.vehicle_capacity_kg,
            approach,
            onward,
        )
        .join(User, User.id == VolunteerProfile.user_id)
        .join(pickup, pickup.id == donation.pickup_address_id)
        .join(NGOProfile, NGOProfile.id == allocation.ngo_id)
        .join(destination, destination.id == NGOProfile.address_id)
        .where(
            User.role == "VOLUNTEER",
            User.is_active,
            VolunteerProfile.is_verified,
            VolunteerProfile.is_available,
            VolunteerProfile.current_location.is_not(None),
            pickup.location.is_not(None),
            destination.location.is_not(None),
            approach.is_not(None),
            onward.is_not(None),
            VolunteerProfile.vehicle_type.in_(SUPPORTED_VEHICLES),
            VolunteerProfile.vehicle_capacity_kg >= weight,
            VolunteerProfile.vehicle_capacity_kg <= Decimal("99999999.99"),
            ~active_delivery_exists(VolunteerProfile.id),
        )
        .order_by(approach, VolunteerProfile.id)
    )
    if volunteer_id is not None:
        statement = statement.where(VolunteerProfile.id == volunteer_id)
    return db.session.execute(statement.limit(50)).all()


def discover_volunteers(actor: User, allocation_id: UUID) -> dict:
    allocation, donation = _allocation(allocation_id)
    _dispatcher(actor, donation)
    _pickup_eligible(allocation, donation)
    candidates = [
        {
            "volunteer_id": str(identity),
            "vehicle_type": vehicle,
            "capacity_kg": str(capacity),
            "volunteer_to_pickup_km": round(approach / 1000, 6),
            "pickup_to_ngo_km": round(onward / 1000, 6),
        }
        for identity, vehicle, capacity, approach, onward in _candidate_rows(
            allocation, donation
        )
    ]
    return {
        "outcome": "READY" if candidates else "BLOCKED",
        "candidates": candidates,
        "reason": None if candidates else "NO_ELIGIBLE_VOLUNTEER",
    }


def _lock_volunteers(identities):
    db.session.scalars(
        select(VolunteerProfile)
        .where(VolunteerProfile.id.in_(identities))
        .order_by(VolunteerProfile.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()


def _task_for(allocation_id):
    return db.session.scalar(
        select(DeliveryTask)
        .where(DeliveryTask.allocation_id == allocation_id)
        .execution_options(populate_existing=True)
    )


def _event(task, remarks=None):
    task.events.append(
        DeliveryEvent(status=task.status, remarks=remarks, created_at=datetime.now(UTC))
    )


def _aggregate(donation):
    accepted = _accepted(donation)
    phases = []
    failed = False
    for allocation in accepted:
        task = _task_for(allocation.id)
        if allocation.status in {"EXPIRED", "FAILED", "CANCELLED"} or (
            task and task.status == "FAILED"
        ):
            failed = True
            continue
        phases.append(TASK_PROGRESS.get(task.status, 0) if task else 0)
    if failed:
        if all(phase == 5 for phase in phases):
            transition_donation(donation, "FAILED")
            return
        # Mixed outcomes cannot mark the parent delivered. Other tasks may continue.
        phases = [min(phase, 3) for phase in phases]
    if phases:
        current = PROGRESS.index(donation.status)
        for status in PROGRESS[current + 1 : min(phases) + 1]:
            transition_with_notification(donation, status)


def assign_volunteer(
    actor: User,
    allocation_id: UUID,
    volunteer_id: UUID | None = None,
    *,
    reassign: bool = False,
) -> dict:
    try:
        allocation, donation = _allocation(allocation_id, lock=True)
        _dispatcher(actor, donation)
        _lock_ngo(allocation.ngo_id)
        _pickup_eligible(allocation, donation)
        task = _task_for(allocation.id)
        if task and (not reassign or task.status != "ASSIGNED"):
            raise ConflictError("Only a pre-pickup delivery can be reassigned.")
        if reassign and task is None:
            raise NotFoundError("Delivery task not found.")
        if volunteer_id is None:
            candidates = _candidate_rows(allocation, donation)
            volunteer_id = candidates[0][0] if candidates else None
        if volunteer_id is None:
            db.session.rollback()
            return {"outcome": "BLOCKED", "reason": "NO_ELIGIBLE_VOLUNTEER"}
        _lock_volunteers({volunteer_id, task.volunteer_id} if task else {volunteer_id})
        profile = db.session.get(VolunteerProfile, volunteer_id)
        if profile is not None:
            db.session.scalar(
                select(User).where(User.id == profile.user_id).with_for_update()
            )
        if not _candidate_rows(allocation, donation, volunteer_id):
            db.session.rollback()
            return {
                "outcome": "BLOCKED",
                "reason": "VOLUNTEER_UNAVAILABLE_OR_INSUFFICIENT_CAPACITY",
            }
        _dispatcher(actor, donation)
        now = datetime.now(UTC)
        previous = task.volunteer_id if task else None
        if task is None:
            task = DeliveryTask(
                allocation_id=allocation.id,
                volunteer_id=volunteer_id,
                status="ASSIGNED",
                assigned_at=now,
            )
            db.session.add(task)
        else:
            task.volunteer_id = volunteer_id
            task.assigned_at = now
        _event(task, f"Reassigned from volunteer {previous}." if previous else None)
        donor = db.session.get(DonorProfile, donation.donor_id)
        ngo = db.session.get(NGOProfile, allocation.ngo_id)
        create_notifications(
            [donor.user_id, ngo.user_id, profile.user_id],
            "VOLUNTEER_REASSIGNED" if previous else "VOLUNTEER_ASSIGNED",
        )
        if previous is not None:
            create_notification(
                db.session.get(VolunteerProfile, previous).user_id, "ASSIGNMENT_REMOVED"
            )
        db.session.flush()
        _aggregate(donation)
        result = {
            "outcome": "ASSIGNED",
            "delivery": _serialize(task, allocation, donation),
        }
        db.session.commit()
        return result
    except Exception as exc:
        _rollback_allocation(exc)
        raise


def _serialize(task, allocation, donation):
    return {
        "id": str(task.id),
        "allocation_id": str(allocation.id),
        "donation_id": str(donation.id),
        "volunteer_id": str(task.volunteer_id),
        "status": task.status,
        "allocation_status": allocation.status,
        "donation_status": donation.status,
        **{
            field: value.isoformat() if (value := getattr(task, field)) else None
            for field in ("assigned_at", "picked_up_at", "delivered_at", "confirmed_at")
        },
    }


def _scoped_tasks(actor):
    user = db.session.get(User, actor.id, populate_existing=True)
    if user is None or not user.is_active:
        raise ForbiddenError("Active account required.")
    query = (
        select(DeliveryTask, Allocation, Donation)
        .join(Allocation, Allocation.id == DeliveryTask.allocation_id)
        .join(Donation, Donation.id == Allocation.donation_id)
    )
    if user.role == "ADMIN":
        return query
    profiles = {
        "VOLUNTEER": (VolunteerProfile, DeliveryTask.volunteer_id),
        "NGO": (NGOProfile, Allocation.ngo_id),
        "DONOR": (DonorProfile, Donation.donor_id),
    }
    if user.role not in profiles:
        raise ForbiddenError("Delivery access is unavailable.")
    model, ownership = profiles[user.role]
    return query.join(model, model.id == ownership).where(model.user_id == user.id)


def list_deliveries(
    actor: User,
    *,
    page: int,
    per_page: int,
    status: str | None = None,
    active: bool | None = None,
    donation_id: UUID | None = None,
    allocation_id: UUID | None = None,
) -> dict:
    query = _scoped_tasks(actor)
    if status is not None:
        query = query.where(DeliveryTask.status == status)
    if active is not None:
        active_status = DeliveryTask.status.in_(ACTIVE_DELIVERY_STATUSES)
        query = query.where(active_status if active else ~active_status)
    if donation_id is not None:
        query = query.where(Donation.id == donation_id)
    if allocation_id is not None:
        query = query.where(DeliveryTask.allocation_id == allocation_id)
    total = db.session.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.session.execute(
        query.order_by(DeliveryTask.assigned_at.desc(), DeliveryTask.id)
        .offset((page - 1) * per_page)
        .limit(per_page)
    )
    return {
        "deliveries": [_serialize(*row) for row in rows],
        "pagination": {
            "page": page,
            "per_page": per_page,
            "total": total,
            "total_pages": (total + per_page - 1) // per_page,
        },
    }


def get_delivery(actor: User, task_id: UUID, *, events: bool = False) -> dict:
    row = db.session.execute(
        _scoped_tasks(actor).where(DeliveryTask.id == task_id)
    ).one_or_none()
    if row is None:
        raise NotFoundError("Delivery task not found.")
    task, allocation, donation = row
    result = _serialize(task, allocation, donation)
    result["allocation"] = _allocation_payloads([allocation])[0]
    result["pickup_deadline"] = donation.pickup_deadline.isoformat()
    result["manual_custody_review"] = (
        task.status == "FAILED" and task.picked_up_at is not None
    )
    if actor.role in {"DONOR", "ADMIN"} or task.status in ACTIVE_DELIVERY_STATUSES:
        pickup = db.session.get(Address, donation.pickup_address_id)
        result["pickup_address"] = serialize_address(pickup) if pickup else None
    if actor.role == "NGO" or (
        actor.role == "VOLUNTEER" and task.status in ACTIVE_DELIVERY_STATUSES
    ):
        ngo = db.session.get(NGOProfile, allocation.ngo_id)
        destination = db.session.get(Address, ngo.address_id) if ngo.address_id else None
        result["destination_address"] = serialize_address(destination) if destination else None
    if events:
        records = db.session.scalars(
            select(DeliveryEvent)
            .where(DeliveryEvent.delivery_task_id == task.id)
            .order_by(DeliveryEvent.created_at, DeliveryEvent.id)
        )
        result["events"] = [
            {
                "status": event.status,
                "remarks": event.remarks,
                "created_at": event.created_at.isoformat(),
            }
            for event in records
        ]
    return result


def update_delivery(actor: User, task_id: UUID, action: str) -> dict:
    """Commit one genuine actor transition, including receipt and stock together."""
    try:
        row = db.session.execute(
            _scoped_tasks(actor).where(DeliveryTask.id == task_id)
        ).one_or_none()
        if row is None:
            raise NotFoundError("Delivery task not found.")
        allocation, donation = _allocation(row[1].id, lock=True)
        task = _task_for(allocation.id)
        ngo = _lock_ngo(allocation.ngo_id)
        _lock_volunteers({task.volunteer_id})
        volunteer = db.session.get(VolunteerProfile, task.volunteer_id)
        current = db.session.scalar(
            select(User)
            .where(User.id == actor.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        allowed = current.is_active and (
            (
                action == "confirm"
                and current.role == "NGO"
                and ngo.user_id == current.id
                and ngo.is_verified
                and ngo.is_active
            )
            or (
                action != "confirm"
                and current.role == "VOLUNTEER"
                and volunteer.user_id == current.id
            )
            or (action == "fail" and current.role == "ADMIN")
        )
        if not allowed:
            raise ForbiddenError("This delivery action is not permitted.")
        now = datetime.now(UTC)
        if action == "fail":
            if task.status not in ACTIVE_DELIVERY_STATUSES:
                raise ConflictError("This delivery has already ended.")
            task.status = "FAILED"
            # Uncollected food releases NGO capacity; ambiguous picked-up food stays reserved.
            if task.picked_up_at is None:
                allocation.status = "FAILED"
        else:
            expected, target = {
                "pickup": ("ASSIGNED", "PICKED_UP"),
                "transit": ("PICKED_UP", "IN_TRANSIT"),
                "deliver": ("IN_TRANSIT", "DELIVERED"),
                "confirm": ("DELIVERED", "CONFIRMED"),
            }[action]
            if task.status != expected or allocation.status != (
                "ACCEPTED" if action == "pickup" else "IN_DELIVERY"
            ):
                raise ConflictError("Invalid or repeated delivery transition.")
            lines = _source_items(allocation, donation)
            if any(source.usable_until <= now for _, source in lines):
                raise ConflictError(
                    "Allocated food has expired. Report failure to close the delivery."
                )
            if action == "pickup":
                if not volunteer.is_verified or not volunteer.is_available:
                    raise ConflictError(
                        "Volunteer is unavailable. Reassignment is required."
                    )
                _pickup_eligible(allocation, donation)
                task.picked_up_at = now
                allocation.status = "IN_DELIVERY"
            elif action == "deliver":
                task.delivered_at = now
            elif action == "confirm":
                resolve_remaining_donation_supply(donation.id)
                for line, source in lines:
                    db.session.add(
                        NGOInventory(
                            ngo_id=ngo.id,
                            food_category=source.food_category,
                            available_meals=line.allocated_meals,
                            quantity_kg=line.allocated_quantity_kg,
                            expires_at=source.usable_until,
                        )
                    )
                task.confirmed_at = now
                allocation.status = "COMPLETED"
            task.status = target
        _event(task)
        donor = db.session.get(DonorProfile, donation.donor_id)
        event_type = {
            "pickup": "DELIVERY_PICKED_UP",
            "transit": "DELIVERY_IN_TRANSIT",
            "deliver": "DELIVERY_DELIVERED",
            "confirm": "DELIVERY_CONFIRMED",
            "fail": "DELIVERY_FAILED",
        }[action]
        recipients = [donor.user_id, ngo.user_id]
        if action in {"confirm", "fail"}:
            recipients.append(volunteer.user_id)
        create_notifications(recipients, event_type)
        if action == "fail" and (
            (task.picked_up_at is None and donation.pickup_deadline <= now)
            or any(
                source.usable_until <= now
                for _, source in _source_items(allocation, donation)
            )
        ):
            create_notifications(recipients, "DELIVERY_EXPIRED")
        db.session.flush()
        _aggregate(donation)
        result = _serialize(task, allocation, donation)
        db.session.commit()
        return result
    except Exception as exc:
        _rollback_allocation(exc)
        raise


def expire_pending_allocations(actor: User, donation_id: UUID) -> dict:
    """Release expired pending reservations while preserving source accounting."""
    try:
        donation = _lock_donation_for_allocation(donation_id)
        _dispatcher(actor, donation)
        if donation.status not in {"ALLOCATED", "EXPIRED"} or (
            donation.status != "EXPIRED" and not is_donation_expired(donation)
        ):
            raise ConflictError("Donation has no expired acceptance phase.")
        allocations = db.session.scalars(
            select(Allocation).where(
                Allocation.donation_id == donation.id,
                Allocation.status.in_(("PENDING", "ACCEPTED")),
            )
        ).all()
        db.session.scalars(
            select(NGOProfile)
            .where(NGOProfile.id.in_({row.ngo_id for row in allocations}))
            .order_by(NGOProfile.id)
            .with_for_update()
        ).all()
        for allocation in allocations:
            allocation.status = "EXPIRED"
            create_notifications(
                [
                    db.session.get(DonorProfile, donation.donor_id).user_id,
                    db.session.get(NGOProfile, allocation.ngo_id).user_id,
                ],
                "ALLOCATION_EXPIRED",
            )
        if donation.status != "EXPIRED":
            transition_with_notification(donation, "EXPIRED")
        db.session.commit()
        return {"expired_allocations": len(allocations), "donation_status": "EXPIRED"}
    except Exception as exc:
        _rollback_allocation(exc)
        raise


def logistics_status(actor: User, donation_id: UUID) -> dict:
    """Compact shipment state and conservatively scoped recovery options."""
    donation = db.session.get(Donation, donation_id, populate_existing=True)
    if donation is None:
        raise NotFoundError("Donation not found.")
    _dispatcher(actor, donation)
    rows = db.session.execute(
        select(Allocation, DeliveryTask)
        .outerjoin(DeliveryTask, DeliveryTask.allocation_id == Allocation.id)
        .where(Allocation.donation_id == donation_id)
        .order_by(Allocation.created_at, Allocation.id)
    ).all()
    next_id = None
    statuses = {}
    recovery = set()
    for allocation, task in rows:
        state = task.status if task else allocation.status
        statuses[state] = statuses.get(state, 0) + 1
        if (
            next_id is None
            and task is None
            and allocation.status == "ACCEPTED"
            and donation.status in PICKUP_STATES
        ):
            next_id = allocation.id
        if task and task.status == "ASSIGNED":
            recovery.add("PRE_PICKUP_REASSIGNMENT")
        if task and task.status == "FAILED" and task.picked_up_at:
            recovery.add("MANUAL_CUSTODY_REVIEW")
    expired = donation.status == "EXPIRED" or is_donation_expired(donation)
    if expired:
        next_id = None
        if donation.status in {"ALLOCATED", "EXPIRED"} and any(
            state in statuses for state in ("PENDING", "ACCEPTED")
        ):
            recovery.add("EXPIRE_PENDING_RESERVATIONS")
    supply = resolve_remaining_donation_supply(donation.id)
    return {
        "status": donation.status,
        "allocation_and_delivery_counts": statuses,
        "remaining_meals": supply["remaining_meals"],
        "remaining_quantity_kg": str(supply["remaining_quantity_kg"]),
        "recovery_options": sorted(recovery),
        "next_allocation_id": next_id,
    }
