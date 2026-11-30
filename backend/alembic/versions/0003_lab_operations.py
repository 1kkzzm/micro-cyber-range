"""Persist sandbox lifecycle requests and resource reservations."""

import sqlalchemy as sa
from alembic import op

revision = "e3b5d7f90123"
down_revision = "c2d4e6f80123"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "sandboxes",
        sa.Column("needs_cleanup", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column(
        "sandboxes", sa.Column("scenario_version", sa.Integer(), server_default="1", nullable=False)
    )
    op.create_table(
        "lab_operations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "sandbox_id",
            sa.Uuid(),
            sa.ForeignKey("sandboxes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("action", sa.String(20), nullable=False),
        sa.Column("node", sa.String(20)),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_lab_operations_sandbox_id", "lab_operations", ["sandbox_id"])
    op.create_index("ix_lab_operations_status", "lab_operations", ["status"])


def downgrade() -> None:
    op.drop_table("lab_operations")
    op.drop_column("sandboxes", "scenario_version")
    op.drop_column("sandboxes", "needs_cleanup")
