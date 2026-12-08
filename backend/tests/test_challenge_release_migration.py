from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect


def test_release_migration_preserves_known_dates_and_marks_ambiguous_history(monkeypatch):
    path = Path(__file__).resolve().parents[1] / "alembic/versions/0007_challenge_release.py"
    spec = spec_from_file_location("challenge_release_migration", path)
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)

    with create_engine("sqlite://").begin() as db:
        db.exec_driver_sql(
            "CREATE TABLE scenarios (id TEXT PRIMARY KEY, version INT, is_published BOOLEAN, first_published_at DATETIME)"
        )
        db.exec_driver_sql("CREATE TABLE challenges (id TEXT PRIMARY KEY, scenario_id TEXT)")
        old_date = "2026-11-01 12:00:00"
        for name, version, published, date in (
            ("known", 1, True, old_date),
            ("legacy", 1, True, None),
            ("edited", 2, True, old_date),
            ("unpublished-history", 2, False, None),
            ("draft", 1, False, None),
        ):
            db.exec_driver_sql(
                "INSERT INTO scenarios VALUES (?, ?, ?, ?)", (name, version, published, date)
            )
            db.exec_driver_sql("INSERT INTO challenges VALUES (?, ?)", (name, name))

        monkeypatch.setattr(migration, "op", Operations(MigrationContext.configure(db)))
        migration.upgrade()
        rows = db.exec_driver_sql(
            "SELECT id, first_published_at, release_tracked FROM challenges ORDER BY id"
        ).all()
        assert rows == [
            ("draft", None, 1),
            ("edited", None, 0),
            ("known", old_date, 1),
            ("legacy", None, 0),
            ("unpublished-history", None, 0),
        ]
        migration.downgrade()
        assert [column["name"] for column in inspect(db).get_columns("challenges")] == [
            "id",
            "scenario_id",
        ]
        assert db.exec_driver_sql("SELECT COUNT(*) FROM challenges").scalar_one() == 5
