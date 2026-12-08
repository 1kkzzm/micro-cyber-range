"""Apply durable lifecycle requests and publish committed state."""

from __future__ import annotations

import logging
from datetime import UTC, timedelta
from uuid import UUID

from sqlalchemy import and_, or_, select

from app.core.config import settings
from app.db.base import utcnow
from app.db.session import sync_session
from app.models import LabOperation, Sandbox, SandboxStatus, Scenario
from app.services import (
    desktop_access,
    event_bus,
    flag_service,
    lab_operations,
    routing_policy,
    scenario_bundle,
)
from app.services.sandbox_service import dispatch, transition
from app.workers import vpn_runtime
from app.workers.celery_app import celery_app
from app.workers.runtime_locks import runtime_lock
from orchestrator.engine import Orchestrator
from orchestrator.exceptions import AppArmorUnavailable
from orchestrator.network import get_driver
from orchestrator.runtime.docker_runtime import DockerRuntime
from orchestrator.state import SandboxState
from orchestrator.topology import parse_topology
from orchestrator.topology.schema import NodeKind

log = logging.getLogger(__name__)
S = SandboxStatus
MAX_ATTEMPTS = 3
TEARDOWN_RETRY_DELAY = timedelta(seconds=5)
RECOVER_AFTER = timedelta(seconds=150)


def build_engine() -> Orchestrator:
    runtime = (
        DockerRuntime(desktop_password=desktop_access.desktop_password)
        if settings.desktop_enabled
        else None
    )
    return Orchestrator(runtime=runtime, network=get_driver(settings.network_driver))


def _publish(sandbox_id: str, event: dict) -> None:
    try:
        event_bus.publish_sync(event_bus.sandbox_channel(sandbox_id), event)
    except Exception:
        log.warning("Lab event %s was not delivered for %s", event["type"], sandbox_id)


def _status_event(sb: Sandbox) -> dict:
    return {
        "type": "sandbox.status",
        "status": sb.status,
        "lifecycle_revision": sb.lifecycle_revision,
        "runtime_generation": sb.runtime_generation,
        "provision_seconds": sb.provision_seconds,
    }


def _progress(sandbox_id: str, revision: int):
    step_order = 0

    def emit(event: dict) -> None:
        nonlocal step_order
        if event["type"] == "provision.step":
            step_order += 1
            _publish(
                sandbox_id, {**event, "lifecycle_revision": revision, "step_order": step_order}
            )

    return emit


def _teardown(engine, sandbox: Sandbox) -> None:
    try:
        if sandbox.runtime_state and sandbox.runtime_state.get("vpn"):
            vpn_runtime.deactivate(engine.runtime, SandboxState.from_dict(sandbox.runtime_state))
    finally:
        engine.teardown(str(sandbox.id))


def _perform(engine, sb: Sandbox, scenario: Scenario, op: LabOperation, resumed: bool):
    sid = str(sb.id)
    action = op.action
    if action == "destroy" and op.node is None:
        if sb.needs_cleanup or sb.runtime_state:
            _teardown(engine, sb)
        return None

    base_dir = scenario_bundle.assets_path(scenario.assets_dir, scenario.slug)
    topo = parse_topology(scenario.topology_yaml, base_dir=base_dir)
    if not routing_policy.supports_configured_runtime(topo):
        raise ValueError("Unsupported managed lab topology")
    vpn = next((node for node in topo.nodes if node.kind == NodeKind.VPN), None)
    if op.node is None and action in {"provision", "reset"}:
        if resumed or action == "reset":
            engine.runtime.require_apparmor()
            _teardown(engine, sb)
        flags = {
            challenge.key: flag_service.generate_flag(sid, challenge.key)
            for challenge in topo.challenges
            if challenge.type == "flag" and challenge.flag and challenge.flag.inject
        }
        state = engine.provision(
            sid,
            topo,
            base_dir=base_dir,
            flags=flags,
            on_event=_progress(sid, sb.lifecycle_revision),
        )
        for router in topo.nodes:
            if not router.files:
                continue
            container = engine.runtime.get(state.nodes[router.name].container_id)
            result = engine.runtime.exec(container, ["/usr/bin/vtysh", "-b"], timeout=10)
            if result.exit_code != 0:
                raise RuntimeError(f"{router.name}: could not load integrated FRR config")
        if vpn is not None:
            vpn_runtime.activate(engine.runtime, state, vpn)
        return state
    if resumed and op.node is not None and action == "restart":
        # A lost result cannot tell us whether it is safe to restart again.
        raise RuntimeError("Node restart was interrupted")
    state = SandboxState.from_dict(sb.runtime_state)
    names = [op.node] if op.node is not None else [node.name for node in topo.nodes]
    changes_vpn = vpn is not None and vpn.name in names
    if changes_vpn and action == "restart":
        engine.runtime.require_apparmor()
    if changes_vpn and action in {"stop", "restart"}:
        vpn_runtime.deactivate(engine.runtime, state)
    for name in names:
        engine.node_action(sid, name, action, topology=topo, state=state)
    if changes_vpn and action in {"start", "restart"}:
        try:
            vpn_runtime.activate(engine.runtime, state, vpn)
        except Exception:
            engine.node_action(sid, vpn.name, "stop", topology=topo, state=state)
            raise
    return state


