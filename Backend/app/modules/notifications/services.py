"""Internal notification creation and recipient-scoped inbox operations."""

from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import func, select, update

from app.core.exceptions import NotFoundError, ValidationError
from app.extensions import db
from app.modules.notifications.events import EVENTS
from app.modules.notifications.models import Notification
from app.modules.users.models import User


def create_notifications(
    user_ids: Iterable[UUID], notification_type: str
) -> list[Notification]:
    """Stage fixed event content for verified recipients supplied by trusted business code."""
    if not isinstance(notification_type, str) or notification_type not in EVENTS:
        raise ValidationError("Unknown notification type.")
    title, message = EVENTS[notification_type]
    if (
        not title.strip()
        or len(title) > 150
        or not message.strip()
        or len(message) > 2000
    ):
        raise ValidationError("Invalid notification content.")
    recipients = set()
    for identity in user_ids:
        if not isinstance(identity, UUID):
            raise ValidationError("Invalid notification recipient.")
        recipients.add(identity)
    if not recipients:
        return []
    existing = set(db.session.scalars(select(User.id).where(User.id.in_(recipients))))
    if recipients != existing:
        raise NotFoundError("Notification recipient not found.")
    records = [
        Notification(
            user_id=identity,
            title=title,
            message=message,
            notification_type=notification_type,
        )
        for identity in sorted(recipients)
    ]
    db.session.add_all(records)
    return records


def create_notification(user_id: UUID, notification_type: str) -> Notification:
    return create_notifications([user_id], notification_type)[0]


def _serialize(row: Notification) -> dict:
    return {
        "id": str(row.id),
        "title": row.title,
        "message": row.message,
        "notification_type": row.notification_type,
        "is_read": row.is_read,
        "created_at": row.created_at.isoformat(),
    }


def _inbox(user_id):
    return select(Notification).where(Notification.user_id == user_id)


def _get(user_id, notification_id):
    row = db.session.scalar(_inbox(user_id).where(Notification.id == notification_id))
    if row is None:
        raise NotFoundError("Notification not found.")
    return row


def list_notifications(user_id: UUID, filters: dict) -> dict:
    query = _inbox(user_id)
    for key in ("is_read", "notification_type"):
        if key in filters:
            query = query.where(getattr(Notification, key) == filters[key])
    page = db.paginate(
        query.order_by(Notification.created_at.desc(), Notification.id.desc()),
        page=filters.get("page", 1),
        per_page=filters.get("per_page", 20),
        max_per_page=100,
        error_out=False,
    )
    return {
        "notifications": [_serialize(row) for row in page.items],
        "pagination": {
            "page": page.page,
            "per_page": page.per_page,
            "total": page.total,
            "total_pages": page.pages,
        },
    }


def get_notification(user_id: UUID, notification_id: UUID) -> dict:
    return _serialize(_get(user_id, notification_id))


def count_unread(user_id: UUID) -> int:
    return db.session.scalar(
        select(func.count())
        .select_from(Notification)
        .where(Notification.user_id == user_id, Notification.is_read.is_(False))
    )


def _mark_read(user_id, notification_id=None):
    statement = (
        update(Notification)
        .values(is_read=True)
        .where(Notification.user_id == user_id, Notification.is_read.is_(False))
    )
    if notification_id is not None:
        statement = statement.where(Notification.id == notification_id)
    try:
        changed = db.session.execute(statement).rowcount
        result = (
            changed
            if notification_id is None
            else get_notification(user_id, notification_id)
        )
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    return result


def mark_notification_read(user_id: UUID, notification_id: UUID) -> dict:
    return _mark_read(user_id, notification_id)


def mark_all_notifications_read(user_id: UUID) -> int:
    return _mark_read(user_id)
