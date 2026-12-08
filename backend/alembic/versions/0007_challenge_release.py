"""Record the first publication of each challenge."""

import sqlalchemy as sa
from alembic import op

revision = "b8c0d3145678"
down_revision = "a7b9c2034567"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("challenges", sa.Column("first_published_at", sa.DateTime(timezone=True)))
    op.add_column(
        "challenges",
        sa.Column("release_tracked", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    challenges = sa.table(
        "challenges",
        sa.column("scenario_id"),
        sa.column("first_published_at"),
        sa.column("release_tracked", sa.Boolean()),
    )
    scenarios = sa.table(
        "scenarios",
        sa.column("id"),
        sa.column("version", sa.Integer()),
        sa.column("is_published", sa.Boolean()),
        sa.column("first_published_at"),
    )
    # Version one of a scenario that was created published has not gained any challenges since release.
    known_release = (
        sa.select(scenarios.c.first_published_at)
        .where(
            scenarios.c.id == challenges.c.scenario_id,
            scenarios.c.version == 1,
            scenarios.c.is_published.is_(True),
        )
        .scalar_subquery()
    )
    # Drafts at version one have never been published. Other existing rows may already have been visible.
    unpublished_drafts = sa.select(scenarios.c.id).where(
        scenarios.c.version == 1,
        scenarios.c.is_published.is_(False),
        scenarios.c.first_published_at.is_(None),
    )
    op.execute(
        challenges.update().values(
            first_published_at=known_release,
            release_tracked=sa.or_(
                known_release.is_not(None), challenges.c.scenario_id.in_(unpublished_drafts)
            ),
        )
    )


def downgrade() -> None:
    op.drop_column("challenges", "release_tracked")
    op.drop_column("challenges", "first_published_at")
