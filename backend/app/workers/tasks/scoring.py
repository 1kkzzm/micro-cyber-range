"""Periodic defensive checks on nodes belonging to a running sandbox."""

import logging
import re
import time
import uuid
from dataclasses import dataclass

from docker.errors import DockerException
from redis.exceptions import RedisError, WatchError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.core.config import settings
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
from app.services import checks, event_bus, scoring_service
from app.workers.celery_app import celery_app
from orchestrator.runtime import DockerRuntime

_LOCK_KEY_PREFIX = "checks:lock:"


@dataclass(frozen=True)
class _PendingCheck:
    challenge_id: uuid.UUID
    challenge_key: str
    points: int
    spec: dict


@dataclass(frozen=True)
class _CheckOutcome:
    challenge_id: uuid.UUID
    challenge_key: str
    points: int
    passed: bool
    detail: str
    duration_ms: int


def _acquire_check_lease(sandbox_id: str, ttl_seconds: int) -> str | None:
    """Acquire per-sandbox distributed lease; returns None if already locked or no-op token on Redis failure."""
    token = uuid.uuid4().hex
    try:
        acquired = event_bus.get_sync_redis().set(
            f"{_LOCK_KEY_PREFIX}{sandbox_id}", token, nx=True, ex=ttl_seconds
        )
        return token if acquired else None
    except RedisError:
        logging.getLogger(__name__).warning(
            "Check lock Redis unavailable; continuing", exc_info=True
        )
        return "redis-unavailable"


def _release_check_lease(sandbox_id: str, token: str | None) -> None:
    if not token or token == "redis-unavailable":
        return
    key = f"{_LOCK_KEY_PREFIX}{sandbox_id}"
    try:
        client = event_bus.get_sync_redis()
        with client.pipeline() as pipe:
            pipe.watch(key)
            current = pipe.get(key)
            current_str = current.decode() if isinstance(current, bytes) else current
            if current_str == token:
                pipe.multi()
                pipe.delete(key)
                pipe.execute()
    except (WatchError, RedisError):
        pass


@celery_app.task
def run_checks_all() -> int:
    with sync_session() as db:
        ids = db.scalars(select(Sandbox.id).where(Sandbox.status == SandboxStatus.RUNNING)).all()
    for sid in ids:
        run_checks.apply_async(args=[str(sid)], expires=settings.check_interval_seconds)
    return len(ids)


@celery_app.task
def run_checks(sandbox_id: str) -> list[dict]:
    sid = uuid.UUID(sandbox_id)
    lease_token = _acquire_check_lease(
        sandbox_id, ttl_seconds=max(120, settings.check_interval_seconds * 4)
    )
    if lease_token is None:
        return []

    events: list[dict] = []
    score_event = None
    try:
        with sync_session() as db:
            sandbox = db.scalar(
                select(Sandbox).where(Sandbox.id == sid, Sandbox.status == SandboxStatus.RUNNING)
            )
            if sandbox is None:
                return []
            solved = select(Award.challenge_id).where(Award.sandbox_id == sandbox.id)
            pending_rows = db.scalars(
                select(Challenge).where(
                    Challenge.scenario_id == sandbox.scenario_id,
                    Challenge.type == ChallengeType.CHECK,
                    Challenge.id.not_in(solved),
                )
            ).all()
            if not pending_rows:
                return []
            owner_id = sandbox.owner_id
            scenario_id = sandbox.scenario_id
            runtime_generation = sandbox.runtime_generation
            lifecycle_revision = sandbox.lifecycle_revision
            nodes = {
                node.name: node.container_name for node in sandbox.nodes if node.container_name
            }
            pending = [
                _PendingCheck(c.id, c.key, c.points, dict(c.spec or {})) for c in pending_rows
            ]

        outcomes: list[_CheckOutcome] = []
        runtime = DockerRuntime()
        try:
            for item in pending:
                start = time.monotonic()
                passed = False
                detail = "Cấu hình check không hợp lệ"
                try:
                    plans = checks.plan_challenge_checks(item.spec)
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
                outcomes.append(
                    _CheckOutcome(
                        challenge_id=item.challenge_id,
                        challenge_key=item.challenge_key,
                        points=item.points,
                        passed=passed,
                        detail=detail,
                        duration_ms=int((time.monotonic() - start) * 1000),
                    )
                )
        finally:
            runtime.client.close()

        awarded_any = False
        with sync_session() as db:
            current = db.scalar(
                select(Sandbox)
                .where(Sandbox.id == sid, Sandbox.status == SandboxStatus.RUNNING)
                .with_for_update(key_share=True)
            )
            if (
                current is None
                or current.runtime_generation != runtime_generation
                or current.lifecycle_revision != lifecycle_revision
            ):
                return []
            for outcome in outcomes:
                db.add(
                    CheckResult(
                        sandbox_id=sid,
                        challenge_id=outcome.challenge_id,
                        passed=outcome.passed,
                        detail=outcome.detail,
                        duration_ms=outcome.duration_ms,
                    )
                )
                if outcome.passed:
                    db.execute(scoring_service.score_owner_lock(owner_id))
                    inserted = db.scalar(
                        insert(Award)
                        .values(
                            sandbox_id=sid,
                            user_id=owner_id,
                            challenge_id=outcome.challenge_id,
                            source=AwardSource.CHECK,
                            points=outcome.points,
                        )
                        .on_conflict_do_nothing(index_elements=["sandbox_id", "challenge_id"])
                        .returning(Award.id)
                    )
                    if inserted is not None:
                        awarded_any = True
                events.append(
                    {
                        "type": "check.result",
                        "challenge": outcome.challenge_key,
                        "passed": outcome.passed,
                    }
                )
            if awarded_any:
                total = db.scalar(scoring_service.score_query(current))
                score_event = {
                    "type": "score.updated",
                    "scenario_id": str(scenario_id),
                    "user_id": str(owner_id),
                    "score": total,
                }
    finally:
        _release_check_lease(sandbox_id, lease_token)

    try:
        if score_event:
            event_bus.publish_sync(event_bus.SCOREBOARD_CHANNEL, score_event)
        for event in events:
            event_bus.publish_sync(event_bus.sandbox_channel(sandbox_id), event)
    except Exception:  # noqa: BLE001 - grading is already committed
        logging.getLogger(__name__).exception("Check notification failed")
    return events
