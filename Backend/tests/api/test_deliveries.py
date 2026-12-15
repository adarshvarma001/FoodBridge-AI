"""Delivery routes require authenticated identities and preserve method boundaries."""

from uuid import uuid4

import pytest


@pytest.mark.parametrize("action", ["pickup", "transit", "deliver", "confirm", "fail"])
def test_delivery_mutations_require_authentication(client, action):
    assert (
        client.post(f"/api/v1/deliveries/{uuid4()}/{action}", json={}).status_code
        == 401
    )


def test_confirmation_is_not_available_as_get(client):
    assert client.get(f"/api/v1/deliveries/{uuid4()}/confirm").status_code == 405
