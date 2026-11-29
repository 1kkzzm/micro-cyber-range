"""Chạy migration thật thay vì chỉ dựa vào Base.metadata.create_all của fixture."""

import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path


def test_refresh_migration_upgrade_downgrade(tmp_path):
    database = tmp_path / "migration.db"
    env = {**os.environ, "CR_DATABASE_URL": f"sqlite+aiosqlite:///{database.as_posix()}"}

    def migrate(*args):
        result = subprocess.run(
            [sys.executable, "-m", "alembic", *args],
            cwd=Path(__file__).resolve().parents[1],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stdout + result.stderr

    migrate("upgrade", "c2d4e6f80123")
    with closing(sqlite3.connect(database)) as db:
        assert db.execute("SELECT version_num FROM alembic_version").fetchone() == ("c2d4e6f80123",)
        columns = {row[1]: row for row in db.execute("PRAGMA table_info(used_refresh_tokens)")}
        assert set(columns) == {"jti_hash", "expires_at"}
        assert columns["jti_hash"][5] == 1  # Khóa chính, bảo vệ rotation đồng thời.
        indexes = {row[1] for row in db.execute("PRAGMA index_list(used_refresh_tokens)")}
        assert "ix_used_refresh_tokens_expires_at" in indexes
    migrate("downgrade", "88abdcbb04ca")
    with closing(sqlite3.connect(database)) as db:
        assert (
            db.execute("SELECT name FROM sqlite_master WHERE name='used_refresh_tokens'").fetchone()
            is None
        )
        assert db.execute("SELECT name FROM sqlite_master WHERE name='users'").fetchone()
    migrate("upgrade", "head")
    migrate("check")  # Model và schema sau tất cả migration phải thống nhất.
