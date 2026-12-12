from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column, query_expression, relationship

from app.db.base import Base, Timestamped, UUIDPk, utcnow

from .enums import SandboxStatus


class Sandbox(UUIDPk, Timestamped, Base):
    """Một instance đang chạy của Scenario, thuộc về 1 student."""

    __tablename__ = "sandboxes"

    scenario_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("scenarios.id", ondelete="RESTRICT"), index=True
    )
    # Populated by the list query even when the matching scenario is off the current page.
    scenario_title: Mapped[str | None] = query_expression()
    scenario_version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    lifecycle_revision: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[SandboxStatus] = mapped_column(
        Enum(SandboxStatus, name="sandbox_status", values_callable=lambda e: [x.value for x in e]),
        default=SandboxStatus.PENDING,
        index=True,
    )
    needs_cleanup: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    cleanup_blocked: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    celery_task_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Snapshot SandboxState của orchestrator (bridge, veth, container) — dùng cho teardown.
    runtime_state: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    provision_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    destroyed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    nodes: Mapped[list[SandboxNode]] = relationship(
        back_populates="sandbox", cascade="all, delete-orphan"
    )

    @property
    def runtime_generation(self) -> str | None:
        return self.runtime_state.get("generation") if self.runtime_state else None


class SandboxNode(UUIDPk, Base):
    __tablename__ = "sandbox_nodes"
    __table_args__ = (UniqueConstraint("sandbox_id", "name"),)

    sandbox_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sandboxes.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(20))
    kind: Mapped[str] = mapped_column(String(20))
    container_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    student_access: Mapped[bool] = mapped_column(Boolean, default=True)

    sandbox: Mapped[Sandbox] = relationship(back_populates="nodes")


class LabOperation(UUIDPk, Timestamped, Base):
    """A lifecycle request persisted before publishing to the broker."""

    __tablename__ = "lab_operations"

    sandbox_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sandboxes.id", ondelete="CASCADE"), index=True
    )
    action: Mapped[str] = mapped_column(String(20))
    node: Mapped[str | None] = mapped_column(String(20), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
