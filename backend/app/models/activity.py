from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDPk, utcnow

from .enums import JobStatus


class AttackRun(UUIDPk, Base):
    """Một lần chạy attack/traffic script trong sandbox."""

    __tablename__ = "attack_runs"

    sandbox_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sandboxes.id", ondelete="CASCADE"), index=True
    )
    attack_key: Mapped[str] = mapped_column(String(50))
    kind: Mapped[str] = mapped_column(String(10), default="attack")  # attack | traffic
    status: Mapped[JobStatus] = mapped_column(
        Enum(JobStatus, name="job_status", values_callable=lambda e: [x.value for x in e]),
        default=JobStatus.QUEUED,
    )
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    triggered_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    celery_task_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    exit_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class DefenseRound(UUIDPk, Base):
    """One automatic blue-team round: attacks, then SLA and Defense checks."""

    __tablename__ = "defense_rounds"
    __table_args__ = (UniqueConstraint("sandbox_id", "round_no"),)

    sandbox_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sandboxes.id", ondelete="CASCADE"), index=True
    )
    round_no: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(
        String(12), default="running"
    )  # running | finished | failed
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sla_passed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    defense_passed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    points: Mapped[int] = mapped_column(Integer, default=0)
    detail: Mapped[str] = mapped_column(Text, default="")
    attack_keys: Mapped[list[str]] = mapped_column(JSON, default=list)


class IdsAlert(UUIDPk, Base):
    """Alert Suricata (eve.json, event_type=alert) thu thập từ node IDS."""

    __tablename__ = "ids_alerts"

    sandbox_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sandboxes.id", ondelete="CASCADE"), index=True
    )
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    signature: Mapped[str] = mapped_column(String(255))
    signature_id: Mapped[int] = mapped_column(Integer)
    severity: Mapped[int] = mapped_column(Integer)
    src_ip: Mapped[str] = mapped_column(String(45))
    src_port: Mapped[int | None] = mapped_column(Integer, nullable=True)
    dest_ip: Mapped[str] = mapped_column(String(45))
    dest_port: Mapped[int | None] = mapped_column(Integer, nullable=True)
    proto: Mapped[str] = mapped_column(String(10))
    raw: Mapped[dict] = mapped_column(JSON, default=dict)


class AuditLog(UUIDPk, Base):
    __tablename__ = "audit_logs"

    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(60))  # vd: sandbox.create, attack.run
    target_type: Mapped[str] = mapped_column(String(30), default="")
    target_id: Mapped[str] = mapped_column(String(64), default="")
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
