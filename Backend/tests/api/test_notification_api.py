"""Inbox endpoints require authentication and provide no creation API."""

from uuid import uuid4

import pytest


@pytest.mark.parametrize(
    ("method", "suffix"),
    [
        ("GET", ""),
        ("GET", "/unread-count"),
        ("GET", "/{id}"),
        ("PATCH", "/{id}/read"),
        ("PATCH", "/read-all"),
    ],
)
def test_inbox_requires_authentication(client, method, suffix):
    assert (
        client.open(
            f"/api/v1/notifications{suffix.format(id=uuid4())}", method=method
        ).status_code
        == 401
    )


def test_inbox_does_not_offer_public_creation(client):
    assert client.post("/api/v1/notifications", json={}).status_code == 405
