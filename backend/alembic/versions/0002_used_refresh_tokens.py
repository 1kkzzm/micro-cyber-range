"""Durable refresh-token revocation.

Revision ID: c2d4e6f80123
Revises: 88abdcbb04ca
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c2d4e6f80123"
down_revision: str | None = "88abdcbb04ca"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "used_refresh_tokens",
        sa.Column("jti_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("jti_hash", name=op.f("pk_used_refresh_tokens")),
    )
    op.create_index("ix_used_refresh_tokens_expires_at", "used_refresh_tokens", ["expires_at"])


def downgrade() -> None:
    op.drop_index("ix_used_refresh_tokens_expires_at", table_name="used_refresh_tokens")
    op.drop_table("used_refresh_tokens")
