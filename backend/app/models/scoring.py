from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDPk, utcnow

from .enums import AwardSource


class Submission(UUIDPk, Base):
    """Mọi lần nộp flag (đúng hay sai) — phục vụ audit & chống brute-force flag."""

    __tablename__ = "submissions"

    sandbox_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("sandboxes.id", ondelete="CASCADE"), index=True
    )
    challenge_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("challenges.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    # Không lưu flag thô: sha256(submitted) để audit/phát hiện chia sẻ flag giữa sinh viên.
    submitted_digest: Mapped[str] = mapped_column(String(64))
    is_correct: Mapped[bool] = mapped_column(Boolean)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CheckResult(UUIDPk, Base):
    """Kết quả mới nhất/lịch sử của các check tự động (ping, port, command...)."""

    __tablename__ = "check_results"

    sandbox_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sandboxes.id", ondelete="CASCADE"), index=True
    )
    challenge_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("challenges.id", ondelete="CASCADE"))
    passed: Mapped[bool] = mapped_column(Boolean)
    detail: Mapped[str] = mapped_column(Text, default="")
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Award(UUIDPk, Base):
    """Điểm đã cộng. UNIQUE(sandbox, challenge) -> mỗi challenge chỉ cộng 1 lần."""

    __tablename__ = "awards"
    __table_args__ = (
        UniqueConstraint("sandbox_id", "challenge_id"),
        Index("ix_awards_challenge_user", "challenge_id", "user_id"),
        Index(
            "uq_awards_standalone",
            "user_id",
            "challenge_id",
            unique=True,
            postgresql_where=text("sandbox_id IS NULL"),
            sqlite_where=text("sandbox_id IS NULL"),
        ),
    )

    sandbox_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("sandboxes.id", ondelete="CASCADE"), index=True
    )
    challenge_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("challenges.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    points: Mapped[int] = mapped_column(Integer)
    source: Mapped[AwardSource] = mapped_column(
        Enum(AwardSource, name="award_source", values_callable=lambda e: [x.value for x in e])
    )
    awarded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
