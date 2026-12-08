from __future__ import annotations

import logging
import uuid

from fastapi import APIRouter, HTTPException, Query, status
from kombu.exceptions import OperationalError
from redis.exceptions import RedisError
from sqlalchemy import func, select
from starlette.concurrency import run_in_threadpool

from app.api.deps import CurrentUser, DbSession, StaffUser
from app.db.base import utcnow
from app.models import (
    AttackRun,
    DefenseRound,
    IdsAlert,
    JobStatus,
    Sandbox,
    SandboxStatus,
    Scenario,
    UserRole,
)
from app.schemas.activity import (
    AttackCatalogItem,
    AttackRunCreate,
    AttackRunOut,
    DefenseRoundOut,
    DefenseStatus,
    IdsAlertOut,
)
from app.schemas.common import JobAccepted, Page
from app.services import audit
from app.services.routing_policy import supports_configured_runtime
from app.workers.tasks.attacks import apply_traffic_request, resolve_attack_args, run_campaign
from app.workers.tasks.attacks import run_attack as run_attack_task
from orchestrator.topology import parse_topology
from orchestrator.topology.schema import TrafficProfile
from orchestrator.traffic import traffic_command

router = APIRouter(prefix="/sandboxes/{sandbox_id}", tags=["attacks & traffic"])
logger = logging.getLogger(__name__)


async def _load_running_sandbox(db: DbSession, sandbox_id: uuid.UUID) -> Sandbox:
    sandbox = await db.get(Sandbox, sandbox_id)
    if sandbox is None:
        raise HTTPException(404, "Không tìm thấy sandbox")
    if sandbox.status != SandboxStatus.RUNNING:
        raise HTTPException(409, "Sandbox chưa chạy")
    return sandbox


@router.get(
    "/defense",
    response_model=DefenseStatus,
    summary="Trạng thái defense theo lượt của sandbox",
)
async def defense_status(sandbox_id: uuid.UUID, db: DbSession, user: CurrentUser):
    """Round history and points for a scenario with a `defense:` block."""
    sandbox = await db.get(Sandbox, sandbox_id)
    if sandbox is None:
        raise HTTPException(404, "Không tìm thấy sandbox")
    if user.role == UserRole.STUDENT and sandbox.owner_id != user.id:
        raise HTTPException(403, "Sandbox thuộc người dùng khác")
    scenario = await db.get(Scenario, sandbox.scenario_id)
    try:
        config = parse_topology(scenario.topology_yaml).defense
    except Exception:  # noqa: BLE001 - an old/broken scenario simply has no defense
        config = None
    rows = (
        await db.scalars(
            select(DefenseRound)
            .where(DefenseRound.sandbox_id == sandbox.id)
            .order_by(DefenseRound.round_no)
        )
    ).all()
    history = [DefenseRoundOut.model_validate(row) for row in rows]
    if config is None:
        return DefenseStatus(
            enabled=False, total_points=sum(row.points for row in rows), history=history
        )
    return DefenseStatus(
        enabled=True,
        rounds=config.rounds,
        round_seconds=config.round_seconds,
        points_sla=config.points.sla,
        points_defense=config.points.defense,
        total_points=sum(row.points for row in rows),
        history=history,
    )


@router.get(
    "/attacks",
    response_model=list[AttackCatalogItem],
    summary="Danh mục attack định nghĩa trong scenario",
)
async def attack_catalog(sandbox_id: uuid.UUID, db: DbSession, user: StaffUser):
    """D5: đọc topo.attacks — chỉ giảng viên/admin thấy catalog (học viên không tự chạy attack)."""
    sandbox = await db.get(Sandbox, sandbox_id)
    if sandbox is None:
        raise HTTPException(404, "Không tìm thấy sandbox")
    scenario = await db.get(Scenario, sandbox.scenario_id)
    topo = parse_topology(scenario.topology_yaml)
    return [
        AttackCatalogItem(
            key=a.key,
            title=a.title,
            source_node=a.source,
            mitre=a.mitre,
            args=dict(a.args),
        )
        for a in topo.attacks
    ]


@router.post(
    "/attacks/{attack_key}/run",
    response_model=AttackRunOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Kích hoạt attack (Red Team)",
)
async def run_attack(
    sandbox_id: uuid.UUID,
    attack_key: str,
    body: AttackRunCreate,
    db: DbSession,
    user: StaffUser,
):
    """D5: tạo AttackRun(QUEUED) -> run_attack.delay(run_id). Chỉ instructor/admin."""
    sandbox = await _load_running_sandbox(db, sandbox_id)
    await db.refresh(sandbox, with_for_update=True)
    if sandbox.status != SandboxStatus.RUNNING:
        raise HTTPException(409, "Sandbox chưa chạy")
    scenario = await db.get(Scenario, sandbox.scenario_id)
    topo = parse_topology(scenario.topology_yaml)
    attack = next((a for a in topo.attacks if a.key == attack_key), None)
    if attack is None:
        raise HTTPException(404, "Không tìm thấy attack")
    try:
        resolve_attack_args(attack.args, body.args_override)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    active = await db.scalar(
        select(AttackRun.id)
        .where(
            AttackRun.sandbox_id == sandbox.id,
            AttackRun.kind == "attack",
            AttackRun.status.in_([JobStatus.QUEUED, JobStatus.RUNNING]),
        )
        .limit(1)
    )
    if active is not None:
        raise HTTPException(409, "Sandbox đang có attack chờ hoặc đang chạy")
    run = AttackRun(
        sandbox_id=sandbox.id,
        attack_key=attack_key,
        kind="attack",
        status=JobStatus.QUEUED,
        params={"args_override": dict(body.args_override)},
        triggered_by=user.id,
        celery_task_id=str(uuid.uuid4()),
    )
    db.add(run)
    audit.record(
        db,
        action="attack.run",
        user_id=user.id,
        target_type="sandbox",
        target_id=str(sandbox.id),
        detail={"attack": attack_key, "args_override": dict(body.args_override)},
    )
    await db.commit()
    try:
        run_attack_task.apply_async(args=[str(run.id)], task_id=run.celery_task_id)
    except OperationalError as exc:
        run.status = JobStatus.FAILED
        run.finished_at = utcnow()
        run.output = "Không gửi được yêu cầu tới worker"
        await db.commit()
        raise HTTPException(503, run.output) from exc
    return run


