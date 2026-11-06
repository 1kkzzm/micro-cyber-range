"""Adversary & traffic simulator (Step 7).

Attack chạy BÊN TRONG node attacker của sandbox (docker exec script đã có sẵn trong
image cyberrange/attacker tại /opt/attacks/<script>). Nhờ vậy:
  - traffic đi qua mạng ảo thật -> Suricata thấy và sinh alert,
  - không có traffic tấn công nào ra khỏi sandbox (attacker không có route ra ngoài).
"""

from __future__ import annotations

from app.workers.celery_app import celery_app

ATTACK_DIR = "/opt/attacks"


def build_attack_command(script: str, args: dict[str, str | int]) -> list[str]:
    """`script --key value ...` — args đã được validate từ YAML; script không chứa '/'."""
    if "/" in script or script.startswith("."):
        raise ValueError("Tên script không hợp lệ")
    cmd = [f"{ATTACK_DIR}/{script}"]
    for k, v in args.items():
        cmd += [f"--{k}", str(v)]
    return cmd


@celery_app.task(bind=True, soft_time_limit=1800)
def run_attack(self, attack_run_id: str) -> None:
    # TODO(SEC) [Step 7]:
    #   1. Load AttackRun + Sandbox + topo.attacks[key]; status=RUNNING, started_at=now
    #   2. cmd = build_attack_command(atk.script, {**atk.args, **run.params})
    #   3. Bọc timeout: ["timeout", str(atk.timeout_seconds)] + cmd
    #   4. DockerRuntime().exec(container cr-<sid>-<atk.source>, cmd) — stream output:
    #      dùng exec_start(stream=True) và publish từng dòng {"type":"attack.output",...}
    #   5. Lưu exit_code, output (cắt 64KB), status SUCCEEDED/FAILED, finished_at
    raise NotImplementedError


@celery_app.task
def start_traffic(sandbox_id: str, profile_name: str) -> None:
    # TODO(SEC): exec detached trong node traffic: `/opt/traffic/traffic_gen.py --profile http
    #   --target ... --rate 2/s` (detach=True), lưu PID vào AttackRun(kind="traffic").
    raise NotImplementedError


@celery_app.task
def stop_traffic(sandbox_id: str, profile_name: str) -> None:
    # TODO(SEC): `pkill -f "traffic_gen.py --profile <p>"` trong node nguồn
    raise NotImplementedError
