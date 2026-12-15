"""Admin report request boundaries."""

import pytest
from marshmallow import ValidationError

from app.modules.admin.schemas import (
    AccountStatusSchema,
    ReportDateSchema,
    UserQuerySchema,
)


@pytest.mark.parametrize(
    "bounds",
    [
        {"start_date": "2026-08-02", "end_date": "2026-08-01"},
        {"start_date": "2024-01-01", "end_date": "2026-01-01"},
        {"start_date": "bad"},
    ],
)
def test_invalid_report_windows(bounds):
    with pytest.raises(ValidationError):
        ReportDateSchema().load(bounds)


def test_inclusive_leap_year_window():
    window = ReportDateSchema().load(
        {"start_date": "2024-01-01", "end_date": "2024-12-31"}
    )
    assert (window["end_date"] - window["start_date"]).days == 365


@pytest.mark.parametrize("value", ["true", 1, None])
def test_status_update_requires_json_boolean(value):
    with pytest.raises(ValidationError):
        AccountStatusSchema().load({"is_active": value})


def test_directory_validates_role_and_page_size():
    with pytest.raises(ValidationError):
        UserQuerySchema().load({"role": "SUPERUSER", "per_page": 101})
