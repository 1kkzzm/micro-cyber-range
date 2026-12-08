"""Add ordered training labs and student rosters."""

import sqlalchemy as sa
from alembic import op

revision = "c9e1d4256789"
down_revision = "b8c0d3145678"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "trainings",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("due_at", sa.DateTime(timezone=True)),
        sa.Column("is_published", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_trainings_owner_id", "trainings", ["owner_id"])
    op.create_table(
        "training_labs",
        sa.Column("training_id", sa.Uuid(), sa.ForeignKey("trainings.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("scenario_id", sa.Uuid(), sa.ForeignKey("scenarios.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("mode", sa.String(12), nullable=False),
        sa.UniqueConstraint("training_id", "position"),
    )
    op.create_index("ix_training_labs_scenario_id", "training_labs", ["scenario_id"])
    op.create_table(
        "training_enrollments",
        sa.Column("training_id", sa.Uuid(), sa.ForeignKey("trainings.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("student_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    )
    op.create_index("ix_training_enrollments_student_id", "training_enrollments", ["student_id"])


def downgrade() -> None:
    op.drop_table("training_enrollments")
    op.drop_table("training_labs")
    op.drop_table("trainings")
