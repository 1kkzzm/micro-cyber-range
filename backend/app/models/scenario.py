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
    case,
    false,
    func,
    true,
)
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Timestamped, UUIDPk, utcnow

from .enums import ChallengeType

_LAB_CATEGORIES = {
    "ctf": ("ctf", "ctf practice", "crypto", "cryptography"),
    "network": ("network", "networking", "network labs", "routing", "ospf", "vm"),
    "defense": ("defense", "defence", "defense exercises", "soc", "incident-response", "traffic"),
}
_BUILTIN_LAB_CATEGORIES = {
    "ctf": ("ctf-fundamentals", "ctf-modular-checksum", "linux-file-discovery", "tcp-line-protocol"),
    "network": ("ospf-routing-monitor", "ospf-routing", "vm-route-recovery"),
    "defense": (
        "soc-incident-triage",
        "web-access-policy",
        "web-security-review",
        "traffic-monitoring",
    ),
}


class Scenario(UUIDPk, Timestamped, Base):
    """Một bài lab (topology YAML + challenges). Bất biến theo `version`."""

    __tablename__ = "scenarios"

    slug: Mapped[str] = mapped_column(String(63), unique=True, index=True)  # = metadata.name
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    difficulty: Mapped[str] = mapped_column(String(10), default="medium")
    topology_yaml: Mapped[str] = mapped_column(Text)
    source_yaml: Mapped[str | None] = mapped_column(Text)
    # Thư mục chứa file phụ (configs/...) trên volume topologies, tương đối với CR_TOPOLOGIES_DIR
    assets_dir: Mapped[str | None] = mapped_column(String(255), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    is_published: Mapped[bool] = mapped_column(Boolean, default=False)
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    first_published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    learning_topic: Mapped[str] = mapped_column(
        String(80), default="General", server_default="General"
    )
    learning_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    author_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    challenges: Mapped[list[Challenge]] = relationship(
        back_populates="scenario", cascade="all, delete-orphan", order_by="Challenge.order"
    )

    @property
    def authoring_yaml(self) -> str:
        return self.source_yaml if self.source_yaml is not None else self.topology_yaml

    @hybrid_property
    def lab_category(self) -> str:
        topic = (self.learning_topic or "").strip().lower()
        for category, topics in _LAB_CATEGORIES.items():
            if topic in topics:
                return category
        for category, slugs in _BUILTIN_LAB_CATEGORIES.items():
            if self.slug in slugs:
                return category
        return "general"

    @lab_category.inplace.expression
    @classmethod
    def _lab_category_expression(cls):
        topic = func.lower(func.trim(cls.learning_topic))
        return case(
            *((topic.in_(topics), category) for category, topics in _LAB_CATEGORIES.items()),
            *(
                (cls.slug.in_(slugs), category)
                for category, slugs in _BUILTIN_LAB_CATEGORIES.items()
            ),
            else_="general",
        )


class Challenge(UUIDPk, Base):
    """Sinh tự động từ khối `challenges:` của topology khi import/cập nhật scenario."""

    __tablename__ = "challenges"
    __table_args__ = (UniqueConstraint("scenario_id", "key"),)

    scenario_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("scenarios.id", ondelete="CASCADE"), index=True
    )
    key: Mapped[str] = mapped_column(String(50))
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    points: Mapped[int] = mapped_column(Integer)
    type: Mapped[ChallengeType] = mapped_column(
        Enum(ChallengeType, name="challenge_type", values_callable=lambda e: [x.value for x in e])
    )
    spec: Mapped[dict] = mapped_column(JSON, default=dict)  # flag.inject / check spec
    order: Mapped[int] = mapped_column(Integer, default=0)
    category: Mapped[str | None] = mapped_column(String(80))
    difficulty: Mapped[str | None] = mapped_column(String(10))
    rating: Mapped[int | None] = mapped_column(Integer)
    first_published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    release_tracked: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())

    scenario: Mapped[Scenario] = relationship(back_populates="challenges")


class Assignment(UUIDPk, Timestamped, Base):
    """Instructor giao scenario cho student."""

    __tablename__ = "assignments"
    __table_args__ = (UniqueConstraint("scenario_id", "student_id"),)

    scenario_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("scenarios.id", ondelete="CASCADE"), index=True
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    assigned_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
