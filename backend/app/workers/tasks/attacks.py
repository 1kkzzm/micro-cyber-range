"""Adversary & traffic simulator (Step 7) — D5 + D15.

Attack chạy BÊN TRONG node attacker của sandbox (docker exec script đã có sẵn trong
image cyberrange/attacker tại /opt/attacks/<script>). Nhờ vậy:
  - traffic đi qua mạng ảo thật -> Suricata thấy và sinh alert,
  - không có traffic tấn công nào ra khỏi sandbox (attacker không có route ra ngoài).

D5: ``run_attack`` thực thi 1 attack đã khai báo trong topology, lưu exit code /
output (cắt 64KB), trạng thái và publish từng dòng output qua Redis
(``attack.started`` / ``attack.output`` / ``attack.finished``) để UI Red Team
hiển thị realtime.

D15: ``run_campaign`` chạy tuần tự mọi attack trong topology của 1 sandbox
(theo thứ tự khai báo trong YAML), ``run_campaign_all`` là task Beat quét các
sandbox RUNNING. Campaign mặc định TẮT (``CR_CAMPAIGN_ENABLED=0``) để không tự
tấn công sandbox của sinh viên đang làm lab; bật lên khi giảng viên muốn kiểm
tra phòng thủ theo lịch (xem ``campaign_interval_seconds``).
"""

from __future__ import annotations

import logging
import uuid
from contextlib import suppress
from datetime import timedelta

from celery import chain
from kombu.exceptions import OperationalError
from sqlalchemy import select

from app.core.config import settings
from app.db.base import utcnow
from app.db.session import sync_session
from app.models import AttackRun, JobStatus, Sandbox, SandboxStatus, Scenario
from app.services import event_bus
from app.services.routing_policy import ATTACK_ARG_VALUE_RE, ATTACK_DESTINATION_KEYS
from app.services.traffic_service import control_traffic
from app.workers.celery_app import celery_app
from orchestrator.naming import LABEL_MANAGED, LABEL_SANDBOX
from orchestrator.runtime import DockerRuntime
from orchestrator.topology import parse_topology

logger = logging.getLogger(__name__)

ATTACK_DIR = "/opt/attacks"
MAX_OUTPUT_CHARS = 64 * 1024
MAX_OUTPUT_LINES = 200


def build_attack_command(script: str, args: dict[str, str | int]) -> list[str]:
    """`script --key value ...` — args đã được validate từ YAML; script không chứa '/'."""
    if "/" in script or script.startswith("."):
        raise ValueError("Tên script không hợp lệ")
    cmd = [f"{ATTACK_DIR}/{script}"]
    for k, v in args.items():
        cmd += [f"--{k}", str(v)]
    return cmd


def resolve_attack_args(defaults: dict, overrides: dict) -> dict:
    """Keep network destination and command shape tied to the imported scenario."""
    if set(overrides) - set(defaults):
        raise ValueError("Tham số không thuộc attack đã khai báo")
    for key in ATTACK_DESTINATION_KEYS:
        if key in overrides and overrides[key] != defaults.get(key):
            raise ValueError("Không được thay đổi đích của attack")
    for key, value in overrides.items():
        if isinstance(value, bool) or not isinstance(value, str | int):
            raise ValueError(f"Giá trị tham số '{key}' không hợp lệ")
        default_val = defaults.get(key)
        if (
            isinstance(default_val, int)
            and not isinstance(default_val, bool)
            and not isinstance(value, int)
        ):
            raise ValueError(f"Tham số '{key}' phải là số nguyên")
        if isinstance(value, int) and not 0 <= value <= 86_400:
            raise ValueError(f"Giá trị tham số '{key}' vượt giới hạn cho phép")
        if ATTACK_ARG_VALUE_RE.fullmatch(str(value)) is None:
            raise ValueError(f"Giá trị tham số '{key}' chứa ký tự không hợp lệ")
    return {**defaults, **overrides}


def _publish(sandbox_id: str, event: dict) -> None:
    """Publish event realtime; lỗi Redis không được làm hỏng lần chạy attack."""
    try:
        event_bus.publish_sync(event_bus.sandbox_channel(sandbox_id), event)
    except Exception:  # noqa: BLE001 - event chỉ để hiển thị
        logger.exception("Không publish được event attack cho sandbox %s", sandbox_id)


def _finish(run: AttackRun, status: JobStatus, exit_code: int | None, output: str) -> None:
    run.status = status
    run.exit_code = exit_code
    run.output = output[:MAX_OUTPUT_CHARS]
    run.finished_at = utcnow()


