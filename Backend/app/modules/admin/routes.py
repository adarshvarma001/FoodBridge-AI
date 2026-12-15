"""API routes for administrator profile verification."""

from flask import Blueprint, g, request

from app.core.exceptions import ValidationError
from app.core.responses import success_response
from app.models import UserRole
from app.modules.admin import management, monitoring, reporting
from app.modules.admin.schemas import (
    AccountStatusSchema,
    DonationQuerySchema,
    ExceptionQuerySchema,
    ProfileQuerySchema,
    ReportDateSchema,
    UserQuerySchema,
    VerifyProfileSchema,
    VolunteerQuerySchema,
)
from app.modules.admin.services import (
    get_pending_profiles,
    verify_profile,
)
from app.modules.allocation.routes import load_object
from app.modules.auth.decorators import roles_required

admin_bp = Blueprint("admin", __name__)

verify_profile_schema = VerifyProfileSchema()


def _query(schema):
    if any(len(request.args.getlist(key)) != 1 for key in request.args):
        raise ValidationError("Duplicate query parameters are not permitted.")
    return schema().load(request.args.to_dict())


@admin_bp.get("/dashboard/summary")
@roles_required(UserRole.ADMIN)
def summary():
    return success_response(
        "Dashboard summary retrieved.", reporting.dashboard_summary()
    )


@admin_bp.get("/dashboard/trends")
@roles_required(UserRole.ADMIN)
def trends():
    return success_response(
        "Dashboard trends retrieved.",
        reporting.dashboard_trends(_query(ReportDateSchema)),
    )


@admin_bp.get("/users")
@roles_required(UserRole.ADMIN)
def users():
    return success_response(
        "Users retrieved.", management.list_users(_query(UserQuerySchema))
    )


@admin_bp.get("/users/<uuid:user_id>")
@roles_required(UserRole.ADMIN)
def user_detail(user_id):
    return success_response("User retrieved.", management.get_user_detail(user_id))


@admin_bp.patch("/users/<uuid:user_id>/status")
@roles_required(UserRole.ADMIN)
def user_status(user_id):
    data = load_object(AccountStatusSchema())
    return success_response(
        "Account status evaluated.",
        management.set_account_status(g.current_user, user_id, **data),
    )


@admin_bp.get("/donations")
@roles_required(UserRole.ADMIN)
def donations():
    return success_response(
        "Donations retrieved.",
        management.list_admin_donations(_query(DonationQuerySchema)),
    )


@admin_bp.get("/donations/<uuid:donation_id>")
@roles_required(UserRole.ADMIN)
def donation_detail(donation_id):
    return success_response(
        "Donation retrieved.", management.get_admin_donation(donation_id)
    )


@admin_bp.get("/ngos")
@roles_required(UserRole.ADMIN)
def ngos():
    return success_response(
        "NGOs retrieved.", management.list_admin_ngos(_query(ProfileQuerySchema))
    )


@admin_bp.get("/volunteers")
@roles_required(UserRole.ADMIN)
def volunteers():
    return success_response(
        "Volunteers retrieved.",
        management.list_admin_volunteers(_query(VolunteerQuerySchema)),
    )


@admin_bp.get("/reports/impact")
@roles_required(UserRole.ADMIN)
def impact():
    return success_response(
        "Impact report retrieved.", reporting.impact_report(_query(ReportDateSchema))
    )


@admin_bp.get("/reports/agents")
@roles_required(UserRole.ADMIN)
def agent_performance():
    return success_response("Agent report retrieved.", reporting.agent_report())


@admin_bp.get("/reports/logistics")
@roles_required(UserRole.ADMIN)
def logistics():
    return success_response("Logistics report retrieved.", reporting.logistics_report())


@admin_bp.get("/monitoring/exceptions")
@roles_required(UserRole.ADMIN)
def exceptions():
    return success_response(
        "Operational exceptions retrieved.",
        monitoring.list_exceptions(_query(ExceptionQuerySchema)),
    )


@admin_bp.get("/profiles/pending")
@roles_required(UserRole.ADMIN)
def pending_profiles():
    """Retrieve profiles awaiting administrator verification."""

    return success_response(
        message="Pending profiles retrieved successfully.",
        data=get_pending_profiles(),
    )


@admin_bp.patch("/profiles/<uuid:user_id>/verify")
@roles_required(UserRole.ADMIN)
def update_verification(user_id):
    """Approve or revoke a user's verification."""

    data = verify_profile_schema.load(request.get_json())

    profile = verify_profile(
        user_id=user_id,
        is_verified=data["is_verified"],
    )

    message = (
        "Profile verified successfully."
        if data["is_verified"]
        else "Profile verification revoked successfully."
    )

    return success_response(
        message=message,
        data=profile,
    )
