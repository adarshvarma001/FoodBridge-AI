"""Add agent execution and delivery tracking foundation.

Revision ID: b841a81e8e20
Revises: a572247fecaa
"""

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geography

revision = "b841a81e8e20"
down_revision = "a572247fecaa"
branch_labels = None
depends_on = None


def _base_columns():
    return (
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )


def upgrade():
    op.create_table(
        "agent_executions",
        sa.Column("donation_id", sa.Uuid(), sa.ForeignKey("donations.id")),
        sa.Column(
            "initiating_user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False
        ),
        sa.Column("workflow_id", sa.Uuid(), nullable=False),
        sa.Column("agent_name", sa.String(60), nullable=False),
        sa.Column("action", sa.String(100), nullable=False),
        sa.Column("input_data", sa.JSON(), nullable=False),
        sa.Column("output_data", sa.JSON(), nullable=False),
        sa.Column("reasoning_summary", sa.Text()),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("error_category", sa.String(60)),
        sa.Column("token_usage", sa.JSON()),
        sa.Column("execution_time_ms", sa.Integer(), nullable=False),
        *_base_columns(),
        sa.CheckConstraint(
            "status IN ('RUNNING', 'COMPLETED', 'BLOCKED', 'FAILED')",
            name="ck_agent_executions_valid_agent_status",
        ),
        sa.CheckConstraint(
            "execution_time_ms >= 0", name="ck_agent_executions_valid_execution_time"
        ),
    )
    op.create_index(
        "ix_agent_executions_donation_id", "agent_executions", ["donation_id"]
    )
    op.create_index(
        "ix_agent_executions_workflow_id", "agent_executions", ["workflow_id"]
    )
    op.create_table(
        "delivery_tasks",
        sa.Column(
            "allocation_id",
            sa.Uuid(),
            sa.ForeignKey("allocations.id"),
            nullable=False,
            unique=True,
        ),
        sa.Column(
            "volunteer_id",
            sa.Uuid(),
            sa.ForeignKey("volunteer_profiles.id"),
            nullable=False,
        ),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("picked_up_at", sa.DateTime(timezone=True)),
        sa.Column("delivered_at", sa.DateTime(timezone=True)),
        sa.Column("confirmed_at", sa.DateTime(timezone=True)),
        *_base_columns(),
        sa.CheckConstraint(
            "status IN ('ASSIGNED', 'PICKED_UP', 'IN_TRANSIT', 'DELIVERED', 'CONFIRMED', 'CANCELLED', 'FAILED')",
            name="ck_delivery_tasks_valid_delivery_status",
        ),
    )
    op.create_index(
        "ix_delivery_volunteer_status", "delivery_tasks", ["volunteer_id", "status"]
    )
    op.create_table(
        "delivery_events",
        sa.Column(
            "delivery_task_id",
            sa.Uuid(),
            sa.ForeignKey("delivery_tasks.id"),
            nullable=False,
        ),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column(
            "location", Geography(geometry_type="POINT", srid=4326, spatial_index=False)
        ),
        sa.Column("remarks", sa.Text()),
        *_base_columns(),
        sa.CheckConstraint(
            "status IN ('ASSIGNED', 'PICKED_UP', 'IN_TRANSIT', 'DELIVERED', 'CONFIRMED', 'CANCELLED', 'FAILED')",
            name="ck_delivery_events_valid_delivery_event_status",
        ),
    )
    op.create_index(
        "ix_delivery_events_delivery_task_id", "delivery_events", ["delivery_task_id"]
    )
    op.create_index(
        "idx_delivery_events_location",
        "delivery_events",
        ["location"],
        postgresql_using="gist",
    )


def downgrade():
    op.drop_index("idx_delivery_events_location", table_name="delivery_events")
    op.drop_index("ix_delivery_events_delivery_task_id", table_name="delivery_events")
    op.drop_table("delivery_events")
    op.drop_index("ix_delivery_volunteer_status", table_name="delivery_tasks")
    op.drop_table("delivery_tasks")
    op.drop_index("ix_agent_executions_workflow_id", table_name="agent_executions")
    op.drop_index("ix_agent_executions_donation_id", table_name="agent_executions")
    op.drop_table("agent_executions")