@celery_app.task(bind=True, soft_time_limit=1800)
def run_attack(self, attack_run_id: str) -> None:
    """D5: thực thi 1 AttackRun đã tạo sẵn (QUEUED) trên node attacker của sandbox."""
    with sync_session() as db:
        run = db.scalar(
            select(AttackRun).where(AttackRun.id == uuid.UUID(attack_run_id)).with_for_update()
        )
        if run is None or run.kind != "attack" or run.status != JobStatus.QUEUED:
            return
        sandbox = db.get(Sandbox, run.sandbox_id)
        if sandbox is None:
            _finish(run, JobStatus.FAILED, 1, "Không tìm thấy sandbox")
            return
        if sandbox.status != SandboxStatus.RUNNING:
            _finish(run, JobStatus.FAILED, 1, "Sandbox chưa chạy")
            return
        scenario = db.get(Scenario, sandbox.scenario_id)
        try:
            topo = parse_topology(scenario.topology_yaml)
            atk = next((a for a in topo.attacks if a.key == run.attack_key), None)
        except Exception as exc:  # noqa: BLE001 - YAML lỗi thì ghi FAILED, không retry vô hạn
            _finish(run, JobStatus.FAILED, 1, f"Topology không hợp lệ: {exc}")
            return
        if atk is None:
            _finish(run, JobStatus.FAILED, 1, f"Không tìm thấy attack '{run.attack_key}'")
            return
        # args: YAML trước, args_override của giảng viên (nếu có) ghi đè sau.
        args: dict[str, str | int] = dict(atk.args)
        override = run.params.get("args_override") if isinstance(run.params, dict) else None
        try:
            if isinstance(override, dict):
                args = resolve_attack_args(args, override)
            cmd = build_attack_command(atk.script, args)
        except ValueError as exc:
            _finish(run, JobStatus.FAILED, 1, str(exc))
            return

        run.status = JobStatus.RUNNING
        run.started_at = utcnow()
        db.commit()
        sid = str(sandbox.id)
        _publish(sid, {"type": "attack.started", "attack": run.attack_key, "run_id": str(run.id)})
        runtime = None
        buffered = ""
        lines_sent = 0

        def send_line(line: str) -> None:
            nonlocal lines_sent
            if lines_sent < MAX_OUTPUT_LINES:
                _publish(
                    sid,
                    {
                        "type": "attack.output",
                        "attack": run.attack_key,
                        "run_id": str(run.id),
                        "line": line,
                    },
                )
            elif lines_sent == MAX_OUTPUT_LINES:
                _publish(
                    sid,
                    {
                        "type": "attack.output",
                        "attack": run.attack_key,
                        "run_id": str(run.id),
                        "line": "... (output đã cắt)",
                    },
                )
            lines_sent += 1

        def on_output(chunk: str) -> None:
            nonlocal buffered
            buffered += chunk
            while "\n" in buffered:
                line, buffered = buffered.split("\n", 1)
                send_line(line.rstrip("\r"))

        try:
            runtime = DockerRuntime()
            container = runtime.get_node(sid, atk.source)
            # Verify the runtime object belongs to this sandbox, not merely its
            # shortened container name.
            if (
                container.labels.get(LABEL_SANDBOX) != sid
                or container.labels.get(LABEL_MANAGED) != "true"
            ):
                raise ValueError("Node không thuộc sandbox")
            result = runtime.exec_stream(
                container,
                cmd,
                timeout=atk.timeout_seconds,
                on_output=on_output,
                max_output_chars=MAX_OUTPUT_CHARS,
            )
            if buffered:
                send_line(buffered)
            _finish(
                run,
                JobStatus.SUCCEEDED if result.exit_code == 0 else JobStatus.FAILED,
                result.exit_code,
                result.output,
            )
        except Exception as exc:  # noqa: BLE001 - persist all execution failures
            logger.exception("Attack run %s failed", run.id)
            _finish(run, JobStatus.FAILED, 1, str(exc)[:1000])
        finally:
            if runtime is not None:
                with suppress(Exception):
                    runtime.client.close()
        db.commit()
        _publish(
            sid,
            {
                "type": "attack.finished",
                "attack": run.attack_key,
                "run_id": str(run.id),
                "status": run.status.value,
                "exit_code": run.exit_code,
            },
        )


