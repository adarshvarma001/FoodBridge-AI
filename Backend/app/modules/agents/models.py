"""Auditable, sanitized agent execution records."""

from uuid import UUID

from sqlalchemy import JSON, CheckConstraint, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import BaseModelMixin
from app.extensions import db


class AgentExecution(BaseModelMixin, db.Model):
    __tablename__ = "agent_executions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('RUNNING', 'COMPLETED', 'BLOCKED', 'FAILED')",
            name="valid_agent_status",
        ),
        CheckConstraint("execution_time_ms >= 0", name="valid_execution_time"),
    )

    donation_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("donations.id"), index=True
    )
    initiating_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    workflow_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), nullable=False, index=True
    )
    agent_name: Mapped[str] = mapped_column(String(60), nullable=False)
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    input_data: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    output_data: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    reasoning_summary: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    error_category: Mapped[str | None] = mapped_column(String(60))
    token_usage: Mapped[dict | None] = mapped_column(JSON)
    execution_time_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
