"""Add in-app notifications."""

import sqlalchemy as sa
from alembic import op

revision = "c9e6f21b3a47"
down_revision = "b841a81e8e20"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "notifications",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("title", sa.String(150), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("notification_type", sa.String(50), nullable=False),
        sa.Column("is_read", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_notifications_inbox", "notifications", ["user_id", "created_at", "id"]
    )
    op.create_index(
        "ix_notifications_inbox_read",
        "notifications",
        ["user_id", "is_read", "created_at", "id"],
    )


def downgrade():
    op.drop_table("notifications")
