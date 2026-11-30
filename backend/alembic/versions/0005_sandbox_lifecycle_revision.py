"""Track the order of sandbox lifecycle snapshots and events."""

import sqlalchemy as sa
from alembic import op

revision = "d6f8a1023456"
down_revision = "b4c6e8a01234"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "sandboxes",
        sa.Column("lifecycle_revision", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_column("sandboxes", "lifecycle_revision")