@celery_app.task
def run_campaign(sandbox_id: str, attack_keys: list[str] | None = None) -> list[str]:
    """D15: tạo 1 AttackRun cho mỗi attack trong topology rồi enqueue lần lượt.

    Trả về danh sách run_id đã tạo. Chạy attack thật qua ``run_attack`` nên
    Suricata vẫn bắt được alert và ``run_checks`` (15s) vẫn chấm phòng thủ
    ngay sau đó — campaign không tự cộng/trừ điểm.
    """
    queued: list[tuple[str, str]] = []
    with sync_session() as db:
        sandbox = db.scalar(
            select(Sandbox).where(Sandbox.id == uuid.UUID(sandbox_id)).with_for_update()
        )
        if sandbox is None or sandbox.status != SandboxStatus.RUNNING:
            return []
        active = db.scalar(
            select(AttackRun.id)
            .where(
                AttackRun.sandbox_id == sandbox.id,
                AttackRun.kind == "attack",
                AttackRun.status.in_([JobStatus.QUEUED, JobStatus.RUNNING]),
            )
            .limit(1)
        )
        if active is not None:
            return []
        scenario = db.get(Scenario, sandbox.scenario_id)
        try:
            topo = parse_topology(scenario.topology_yaml)
        except Exception:  # noqa: BLE001 - YAML lỗi thì campaign rỗng, không crash Beat
            logger.exception("Campaign: topology sandbox %s không hợp lệ", sandbox_id)
            return []
        attacks = [a for a in topo.attacks if attack_keys is None or a.key in attack_keys]
        for atk in attacks:
            run = AttackRun(
                sandbox_id=sandbox.id,
                attack_key=atk.key,
                kind="attack",
                status=JobStatus.QUEUED,
                params={},
                triggered_by=sandbox.owner_id,
                celery_task_id=str(uuid.uuid4()),
            )
            db.add(run)
            db.flush()
            queued.append((str(run.id), run.celery_task_id))
    if not queued:
        return []
    try:
        # Immutable signatures prevent previous task results becoming arguments.
        chain(
            *(run_attack.si(run_id).set(task_id=task_id) for run_id, task_id in queued)
        ).apply_async()
    except OperationalError:
        logger.exception("Campaign: không enqueue được sandbox %s", sandbox_id)
        with sync_session() as db:
            for run_id, _ in queued:
                run = db.get(AttackRun, uuid.UUID(run_id))
                if run is not None and run.status == JobStatus.QUEUED:
                    _finish(run, JobStatus.FAILED, 1, "Không gửi được yêu cầu tới worker")
    else:
        _publish(sandbox_id, {"type": "campaign.started", "attacks": [a.key for a in attacks]})
    return [run_id for run_id, _ in queued]


@celery_app.task
def run_campaign_all() -> int:
    """D15 (Beat): quét sandbox RUNNING và enqueue 1 campaign cho mỗi sandbox.

    Mặc định tắt (``CR_CAMPAIGN_ENABLED=0``). Bật khi giảng viên muốn chiến dịch
    tự động theo lịch; tần suất do ``CR_CAMPAIGN_INTERVAL_SECONDS`` quyết định.
    """
    if not settings.campaign_enabled:
        return 0
    with sync_session() as db:
        ids = db.scalars(select(Sandbox.id).where(Sandbox.status == SandboxStatus.RUNNING)).all()
    for sid in ids:
        run_campaign.delay(str(sid))
    return len(ids)


@celery_app.task
def start_traffic(sandbox_id: str, profile_name: str) -> None:
    control_traffic(sandbox_id, profile_name, "start")


@celery_app.task
def stop_traffic(sandbox_id: str, profile_name: str) -> None:
    control_traffic(sandbox_id, profile_name, "stop")


@celery_app.task(ignore_result=True, soft_time_limit=25, time_limit=30)
def apply_traffic_request(run_id: str) -> None:
    with sync_session() as db:
        row = db.execute(
            select(AttackRun, Sandbox)
            .select_from(Sandbox)
            .join(AttackRun)
            .where(
                AttackRun.id == uuid.UUID(run_id),
                AttackRun.kind == "traffic",
                AttackRun.status == JobStatus.QUEUED,
            )
            .with_for_update()
        ).one_or_none()
        if row is None:
            return
        run, sandbox = row
        if (
            sandbox.status != SandboxStatus.RUNNING
            or run.params.get("runtime_generation") != sandbox.runtime_generation
        ):
            _finish(run, JobStatus.CANCELLED, None, "Sandbox đã đổi trạng thái hoặc phiên chạy")
            return
        run.started_at = utcnow()
        try:
            control_traffic(str(run.sandbox_id), run.attack_key, run.params["action"])
        except Exception as exc:
            _finish(run, JobStatus.FAILED, 1, str(exc)[:1000])
        else:
            _finish(run, JobStatus.SUCCEEDED, 0, f"{run.params['action']} {run.attack_key}")


@celery_app.task(ignore_result=True)
def recover_traffic_requests() -> int:
    with sync_session() as db:
        queued = db.execute(
            select(AttackRun.id, AttackRun.celery_task_id)
            .where(
                AttackRun.kind == "traffic",
                AttackRun.status == JobStatus.QUEUED,
                AttackRun.created_at <= utcnow() - timedelta(seconds=10),
            )
            .order_by(AttackRun.created_at, AttackRun.id)
            .limit(32)
            .with_for_update(skip_locked=True)
        ).all()
    sent = 0
    for run_id, task_id in queued:
        try:
            apply_traffic_request.apply_async(args=[str(run_id)], task_id=task_id, retry=False)
        except OperationalError:
            logger.warning("Cannot redispatch traffic requests: broker unavailable")
            break
        sent += 1
    return sent
