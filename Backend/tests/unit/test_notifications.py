"""Validate inbox filters and the internal event-only creation boundary."""

from uuid import uuid4

import pytest
from marshmallow import ValidationError as SchemaError

from app.core.exceptions import ValidationError
from app.modules.notifications.schemas import NotificationQuerySchema
from app.modules.notifications.services import create_notifications


@pytest.mark.parametrize(
    "filters",
    [
        {"per_page": 101},
        {"page": 0},
        {"is_read": "maybe"},
        {"notification_type": "unknown"},
        {"user_id": str(uuid4())},
    ],
)
def test_personal_inbox_rejects_invalid_filters(filters):
    with pytest.raises(SchemaError):
        NotificationQuerySchema().load(filters)


def test_unknown_event_is_rejected_before_accessing_database():
    with pytest.raises(ValidationError, match="Unknown notification type"):
        create_notifications([uuid4()], "untrusted-provider-text")


def test_recipient_must_be_uuid():
    with pytest.raises(ValidationError, match="Invalid notification recipient"):
        create_notifications(["untrusted-recipient"], "PROFILE_VERIFIED")
