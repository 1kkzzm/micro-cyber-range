"""Keep retired scenarios out of active lab lists."""

import sqlalchemy as sa
from alembic import op

revision = "e2b3c4d5f607"
down_revision = "d1a2b3c4e5f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "scenarios",
        sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("scenarios", "is_archived")
