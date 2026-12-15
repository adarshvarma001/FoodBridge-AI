"""Authorized admin directory and controlled account status changes."""

from uuid import UUID

from sqlalchemy import or_, select, text

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError
from app.extensions import db
from app.models import (
    Allocation,
    DeliveryTask,
    Donation,
    DonorProfile,
    NGOProfile,
    User,
    VolunteerProfile,
)
from app.modules.admin.reporting import _food_totals
from app.modules.admin.services import PROFILE_MODELS, PROFILE_SERIALIZERS
from app.modules.allocation.demand import ACTIVE_RESERVATION_STATUSES
from app.modules.allocation.services import _rollback_allocation
from app.modules.delivery.models import ACTIVE_DELIVERY_STATUSES
from app.modules.delivery.services import active_delivery_exists
from app.modules.donations.lifecycle import TERMINAL_STATUSES
from app.modules.donations.services import serialize_donation_item
from app.modules.notifications.services import create_notification


def page_results(statement, filters, serializer, key):
    page = db.paginate(
        statement,
        page=filters.get("page", 1),
        per_page=filters.get("per_page", 20),
        max_per_page=100,
        error_out=False,
    )
    return {
        key: [serializer(row) for row in page.items],
        "pagination": {
            "page": page.page,
            "per_page": page.per_page,
            "total": page.total,
            "total_pages": page.pages,
        },
    }


def _account(user):
    return {
        "id": str(user.id),
        "full_name": user.full_name,
        "email": user.email,
        "role": user.role,
        "is_active": user.is_active,
        "created_at": user.created_at.isoformat(),
    }


def _profile_data(profile):
    if profile is None:
        return None
    data = {
        "id": str(profile.id),
        "user_id": str(profile.user_id),
        "is_verified": profile.is_verified,
    }
    if isinstance(profile, NGOProfile):
        data.update(
            organization_name=profile.organization_name,
            is_active=profile.is_active,
            daily_capacity_meals=profile.daily_capacity_meals,
            current_beneficiaries=profile.current_beneficiaries,
            accepted_food_categories=profile.accepted_food_categories,
        )
    elif isinstance(profile, VolunteerProfile):
        data.update(
            is_available=profile.is_available,
            vehicle_type=profile.vehicle_type,
            vehicle_capacity_kg=str(profile.vehicle_capacity_kg),
            has_active_delivery=bool(profile.has_active_delivery),
        )
    else:
        data.update(
            donor_type=profile.donor_type, organization_name=profile.organization_name
        )
    return data


def _volunteer_query():
    # Load the occupancy flag in the same query as every listed volunteer.
    from sqlalchemy.orm import with_expression

    return (
        select(VolunteerProfile)
        .options(
            with_expression(
                VolunteerProfile.has_active_delivery,
                active_delivery_exists(VolunteerProfile.id),
            )
        )
        .execution_options(populate_existing=True)
    )


def list_users(filters: dict) -> dict:
    statement = select(User)
    if "search" in filters:
        term = filters["search"]
        statement = statement.where(
            or_(
                User.email.icontains(term, autoescape=True),
                User.full_name.icontains(term, autoescape=True),
            )
        )
    for name in ("role", "is_active"):
        if name in filters:
            statement = statement.where(getattr(User, name) == filters[name])
    result = page_results(
        statement.order_by(User.created_at.desc(), User.id), filters, _account, "users"
    )
    for role, model in PROFILE_MODELS.items():
        accounts = {
            UUID(row["id"]): row for row in result["users"] if row["role"] == role
        }
        if not accounts:
            continue
        statuses = dict(
            db.session.execute(
                select(model.user_id, model.is_verified).where(
                    model.user_id.in_(accounts)
                )
            ).all()
        )
        for key, account in accounts.items():
            account["is_verified"] = statuses.get(key)
    return result


def get_user_detail(user_id: UUID) -> dict:
    user = db.session.get(User, user_id)
    if user is None:
        raise NotFoundError("User not found.")
    model = PROFILE_MODELS.get(user.role)
    profile = None
    if model is not None:
        query = _volunteer_query() if model is VolunteerProfile else select(model)
        profile = db.session.scalar(query.where(model.user_id == user.id))
    details = _profile_data(profile)
    if profile is not None:
        details = {**PROFILE_SERIALIZERS[user.role](profile, user), **details}
        details.pop("user")
    return {**_account(user), "profile": details}


def _has_obligations(user, profile):
    if profile is None:
        return False
    if user.role == "DONOR":
        return db.session.scalar(
            select(
                select(Donation.id)
                .where(
                    Donation.donor_id == profile.id,
                    or_(
                        Donation.status.not_in(
                            tuple(status.value for status in TERMINAL_STATUSES)
                        ),
                        select(Allocation.id)
                        .where(
                            Allocation.donation_id == Donation.id,
                            Allocation.status.in_(ACTIVE_RESERVATION_STATUSES),
                        )
                        .exists(),
                    ),
                )
                .exists()
            )
        )
    if user.role == "NGO":
        return db.session.scalar(
            select(
                select(Allocation.id)
                .where(
                    Allocation.ngo_id == profile.id,
                    Allocation.status.in_(ACTIVE_RESERVATION_STATUSES),
                )
                .exists()
            )
        )
    return db.session.scalar(
        select(
            select(DeliveryTask.id)
            .join(Allocation, Allocation.id == DeliveryTask.allocation_id)
            .where(
                DeliveryTask.volunteer_id == profile.id,
                or_(
                    DeliveryTask.status.in_(ACTIVE_DELIVERY_STATUSES),
                    (DeliveryTask.status == "FAILED")
                    & DeliveryTask.picked_up_at.is_not(None)
                    & (Allocation.status == "IN_DELIVERY"),
                ),
            )
            .exists()
        )
    )


