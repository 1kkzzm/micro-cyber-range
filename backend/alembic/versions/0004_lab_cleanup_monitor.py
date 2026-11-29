"""Persist retry scheduling, per-job errors and blocked cleanup state."""

import sqlalchemy as sa
from alembic import op

revision = "b4c6e8a01234"
down_revision = "e3b5d7f90123"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "sandboxes",
        sa.Column("cleanup_blocked", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("lab_operations", sa.Column("retry_at", sa.DateTime(timezone=True)))
    op.add_column("lab_operations", sa.Column("error_message", sa.Text()))


def downgrade() -> None:
    op.drop_column("lab_operations", "error_message")
    op.drop_column("lab_operations", "retry_at")
    op.drop_column("sandboxes", "cleanup_blocked")
