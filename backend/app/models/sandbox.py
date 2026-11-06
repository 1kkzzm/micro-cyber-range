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
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Timestamped, UUIDPk

from .enums import SandboxStatus


class Sandbox(UUIDPk, Timestamped, Base):
    """Một instance đang chạy của Scenario, thuộc về 1 student."""

    __tablename__ = "sandboxes"

    scenario_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("scenarios.id", ondelete="RESTRICT"), index=True
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[SandboxStatus] = mapped_column(
        Enum(SandboxStatus, name="sandbox_status", values_callable=lambda e: [x.value for x in e]),
        default=SandboxStatus.PENDING,
        index=True,
    )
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
