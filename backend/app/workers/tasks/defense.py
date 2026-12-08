"""Automatic blue-team rounds (defense labs).

Each round is driven by the topology `defense:` block:

1. ``schedule_defense_rounds`` (Beat, every 10 s) starts the next round of every
   RUNNING sandbox that has a defense config.
2. ``start_defense_round`` records the round and runs the configured attacks
   automatically through the existing campaign chain.
3. ``evaluate_defense_round`` runs after ``round_seconds``: the SLA check proves
   the legitimate client still receives the service, and the Defense check
   proves the restricted client is blocked. Points are stored per round so a
   student cannot lose the points already earned in earlier rounds.
"""

from __future__ import annotations

import logging
import uuid
from contextlib import suppress
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.db.base import utcnow
from app.db.session import sync_session
from app.models import DefenseRound, Sandbox, SandboxStatus, Scenario
from app.services import event_bus
from app.services.checks import evaluate, plan_check
from app.workers.celery_app import celery_app
from app.workers.tasks.attacks import run_campaign
from orchestrator.runtime import DockerRuntime
from orchestrator.topology import parse_topology
from orchestrator.topology.schema import CheckSpec

logger = logging.getLogger(__name__)

EVAL_GRACE_SECONDS = 120


def _publish(sandbox_id: str, event: dict) -> None:
    try:
        event_bus.publish_sync(event_bus.sandbox_channel(sandbox_id), event)
    except Exception:  # noqa: BLE001 - events are display-only
        logger.exception("Cannot publish defense event for sandbox %s", sandbox_id)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _run_check(runtime: DockerRuntime, sandbox_id: str, spec: CheckSpec) -> bool:
    plan = plan_check(spec)
    result = runtime.exec(runtime.get_node(sandbox_id, plan.node), plan.command, timeout=10)
    return evaluate(plan, result.exit_code, result.output)


@celery_app.task(bind=True, soft_time_limit=300)
def start_defense_round(self, sandbox_id: str) -> str | None:
    """Open the next round and launch its attacks; returns the round id."""
    with sync_session() as db:
        sandbox = db.scalar(
            select(Sandbox).where(Sandbox.id == uuid.UUID(sandbox_id)).with_for_update()
        )
        if sandbox is None or sandbox.status != SandboxStatus.RUNNING:
            return None
        scenario = db.get(Scenario, sandbox.scenario_id)
        try:
            config = parse_topology(scenario.topology_yaml).defense
        except Exception:  # noqa: BLE001 - invalid stored YAML must not crash Beat
            logger.exception("Invalid topology for defense sandbox %s", sandbox_id)
            return None
        if config is None:
            return None
        running = db.scalar(
            select(DefenseRound.id).where(
                DefenseRound.sandbox_id == sandbox.id, DefenseRound.status == "running"
            )
        )
        completed = (
            db.scalar(
                select(func.max(DefenseRound.round_no)).where(DefenseRound.sandbox_id == sandbox.id)
            )
            or 0
        )
        if running is not None or completed >= config.rounds:
            return None
        row = DefenseRound(
            sandbox_id=sandbox.id,
            round_no=completed + 1,
            status="running",
            started_at=utcnow(),
            attack_keys=list(config.attack_keys),
            points=0,
        )
        db.add(row)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            return None
        round_id, round_no = str(row.id), row.round_no
        rounds, seconds, attack_keys = config.rounds, config.round_seconds, list(config.attack_keys)
        sid = str(sandbox.id)

    _publish(
        sid,
        {
            "type": "defense.round_started",
            "round": round_no,
            "rounds": rounds,
            "seconds": seconds,
            "attacks": attack_keys,
        },
    )
    try:
        run_campaign.run(sid, attack_keys)
    except Exception:  # noqa: BLE001 - the defensive checks still run
        logger.exception("Cannot launch automatic attacks for sandbox %s", sid)
    try:
        evaluate_defense_round.apply_async(args=[sid, round_id], countdown=seconds, retry=False)
    except Exception:  # noqa: BLE001 - Beat re-dispatches after the grace period
        logger.exception("Cannot schedule defense evaluation for sandbox %s", sid)
    return round_id