def _claim(job_id: UUID, sandbox_id: UUID):
    with sync_session() as db:
        sb = db.scalar(select(Sandbox).where(Sandbox.id == sandbox_id).with_for_update())
        op = db.get(LabOperation, job_id)
        if sb is None or op is None or op.status not in lab_operations.BUSY:
            return None
        now = utcnow()
        if op.retry_at is not None:
            if not lab_operations.is_expired(op.retry_at):
                return None
        elif op.status == "running":
            updated = op.updated_at
            if updated.tzinfo is None:
                updated = updated.replace(tzinfo=UTC)
            if updated > now - RECOVER_AFTER:
                return None
        known_action = op.action in lab_operations.OPERATION_TRANSITIONS or op.action == "provision"
        if op.node is not None:
            expected = S.RUNNING
        elif op.action == "provision":
            expected = S.PROVISIONING if op.status == "running" else S.PENDING
        else:
            expected = lab_operations.OPERATION_TRANSITIONS[op.action][1] if known_action else None
        if (not known_action and op.node is None) or sb.status != expected:
            op.status = "cancelled"
            op.updated_at = utcnow()
            op.retry_at = None
            return None
        resumed = op.status == "running"
        if op.action == "provision" and not resumed:
            transition(sb, S.PROVISIONING)
        sb.lifecycle_revision += 1
        op.status = "running"
        op.retry_at = None
        exhausted = op.attempts >= MAX_ATTEMPTS
        if not exhausted:
            op.attempts += 1
        op.updated_at = now
        # A failed provision that already cleaned up must never teardown an old prefix.
        if op.action != "destroy":
            sb.needs_cleanup = True
        scenario = db.get(Scenario, sb.scenario_id)
        return sb, scenario, op, resumed, exhausted


def _complete(sandbox_id: UUID, job_id: UUID, state: SandboxState | None) -> list[dict]:
    events: list[dict] = []
    with sync_session() as db:
        sb = db.scalar(select(Sandbox).where(Sandbox.id == sandbox_id).with_for_update())
        op = db.get(LabOperation, job_id)
        action = op.action
        if op.node is None and action == "destroy":
            transition(sb, S.DESTROYED)
            sb.destroyed_at = utcnow()
            sb.runtime_state = None
            sb.needs_cleanup = False
            sb.cleanup_blocked = False
            for node in sb.nodes:
                node.container_name = None
                node.status = "stopped"
            events.append({"type": "sandbox.destroyed"})
        else:
            generation = (
                str(job_id)
                if op.node is None and action in {"provision", "reset"}
                else sb.runtime_generation
            )
            sb.runtime_state = {**state.to_dict(), "generation": generation}
            for node in sb.nodes:
                if op.node is not None and node.name != op.node:
                    continue
                result = state.nodes[node.name]
                node.status, node.container_name = result.status, result.container_name
                events.append({"type": "node.status", "node": node.name, "status": node.status})
            if op.node is None and action == "stop":
                transition(sb, S.STOPPED)
            elif op.node is None:
                transition(sb, S.RUNNING)
                if sb.started_at is None:
                    sb.started_at = utcnow()
                    sb.expires_at = sb.started_at + timedelta(minutes=settings.sandbox_ttl_minutes)
                if action in {"provision", "reset"}:
                    sb.cleanup_blocked = False
                    sb.provision_seconds = state.provision_seconds
                events.append({"type": "provision.done", "seconds": sb.provision_seconds or 0})
        sb.error_message = None
        op.status = "succeeded"
        op.updated_at = utcnow()
        sb.lifecycle_revision += 1
        committed = _status_event(sb)
    return [
        {**event, "lifecycle_revision": committed["lifecycle_revision"]} for event in events
    ] + [committed]