@router.post(
    "/campaign/run",
    response_model=JobAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Chạy chiến dịch tấn công theo lịch (D15, on-demand)",
)
async def run_campaign_now(sandbox_id: uuid.UUID, db: DbSession, user: StaffUser):
    """D15: enqueue 1 campaign (mọi attack trong topology, theo thứ tự YAML).

    Campaign tự động theo lịch Beat thì do ``CR_CAMPAIGN_ENABLED`` quyết định;
    endpoint này là cách giảng viên kích hoạt thủ công cho 1 sandbox.
    """
    sandbox = await _load_running_sandbox(db, sandbox_id)
    audit.record(
        db,
        action="campaign.run",
        user_id=user.id,
        target_type="sandbox",
        target_id=str(sandbox.id),
    )
    await db.commit()
    try:
        job = await run_in_threadpool(run_campaign.delay, str(sandbox.id))
    except (OperationalError, RedisError, OSError) as exc:
        raise HTTPException(503, "Không gửi được yêu cầu chạy campaign tới worker") from exc
    return JobAccepted(job_id=job.id)


@router.get("/attack-runs", response_model=list[AttackRunOut])
async def list_attack_runs(sandbox_id: uuid.UUID, db: DbSession, user: StaffUser):
    if await db.get(Sandbox, sandbox_id) is None:
        raise HTTPException(404, "Không tìm thấy sandbox")
    return (
        await db.scalars(
            select(AttackRun)
            .where(AttackRun.sandbox_id == sandbox_id)
            .order_by(AttackRun.created_at.desc(), AttackRun.id)
        )
    ).all()


@router.get(
    "/traffic", response_model=list[TrafficProfile], summary="List managed traffic profiles"
)
async def list_traffic_profiles(sandbox_id: uuid.UUID, db: DbSession, _: StaffUser):
    sandbox = await db.get(Sandbox, sandbox_id)
    if sandbox is None:
        raise HTTPException(404, "Không tìm thấy sandbox")
    scenario = await db.get(Scenario, sandbox.scenario_id)
    topo = parse_topology(scenario.topology_yaml)
    return topo.traffic if supports_configured_runtime(topo) else []


@router.post(
    "/traffic/{profile}/{action}",
    response_model=AttackRunOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="start | stop benign traffic",
)
async def traffic_action(
    sandbox_id: uuid.UUID, profile: str, action: str, db: DbSession, user: StaffUser
):
    if action not in {"start", "stop"}:
        raise HTTPException(422, "Thao tác traffic phải là start hoặc stop")
    sandbox = await db.get(Sandbox, sandbox_id, with_for_update=True)
    if sandbox is None:
        raise HTTPException(404, "Không tìm thấy sandbox")
    if sandbox.status != SandboxStatus.RUNNING:
        raise HTTPException(409, "Sandbox chưa chạy")
    scenario = await db.get(Scenario, sandbox.scenario_id)
    topo = parse_topology(scenario.topology_yaml)
    if not any(item.name == profile for item in topo.traffic):
        raise HTTPException(404, "Không tìm thấy profile traffic")
    try:
        traffic_command(topo, profile, action)
    except (KeyError, ValueError) as exc:
        raise HTTPException(422, "Cấu hình profile traffic không hợp lệ") from exc
    pending = await db.scalar(
        select(AttackRun.id)
        .where(
            AttackRun.sandbox_id == sandbox.id,
            AttackRun.kind == "traffic",
            AttackRun.attack_key == profile,
            AttackRun.status == JobStatus.QUEUED,
        )
        .limit(1)
    )
    if pending is not None:
        raise HTTPException(409, "Profile traffic đang có yêu cầu chờ xử lý")
    run = AttackRun(
        sandbox_id=sandbox.id,
        attack_key=profile,
        kind="traffic",
        params={"action": action, "runtime_generation": sandbox.runtime_generation},
        triggered_by=user.id,
        celery_task_id=str(uuid.uuid4()),
    )
    db.add(run)
    await db.commit()
    try:
        await run_in_threadpool(
            apply_traffic_request.apply_async,
            args=[str(run.id)],
            task_id=run.celery_task_id,
            retry=False,
        )
    except OperationalError:
        logger.warning("Broker unavailable for traffic request %s; will redispatch", run.id)
    return run


@router.get("/alerts", response_model=Page[IdsAlertOut], summary="Alert Suricata của sandbox")
async def list_alerts(
    sandbox_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    sandbox = await db.get(Sandbox, sandbox_id)
    if sandbox is None:
        raise HTTPException(404, "Không tìm thấy sandbox")
    if user.role == UserRole.STUDENT and sandbox.owner_id != user.id:
        raise HTTPException(403, "Sandbox thuộc người dùng khác")
    scope = IdsAlert.sandbox_id == sandbox_id
    total = await db.scalar(select(func.count()).select_from(IdsAlert).where(scope))
    items = await db.scalars(
        select(IdsAlert)
        .where(scope)
        .order_by(IdsAlert.ts.desc(), IdsAlert.id)
        .offset(offset)
        .limit(limit)
    )
    return Page[IdsAlertOut](items=items.all(), total=total, limit=limit, offset=offset)
