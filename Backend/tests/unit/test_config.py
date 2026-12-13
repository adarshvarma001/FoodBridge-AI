"""Unit tests for configuration utilities."""

import pytest

from app.config import get_bool, get_int, get_list

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "value",
    ["true", "TRUE", "1", "yes", "on"],
)
def test_boolean_true(monkeypatch, value):
    monkeypatch.setenv("VERIFY_BOOL", value)

    assert get_bool("VERIFY_BOOL") is True


@pytest.mark.parametrize(
    "value",
    ["false", "FALSE", "0", "no", "off"],
)
def test_boolean_false(monkeypatch, value):
    monkeypatch.setenv("VERIFY_BOOL", value)

    assert get_bool("VERIFY_BOOL") is False


def test_boolean_default(monkeypatch):
    monkeypatch.delenv("VERIFY_BOOL", raising=False)

    assert get_bool("VERIFY_BOOL", True) is True


def test_invalid_boolean(monkeypatch):
    monkeypatch.setenv("VERIFY_BOOL", "invalid")

    with pytest.raises(ValueError):
        get_bool("VERIFY_BOOL")


def test_integer_parsing(monkeypatch):
    monkeypatch.setenv("VERIFY_INT", "25")

    assert get_int("VERIFY_INT", 10) == 25


def test_integer_default(monkeypatch):
    monkeypatch.delenv("VERIFY_INT", raising=False)

    assert get_int("VERIFY_INT", 10) == 10


@pytest.mark.parametrize(
    "value",
    ["invalid", "2.5", "-1", "0"],
)
def test_invalid_integer(monkeypatch, value):
    monkeypatch.setenv("VERIFY_INT", value)

    with pytest.raises(ValueError):
        get_int("VERIFY_INT", 10, minimum=1)


def test_integer_maximum(monkeypatch):
    monkeypatch.setenv("VERIFY_INT", "101")

    with pytest.raises(ValueError):
        get_int(
            "VERIFY_INT",
            10,
            maximum=100,
        )


def test_list_parsing(monkeypatch):
    monkeypatch.setenv(
        "VERIFY_LIST",
        "a, b, , c",
    )

    assert get_list("VERIFY_LIST") == [
        "a",
        "b",
        "c",
    ]


def test_list_default(monkeypatch):
    monkeypatch.delenv("VERIFY_LIST", raising=False)

    assert get_list(
        "VERIFY_LIST",
        "a,b",
    ) == ["a", "b"]


def test_empty_list(monkeypatch):
    monkeypatch.setenv("VERIFY_LIST", "")

    assert get_list("VERIFY_LIST") == []
