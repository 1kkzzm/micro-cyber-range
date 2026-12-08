"""Add learning metadata while preserving existing scenarios, challenges and awards."""

import sqlalchemy as sa
import yaml
from alembic import context, op

revision = "a7b9c2034567"
down_revision = "d6f8a1023456"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("scenarios", sa.Column("first_published_at", sa.DateTime(timezone=True)))
    op.add_column(
        "scenarios",
        sa.Column("learning_topic", sa.String(80), nullable=False, server_default="General"),
    )
    op.add_column(
        "scenarios", sa.Column("learning_order", sa.Integer(), nullable=False, server_default="0")
    )
    op.add_column("challenges", sa.Column("category", sa.String(80)))
    op.add_column("challenges", sa.Column("difficulty", sa.String(10)))
    op.add_column("challenges", sa.Column("rating", sa.Integer()))
    op.create_index("ix_awards_challenge_user", "awards", ["challenge_id", "user_id"])

    if context.is_offline_mode():
        return
    connection = op.get_bind()
    scenarios = sa.table(
        "scenarios", sa.column("id"), sa.column("topology_yaml"), sa.column("learning_topic")
    )
    for row in connection.execute(sa.select(scenarios.c.id, scenarios.c.topology_yaml)).all():
        try:
            tags = yaml.safe_load(row.topology_yaml)["metadata"].get("tags", [])
        except (yaml.YAMLError, TypeError, KeyError, AttributeError, RecursionError):
            continue
        if isinstance(tags, list) and tags and isinstance(tags[0], str) and tags[0].strip():
            connection.execute(
                scenarios.update()
                .where(scenarios.c.id == row.id)
                .values(learning_topic=tags[0].strip()[:80])
            )


def downgrade() -> None:
    op.drop_index("ix_awards_challenge_user", table_name="awards")
    for column in ("rating", "difficulty", "category"):
        op.drop_column("challenges", column)
    for column in ("learning_order", "learning_topic", "first_published_at"):
        op.drop_column("scenarios", column)
