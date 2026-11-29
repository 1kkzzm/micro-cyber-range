"""D5 (run_attack + API) và D15 (campaign + attack_blocked)."""

from pathlib import Path
from unittest.mock import MagicMock, patch

from sqlalchemy import select

from app.db.session import sync_session
from app.models import AttackRun, JobStatus, Sandbox, SandboxStatus, Scenario, User
from app.services.checks import evaluate, plan_check
from app.workers.tasks.attacks import run_attack, run_campaign
from orchestrator.topology.schema import CheckSpec

SOURCE = Path(__file__).resolve().parents[2] / "topologies/scenario-02-ospf-ids/topology.yaml"


def _setup(sandbox_status=SandboxStatus.RUNNING):
    with sync_session() as db:
        owner = db.scalar(select(User).where(User.username == "student1"))
        scenario = Scenario(slug="attack-engine", title="Attack engine", topology_yaml=SOURCE.read_text())
        db.add(scenario)
        db.flush()
        sandbox = Sandbox(scenario_id=scenario.id, owner_id=owner.id, status=sandbox_status)
        db.add(sandbox)
        db.flush()
        return str(sandbox.id)


def _make_run(sid, key, params=None):
    with sync_session() as db:
        run = AttackRun(
            sandbox_id=sid, attack_key=key, kind="attack",
            status=JobStatus.QUEUED, params=params or {},
        )
        db.add(run)
        db.flush()
        return str(run.id)


def _run_row(run_id):
    with sync_session() as db:
        return db.scalar(select(AttackRun).where(AttackRun.id == run_id))


def test_run_attack_success():
    sid = _setup()
    run_id = _make_run(sid, "ssh-bruteforce")
    with (
        patch("app.workers.tasks.attacks.DockerRuntime") as runtime,
        patch("app.workers.tasks.attacks.event_bus.publish_sync"),
    ):
        runtime.return_value.get_node.return_value = "container-x"
        runtime.return_value.exec.return_value = MagicMock(exit_code=0, output="hydra done\n")
        run_attack(run_id)
        cmd = runtime.return_value.exec.call_args.args[1]
        assert cmd[0] == "/opt/attacks/hydra_ssh.sh"
        assert "--target" in cmd and "10.20.2.10" in cmd
        assert runtime.return_value.exec.call_args.kwargs["timeout"] == 120
    row = _run_row(run_id)
    assert row.status == JobStatus.SUCCEEDED
    assert row.exit_code == 0
    assert "hydra done" in row.output
    assert row.started_at is not None and row.finished_at is not None


def test_run_attack_unknown_key_and_failed_exit():
    sid = _setup()
    run_id = _make_run(sid, "khong-co")
    with patch("app.workers.tasks.attacks.event_bus.publish_sync"):
        run_attack(run_id)
    assert _run_row(run_id).status == JobStatus.FAILED

    run_id = _make_run(sid, "syn-flood")
    with (
        patch("app.workers.tasks.attacks.DockerRuntime") as runtime,
        patch("app.workers.tasks.attacks.event_bus.publish_sync"),
    ):
        runtime.return_value.get_node.return_value = "container-x"
        runtime.return_value.exec.return_value = MagicMock(exit_code=1, output="boom\n")
        run_attack(run_id)
    row = _run_row(run_id)
    assert row.status == JobStatus.FAILED
    assert row.exit_code == 1


def test_run_attack_args_override():
    sid = _setup()
    run_id = _make_run(sid, "ssh-bruteforce", {"args_override": {"user": "root"}})
    with (
        patch("app.workers.tasks.attacks.DockerRuntime") as runtime,
        patch("app.workers.tasks.attacks.event_bus.publish_sync"),
    ):
        runtime.return_value.get_node.return_value = "container-x"
        runtime.return_value.exec.return_value = MagicMock(exit_code=0, output="ok\n")
        run_attack(run_id)
        cmd = runtime.return_value.exec.call_args.args[1]
        assert "root" in cmd and "ops" not in cmd


def test_campaign_creates_runs_and_enqueues():
    sid = _setup()
    with (
        patch("app.workers.tasks.attacks.run_attack") as attack_task,
        patch("app.workers.tasks.attacks.event_bus.publish_sync"),
    ):
        ids = run_campaign(sid)
        assert len(ids) == 2  # ssh-bruteforce + syn-flood trong scenario 2
        assert attack_task.apply_async.call_count == 2
    with sync_session() as db:
        rows = db.scalars(select(AttackRun).where(AttackRun.sandbox_id == sid)).all()
        assert {r.attack_key for r in rows} == {"ssh-bruteforce", "syn-flood"}
        assert all(r.status == JobStatus.QUEUED for r in rows)


def test_attack_blocked_plan_and_evaluate():
    plan = plan_check(
        CheckSpec.model_validate(
            {
                "kind": "attack_blocked",
                "node": "attacker",
                "command": "curl -s -o /dev/null -w '%{http_code}' http://10.10.1.10/products?id=1%27%20UNION%20SELECT%201,2,3--",
                "expect_regex": "^403$",
                "forbidden_regex": "CR\\{",
            }
        )
    )
    assert plan.node == "attacker"
    assert evaluate(plan, 0, "403")
    assert not evaluate(plan, 0, "200")
    assert not evaluate(plan, 0, "403 CR{deadbeef}")
    # forbidden_regex cũng áp dụng cho kind command
    plan2 = plan_check(
        CheckSpec.model_validate(
            {"kind": "command", "node": "pc", "command": "cat /tmp/x", "forbidden_regex": "CR\\{"}
        )
    )
    assert not evaluate(plan2, 0, "CR{deadbeef}")


async def test_api_catalog_run_and_campaign(client, instructor_headers, student_headers):
    sid = _setup()
    base = f"/api/v1/sandboxes/{sid}"
    assert (await client.get(base + "/attacks", headers=student_headers)).status_code == 403
    catalog = await client.get(base + "/attacks", headers=instructor_headers)
    assert catalog.status_code == 200
    assert {item["key"] for item in catalog.json()} == {"ssh-bruteforce", "syn-flood"}
    assert (await client.post(base + "/attacks/khong-co/run", json={}, headers=instructor_headers)).status_code == 404
    with patch("app.api.routes.attacks.run_attack_task") as task:
        res = await client.post(base + "/attacks/ssh-bruteforce/run", json={"args_override": {"user": "root"}}, headers=instructor_headers)
        assert res.status_code == 202
        assert res.json()["kind"] == "attack" and res.json()["status"] == "queued"
        assert task.apply_async.call_args.kwargs["args"] == [res.json()["id"]]
    with patch("app.api.routes.attacks.run_campaign") as campaign:
        campaign.delay.return_value = MagicMock(id="job-1")
        res = await client.post(base + "/campaign/run", headers=instructor_headers)
        assert res.status_code == 202
        assert res.json()["job_id"] == "job-1"
    # Sandbox chưa chạy -> 409
    pending_sid = _setup(SandboxStatus.PENDING)
    assert (
        await client.post(f"/api/v1/sandboxes/{pending_sid}/attacks/ssh-bruteforce/run", json={}, headers=instructor_headers)
    ).status_code == 409
