import asyncio
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import func, select

from app.core.config import settings
from app.db.session import AsyncSessionLocal, sync_session
from app.models import (
    Award,
    Challenge,
    ChallengeType,
    Sandbox,
    SandboxNode,
    SandboxStatus,
    Scenario,
    User,
    UserRole,
)
from app.services.scoring_service import manual_grade
from app.workers.tasks.scoring import run_checks


@pytest.mark.skipif(
    not settings.database_url.startswith("postgresql"),
    reason="Requires PostgreSQL row and foreign-key locks",
)
def test_manual_grade_can_finish_while_worker_is_checking():
    with sync_session() as db:
        owner = User(username="owner", email="owner@example.org", password_hash="unused")
        grader = User(
            username="grader",
            email="grader@example.org",
            password_hash="unused",
            role=UserRole.INSTRUCTOR,
        )
        scenario = Scenario(slug="concurrent-grade", title="Concurrency", topology_yaml="{}")
        db.add_all([owner, grader, scenario])
        db.flush()
        sandbox = Sandbox(
            scenario_id=scenario.id,
            owner_id=owner.id,
            status=SandboxStatus.RUNNING,
        )
        db.add(sandbox)
        db.flush()
        sandbox_id = sandbox.id
        db.add(SandboxNode(sandbox_id=sandbox_id, name="pc", kind="host", container_name="fixture"))
        db.add(
            Challenge(
                scenario_id=scenario.id,
                key="health",
                title="Health",
                type=ChallengeType.CHECK,
                points=10,
                spec={"check": {"kind": "command", "node": "pc", "command": "true"}},
            )
        )

    checking = Event()
    release = Event()

    def probe(*args, **kwargs):
        checking.set()
        assert release.wait(20), "worker probe was never released"
        return MagicMock(exit_code=0, output="")

    async def grade():
        async with AsyncSessionLocal() as db:
            return await manual_grade(db, sandbox_id, "health", grader)

    with (
        patch("app.workers.tasks.scoring.DockerRuntime") as runtime,
        patch("app.workers.tasks.scoring.event_bus.publish_sync"),
        patch("app.services.scoring_service._notify", new=AsyncMock()),
        ThreadPoolExecutor(max_workers=2) as pool,
    ):
        runtime.return_value.exec.side_effect = probe
        worker = pool.submit(run_checks, str(sandbox_id))
        try:
            assert checking.wait(10), "worker did not start the probe"
            duplicate = pool.submit(run_checks, str(sandbox_id))
            assert duplicate.result(timeout=5) == []
            manual = pool.submit(lambda: asyncio.run(grade()))
            result = manual.result(timeout=5)
            assert result.points_awarded == 10
        finally:
            release.set()
        assert worker.result(timeout=10) == [
            {"type": "check.result", "challenge": "health", "passed": True},
        ]
        runtime.return_value.exec.assert_called_once()

    with sync_session() as db:
        assert db.scalar(select(func.count()).select_from(Award)) == 1
        assert db.scalar(select(func.sum(Award.points))) == 10
