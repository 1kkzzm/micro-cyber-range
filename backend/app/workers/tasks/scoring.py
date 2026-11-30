"""Periodic defensive checks on nodes belonging to a running sandbox."""

import logging
import re
import time
import uuid

from docker.errors import DockerException
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from app.db.session import sync_session
from app.models import (
    Award,
    AwardSource,
    Challenge,
    ChallengeType,
    CheckResult,
    Sandbox,
    SandboxStatus,
)
from app.services import checks, event_bus
from app.workers.celery_app import celery_app
from orchestrator.runtime import DockerRuntime


@celery_app.task
def run_checks_all() -> int:
    with sync_session() as db:
        ids = db.scalars(select(Sandbox.id).where(Sandbox.status == SandboxStatus.RUNNING)).all()
    for sid in ids:
        run_checks.delay(str(sid))
    return len(ids)


@celery_app.task
def run_checks(sandbox_id: str) -> list[dict]:
    events = []
    score_event = None
    with sync_session() as db:
        sandbox = db.scalar(
            select(Sandbox)
            .where(Sandbox.id == uuid.UUID(sandbox_id), Sandbox.status == SandboxStatus.RUNNING)
            # Serialize checks without blocking award/submission foreign-key checks.
            .with_for_update(skip_locked=True, key_share=True)
        )
        if sandbox is None:
            return []
        solved = select(Award.challenge_id).where(Award.sandbox_id == sandbox.id)
        pending = db.scalars(
            select(Challenge).where(
                Challenge.scenario_id == sandbox.scenario_id,
                Challenge.type == ChallengeType.CHECK,
                Challenge.id.not_in(solved),
            )
        ).all()
        if not pending:
            return []
        nodes = {node.name: node.container_name for node in sandbox.nodes if node.container_name}
        runtime = DockerRuntime()
        try:
            for challenge in pending:
                start = time.monotonic()
                passed = False
                detail = "Cấu hình check không hợp lệ"
                try:
                    plans = checks.plan_challenge_checks(challenge.spec)
                except (ValueError, TypeError, KeyError, re.error):
                    plans = []
                for plan in plans:
                    passed = False
                    if plan.node not in nodes:
                        detail = "Node chưa sẵn sàng"
                        break
                    try:
                        result = runtime.exec(
                            runtime.get(nodes[plan.node]), plan.command, timeout=5
                        )
                        passed = checks.evaluate(plan, result.exit_code, result.output)
                        detail = "Đạt" if passed else "Chưa đạt"
                    except (DockerException, OSError, ValueError, re.error):
                        detail = "Không thể thực hiện check trên node"
                    if not passed:
                        break
                db.add(
                    CheckResult(
                        sandbox_id=sandbox.id,
                        challenge_id=challenge.id,
                        passed=passed,
                        detail=detail,
                        duration_ms=int((time.monotonic() - start) * 1000),
                    )
                )
                if passed:
                    db.execute(
                        insert(Award)
                        .values(
                            sandbox_id=sandbox.id,
                            user_id=sandbox.owner_id,
                            challenge_id=challenge.id,
                            source=AwardSource.CHECK,
                            points=challenge.points,
                        )
                        .on_conflict_do_nothing(index_elements=["sandbox_id", "challenge_id"])
                    )
                events.append(
                    {"type": "check.result", "challenge": challenge.key, "passed": passed}
                )
        finally:
            runtime.client.close()
        if any(event["passed"] for event in events):
            total = db.scalar(
                select(func.sum(Award.points))
                .join(Sandbox)
                .where(
                    Sandbox.scenario_id == sandbox.scenario_id, Award.user_id == sandbox.owner_id
                )
            )
            score_event = {
                "type": "score.updated",
                "scenario_id": str(sandbox.scenario_id),
                "user_id": str(sandbox.owner_id),
                "score": total,
            }
    try:
        if score_event:
            event_bus.publish_sync(event_bus.SCOREBOARD_CHANNEL, score_event)
        for event in events:
            event_bus.publish_sync(event_bus.sandbox_channel(sandbox_id), event)
    except Exception:  # noqa: BLE001 - grading is already committed
        logging.getLogger(__name__).exception("Check notification failed")
    return events
