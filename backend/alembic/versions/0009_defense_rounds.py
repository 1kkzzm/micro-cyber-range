"""Add automatic defense rounds and their per-round results."""

import sqlalchemy as sa
from alembic import op

revision = "d1a2b3c4e5f6"
down_revision = "c9e1d4256789"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "defense_rounds",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "sandbox_id", sa.Uuid(), sa.ForeignKey("sandboxes.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("round_no", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("sla_passed", sa.Boolean()),
        sa.Column("defense_passed", sa.Boolean()),
        sa.Column("points", sa.Integer(), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column("attack_keys", sa.JSON(), nullable=False),
        sa.UniqueConstraint("sandbox_id", "round_no", name="uq_defense_rounds_sandbox_id"),
    )
    op.create_index("ix_defense_rounds_sandbox_id", "defense_rounds", ["sandbox_id"])


def downgrade() -> None:
    op.drop_index("ix_defense_rounds_sandbox_id", table_name="defense_rounds")
    op.drop_table("defense_rounds")
