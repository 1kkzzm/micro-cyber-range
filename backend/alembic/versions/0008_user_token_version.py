"""Add user token_version for session invalidation and index audit_logs.created_at."""

import sqlalchemy as sa
from alembic import op

revision = "c9d1e4256789"
down_revision = "b8c0d3145678"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("token_version", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_audit_logs_created_at", table_name="audit_logs")
    op.drop_column("users", "token_version")