@celery_app.task(bind=True, soft_time_limit=300)
def evaluate_defense_round(self, sandbox_id: str, round_id: str) -> None:
    """Score one round: SLA (valid client) and Defense (restricted client)."""
    sid = sandbox_id
    round_uuid = uuid.UUID(round_id)
    with sync_session() as db:
        row = db.scalar(select(DefenseRound).where(DefenseRound.id == round_uuid).with_for_update())
        if row is None or row.status != "running":
            return
        sandbox = db.get(Sandbox, uuid.UUID(sandbox_id))
        if sandbox is None or sandbox.status != SandboxStatus.RUNNING:
            row.status = "failed"
            row.detail = "Sandbox không còn chạy"
            row.finished_at = utcnow()
            db.commit()
            return
        scenario = db.get(Scenario, sandbox.scenario_id)
        config = parse_topology(scenario.topology_yaml).defense
        if config is None:
            row.status = "failed"
            row.detail = "Scenario không còn khai báo defense"
            row.finished_at = utcnow()
            db.commit()
            return
        round_no = row.round_no

    runtime = None
    sla_ok = defense_ok = False
    detail = ""
    try:
        runtime = DockerRuntime()
        sla_ok = _run_check(runtime, sid, config.sla)
        defense_ok = _run_check(runtime, sid, config.defense)
    except Exception as exc:  # noqa: BLE001 - persist the failure on the round
        logger.exception("Defense round %s failed for sandbox %s", round_id, sandbox_id)
        detail = str(exc)[:500]
    finally:
        if runtime is not None:
            with suppress(Exception):
                runtime.client.close()
    points = (config.points.sla if sla_ok else 0) + (config.points.defense if defense_ok else 0)
    if not detail:
        detail = f"SLA {'PASS' if sla_ok else 'FAIL'} · Defense {'PASS' if defense_ok else 'FAIL'}"

    with sync_session() as db:
        row = db.get(DefenseRound, round_uuid)
        if row is None or row.status != "running":
            return
        row.status = "finished"
        row.finished_at = utcnow()
        row.sla_passed = sla_ok
        row.defense_passed = defense_ok
        row.points = points
        row.detail = detail
        db.commit()
    _publish(
        sid,
        {
            "type": "defense.round_finished",
            "round": round_no,
            "sla": sla_ok,
            "defense": defense_ok,
            "points": points,
        },
    )


@celery_app.task
def schedule_defense_rounds() -> int:
    """Beat: start the next round for every RUNNING defense sandbox."""
    now = utcnow()
    started = 0
    with sync_session() as db:
        rows = db.execute(
            select(Sandbox.id, Sandbox.scenario_id).where(Sandbox.status == SandboxStatus.RUNNING)
        ).all()
        configs: dict[uuid.UUID, object] = {}
        for sandbox_id, scenario_id in rows:
            if scenario_id not in configs:
                scenario = db.get(Scenario, scenario_id)
                try:
                    configs[scenario_id] = parse_topology(scenario.topology_yaml).defense
                except Exception:  # noqa: BLE001
                    configs[scenario_id] = None
            config = configs[scenario_id]
            if config is None:
                continue
            latest = db.scalar(
                select(DefenseRound)
                .where(DefenseRound.sandbox_id == sandbox_id)
                .order_by(DefenseRound.round_no.desc())
                .limit(1)
            )
            if latest is not None and latest.status == "running":
                deadline = _aware(latest.started_at) + timedelta(
                    seconds=config.round_seconds + EVAL_GRACE_SECONDS
                )
                if deadline <= now:
                    try:
                        evaluate_defense_round.apply_async(
                            args=[str(sandbox_id), str(latest.id)], retry=False
                        )
                    except Exception:  # noqa: BLE001
                        logger.exception("Cannot re-dispatch defense evaluation")
                continue
            done = latest.round_no if latest is not None else 0
            if done >= config.rounds:
                continue
            try:
                start_defense_round.delay(str(sandbox_id))
                started += 1
            except Exception:  # noqa: BLE001
                logger.exception("Cannot schedule defense round for %s", sandbox_id)
    return started