def _fail(sandbox_id: UUID, job_id: UUID, *, cleaned: bool) -> list[dict]:
    with sync_session() as db:
        sb = db.scalar(select(Sandbox).where(Sandbox.id == sandbox_id).with_for_update())
        op = db.get(LabOperation, job_id)
        op.updated_at = utcnow()
        teardown = op.node is None and op.action == "destroy"
        if teardown and op.attempts < MAX_ATTEMPTS:
            op.retry_at = op.updated_at + TEARDOWN_RETRY_DELAY
            return []
        op.status = "failed"
        op.retry_at = None
        op.error_message = f"Không thể hoàn tất thao tác {op.action}. Mã xử lý: {job_id}"
        sb.error_message = op.error_message
        sb.lifecycle_revision += 1
        if op.node is not None:
            for node in sb.nodes:
                if node.name == op.node:
                    node.status = "error"
            event = {"type": "node.status", "node": op.node, "status": "error"}
            return [{**event, "lifecycle_revision": sb.lifecycle_revision}, _status_event(sb)]
        transition(sb, S.ERROR)
        if teardown:
            sb.cleanup_blocked = True
            log.error("Operator cleanup required: sandbox=%s job=%s", sandbox_id, job_id)
        if cleaned:
            sb.needs_cleanup = False
            sb.cleanup_blocked = False
            sb.runtime_state = None
        for node in sb.nodes:
            node.status = "error"
            if cleaned:
                node.container_name = None
        return [
            {"type": "provision.failed", "lifecycle_revision": sb.lifecycle_revision},
            _status_event(sb),
        ]


@celery_app.task(ignore_result=True, soft_time_limit=120, time_limit=140)
def execute_lab_job(job_id: str) -> None:
    uid = UUID(job_id)
    with sync_session() as db:
        found = db.get(LabOperation, uid)
        if found is None or found.status not in lab_operations.BUSY:
            return
        sandbox_id = found.sandbox_id
    with runtime_lock(sandbox_id) as acquired:
        if not acquired:
            return
        claimed = _claim(uid, sandbox_id)
        if claimed is None:
            return
        sb, scenario, op, resumed, exhausted = claimed
        engine = None
        sid = str(sandbox_id)
        _publish(sid, _status_event(sb))
        try:
            if exhausted:
                raise RuntimeError("Lifecycle retry budget exhausted")
            no_runtime = op.action == "destroy" and not (sb.needs_cleanup or sb.runtime_state)
            if not no_runtime:
                engine = build_engine()
            state = _perform(engine, sb, scenario, op, resumed)
        except Exception as exc:
            log.exception("Lifecycle operation %s failed", job_id)
            preflight_failed = isinstance(exc, AppArmorUnavailable)
            cleaned = preflight_failed and op.action == "provision" and not resumed
            if (
                not preflight_failed
                and engine is not None
                and op.node is None
                and op.action in {"provision", "reset"}
            ):
                try:
                    engine.teardown(sid)
                    cleaned = True
                except Exception:
                    log.exception("Lifecycle cleanup for %s failed", job_id)
            for event in _fail(sandbox_id, uid, cleaned=cleaned):
                _publish(sid, event)
            return
        for event in _complete(sandbox_id, uid, state):
            _publish(sid, event)


@celery_app.task(ignore_result=True)
def recover_lab_jobs() -> int:
    now = utcnow()
    cutoff = now - RECOVER_AFTER
    with sync_session() as db:
        jobs = db.scalars(
            select(LabOperation.id)
            .where(
                or_(
                    LabOperation.status == "queued",
                    and_(
                        LabOperation.status == "running",
                        or_(
                            LabOperation.retry_at <= now,
                            and_(
                                LabOperation.retry_at.is_(None), LabOperation.updated_at <= cutoff
                            ),
                        ),
                    ),
                )
            )
            .order_by(LabOperation.updated_at)
            .limit(32)
        ).all()
    sent = 0
    for job in jobs:
        try:
            dispatch(str(job))
        except Exception:
            log.warning("Cannot redispatch lab jobs: broker unavailable")
            break
        sent += 1
    return sent