def set_account_status(actor: User, user_id: UUID, *, is_active: bool) -> dict:
    """Serialize account changes with the profile and user locks used by writers."""
    try:
        if db.engine.dialect.name == "postgresql":
            db.session.execute(text("SET LOCAL lock_timeout = '5s'"))
        admin = db.session.get(User, actor.id, populate_existing=True)
        if admin is None or not admin.is_active or admin.role != "ADMIN":
            raise ForbiddenError("An active administrator is required.")
        target = db.session.get(User, user_id)
        if target is None:
            raise NotFoundError("User not found.")
        if target.role == "ADMIN":
            raise ConflictError("Administrator account status cannot be changed here.")
        model = PROFILE_MODELS.get(target.role)
        profile = (
            db.session.scalar(
                select(model)
                .where(model.user_id == user_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            if model is not None
            else None
        )
        target = db.session.scalar(
            select(User)
            .where(User.id == user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        changed = target.is_active != is_active
        if changed and not is_active and _has_obligations(target, profile):
            raise ConflictError("Account has unresolved operational obligations.")
        if changed:
            target.is_active = is_active
            # A reactivated volunteer must explicitly opt back into dispatch.
            if isinstance(profile, VolunteerProfile):
                profile.is_available = False
            create_notification(
                target.id, "ACCOUNT_ACTIVATED" if is_active else "ACCOUNT_DEACTIVATED"
            )
        payload = {**_account(target), "changed": changed}
        db.session.commit()
        return payload
    except Exception as error:
        _rollback_allocation(error)
        raise


def _donation(row):
    return {
        "id": str(row.id),
        "donor_id": str(row.donor_id),
        "status": row.status,
        "created_at": row.created_at.isoformat(),
        "pickup_deadline": row.pickup_deadline.isoformat(),
    }


def list_admin_donations(filters: dict) -> dict:
    query = select(Donation)
    for key in ("status", "donor_id"):
        if key in filters:
            query = query.where(getattr(Donation, key) == filters[key])
    return page_results(
        query.order_by(Donation.created_at.desc(), Donation.id),
        filters,
        _donation,
        "donations",
    )


def get_admin_donation(donation_id: UUID) -> dict:
    row = db.session.get(Donation, donation_id)
    if row is None:
        raise NotFoundError("Donation not found.")
    donor = db.session.execute(
        select(DonorProfile.organization_name, User.full_name)
        .join(User, User.id == DonorProfile.user_id)
        .where(DonorProfile.id == row.donor_id)
    ).one_or_none()
    allocations = db.session.execute(
        select(Allocation, DeliveryTask)
        .outerjoin(DeliveryTask, DeliveryTask.allocation_id == Allocation.id)
        .where(Allocation.donation_id == row.id)
        .order_by(Allocation.id)
    )
    return {
        **_donation(row),
        "donor": {
            "full_name": donor.full_name,
            "organization_name": donor.organization_name,
        }
        if donor
        else None,
        "updated_at": row.updated_at.isoformat(),
        "items": [serialize_donation_item(item) for item in row.items],
        **_food_totals(Donation.id == row.id),
        "allocations": [
            {
                "id": str(allocation.id),
                "ngo_id": str(allocation.ngo_id),
                "status": allocation.status,
                "delivery": {
                    "id": str(task.id),
                    "status": task.status,
                    **{
                        field: value.isoformat()
                        for field in (
                            "assigned_at",
                            "picked_up_at",
                            "delivered_at",
                            "confirmed_at",
                        )
                        if (value := getattr(task, field)) is not None
                    },
                    "requires_custody_review": task.status == "FAILED"
                    and task.picked_up_at is not None
                    and allocation.status == "IN_DELIVERY",
                }
                if task
                else None,
            }
            for allocation, task in allocations
        ],
    }


def _list_profiles(query, model, filters, key):
    query = query.join(User, User.id == model.user_id)
    if "is_verified" in filters:
        query = query.where(model.is_verified == filters["is_verified"])
    if "is_active" in filters:
        query = query.where(User.is_active == filters["is_active"])
    result = page_results(query.order_by(model.id), filters, _profile_data, key)
    profiles = result[key]
    if profiles:
        accounts = {
            str(user.id): user
            for user in db.session.scalars(
                select(User).where(
                    User.id.in_([UUID(row["user_id"]) for row in profiles])
                )
            )
        }
        for row in profiles:
            account = accounts[row["user_id"]]
            row.update(full_name=account.full_name, account_is_active=account.is_active)
    return result


def list_admin_ngos(filters: dict) -> dict:
    return _list_profiles(select(NGOProfile), NGOProfile, filters, "ngos")


def list_admin_volunteers(filters: dict) -> dict:
    query = _volunteer_query()
    if "is_available" in filters:
        query = query.where(VolunteerProfile.is_available == filters["is_available"])
    return _list_profiles(query, VolunteerProfile, filters, "volunteers")
