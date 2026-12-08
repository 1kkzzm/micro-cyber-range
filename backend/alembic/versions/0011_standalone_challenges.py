"""Record submissions and awards for challenges without a sandbox."""

import sqlalchemy as sa
from alembic import op

revision = "f3c4d5e6a718"
down_revision = "e2b3c4d5f607"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("scenarios", sa.Column("source_yaml", sa.Text(), nullable=True))
    with op.batch_alter_table("submissions") as table:
        table.alter_column("sandbox_id", nullable=True)
    with op.batch_alter_table("awards") as table:
        table.alter_column("sandbox_id", nullable=True)
    op.create_index(
        "uq_awards_standalone",
        "awards",
        ["user_id", "challenge_id"],
        unique=True,
        postgresql_where=sa.text("sandbox_id IS NULL"),
        sqlite_where=sa.text("sandbox_id IS NULL"),
    )


def downgrade() -> None:
    scenarios = sa.table("scenarios", sa.column("source_yaml"))
    authored = (
        sa.select(sa.literal(1)).select_from(scenarios).where(scenarios.c.source_yaml.is_not(None))
    )
    if op.get_bind().execute(authored.limit(1)).first():
        raise RuntimeError("Scenario delivery settings require this migration")
    for name in ("awards", "submissions"):
        table = sa.table(name, sa.column("sandbox_id"))
        query = sa.select(sa.literal(1)).select_from(table).where(table.c.sandbox_id.is_(None))
        if op.get_bind().execute(query.limit(1)).first():
            raise RuntimeError("Standalone challenge history requires this migration")
    op.drop_index("uq_awards_standalone", table_name="awards")
    with op.batch_alter_table("awards") as table:
        table.alter_column("sandbox_id", nullable=False)
    with op.batch_alter_table("submissions") as table:
        table.alter_column("sandbox_id", nullable=False)
    op.drop_column("scenarios", "source_yaml")
