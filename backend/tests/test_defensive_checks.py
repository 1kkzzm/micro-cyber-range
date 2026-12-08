from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import func, select

from app.core.config import settings
from app.db.session import sync_session
from app.models import (
    Award,
    Challenge,
    ChallengeType,
    CheckResult,
    Sandbox,
    SandboxNode,
    SandboxStatus,
    Scenario,
    User,
)
from app.services.checks import evaluate, plan_check
from app.workers.tasks.scoring import run_checks, run_checks_all
from orchestrator.topology.schema import CheckSpec


@pytest.mark.parametrize(
    ("fields", "good", "bad"),
    [
        ({"kind": "ping", "from": "pc", "target": "192.0.2.1"}, 0, 1),
        ({"kind": "ping_blocked", "from": "pc", "target": "192.0.2.1"}, 1, 2),
        ({"kind": "port_open", "from": "pc", "target": "192.0.2.1", "port": 80}, 0, 1),
        ({"kind": "port_closed", "from": "pc", "target": "192.0.2.1", "port": 80}, 1, 127),
        ({"kind": "command", "node": "pc", "command": "true", "expect_exit_code": 0}, 0, 1),
        (
            {
                "kind": "file_contains",
                "node": "pc",
                "path": "/var/lib/lab/status",
                "expect_regex": "ready",
            },
            0,
            1,
        ),
    ],
)
def test_plan_and_evaluate(fields, good, bad):
    plan = plan_check(CheckSpec.model_validate(fields))
    assert evaluate(plan, good, "ready")
    assert not evaluate(plan, bad, "ready")
    if plan.expect_regex:
        assert not evaluate(plan, good, "missing")


def test_repeated_worker_check():
    with sync_session() as db:
        user = User(username="defender", email="d@example.org", password_hash="unused")
        scenario = Scenario(slug="defender", title="Defensive check", topology_yaml="{}")
        db.add_all([user, scenario])
        db.flush()
        sandbox = Sandbox(scenario_id=scenario.id, owner_id=user.id, status=SandboxStatus.RUNNING)
        db.add(sandbox)
        db.flush()
        sid = sandbox.id
        db.add_all(
            [
                SandboxNode(sandbox_id=sid, name="pc", kind="host", container_name="fixture-pc"),
                Challenge(
                    scenario_id=scenario.id,
                    key="healthy",
                    title="Service up",
                    points=20,
                    type=ChallengeType.CHECK,
                    spec={"check": {"kind": "command", "node": "pc", "command": "true"}},
                ),
            ]
        )
    with (
        patch("app.workers.tasks.scoring.DockerRuntime") as runtime,
        patch("app.workers.tasks.scoring.event_bus.publish_sync") as publish,
    ):
        runtime.return_value.exec.return_value = MagicMock(exit_code=0, output="")
        assert run_checks(str(sid))[0]["passed"]
        assert run_checks(str(sid)) == []
        runtime.return_value.exec.assert_called_once()
        assert publish.call_count == 2
    with sync_session() as db:
        assert db.scalar(select(func.sum(Award.points)).where(Award.sandbox_id == sid)) == 20
        assert db.scalar(select(CheckResult.passed).where(CheckResult.sandbox_id == sid))


def test_periodic_check_job_expires_with_its_polling_interval():
    with sync_session() as db:
        user = User(username="operator", email="operator@example.org", password_hash="unused")
        scenario = Scenario(slug="check-schedule", title="Check schedule", topology_yaml="{}")
        db.add_all([user, scenario])
        db.flush()
        running = Sandbox(scenario_id=scenario.id, owner_id=user.id, status=SandboxStatus.RUNNING)
        stopped = Sandbox(scenario_id=scenario.id, owner_id=user.id, status=SandboxStatus.STOPPED)
        db.add_all([running, stopped])
        db.flush()
        sid = str(running.id)

    with patch.object(run_checks, "apply_async") as enqueue:
        assert run_checks_all() == 1
        enqueue.assert_called_once_with(args=[sid], expires=settings.check_interval_seconds)


async def test_manual_grade(client, instructor_headers, student_headers):
    from app.models import AuditLog, AwardSource

    with sync_session() as db:
        owner = db.scalar(select(User).where(User.username == "student1"))
        scenario = Scenario(slug="manual", title="Manual", topology_yaml="{}")
        db.add(scenario)
        db.flush()
        sandbox = Sandbox(scenario_id=scenario.id, owner_id=owner.id)
        next_attempt = Sandbox(scenario_id=scenario.id, owner_id=owner.id)
        db.add_all(
            [
                sandbox,
                next_attempt,
                Challenge(
                    scenario_id=scenario.id,
                    key="review",
                    title="Review",
                    points=30,
                    type=ChallengeType.CHECK,
                ),
            ]
        )
        db.flush()
        sandbox_id = str(sandbox.id)
        route = f"/api/v1/sandboxes/{sandbox_id}/grade"
        next_route = f"/api/v1/sandboxes/{next_attempt.id}/grade"
    body = {"challenge_key": "review"}
    assert (await client.post(route, json=body, headers=student_headers)).status_code == 403
    assert (
        await client.post(route, json={"challenge_key": "missing"}, headers=instructor_headers)
    ).status_code == 404
    with patch("app.services.scoring_service.event_bus.publish") as publish:
        first = await client.post(route, json=body, headers=instructor_headers)
        retry = await client.post(route, json=body, headers=instructor_headers)
        assert first.json()["points_awarded"] == 30
        assert retry.json() == {
            "correct": True,
            "already_solved": True,
            "points_awarded": 0,
            "total_score": 30,
        }
        assert publish.await_count == 2
        channel, event = publish.await_args_list[0].args
        assert channel == "scoreboard" and event["type"] == "score.updated" and event["score"] == 30
        channel, event = publish.await_args_list[1].args
        assert channel == f"sandbox:{sandbox_id}"
        assert event == {"type": "challenge.solved", "challenge": "review"}
        next_score = await client.post(next_route, json=body, headers=instructor_headers)
        assert next_score.json() == {
            "correct": True,
            # The learner was already credited in another attempt, so the UI must
            # say so instead of reporting a fresh award worth zero points.
            "already_solved": True,
            "points_awarded": 0,
            "total_score": 30,
        }
    leaderboard = await client.get("/api/v1/scoreboard", headers=student_headers)
    entry = leaderboard.json()["entries"][0]
    assert (entry["score"], entry["solved"]) == (30, 1)
    with sync_session() as db:
        awards = db.scalars(select(Award)).all()
        assert len(awards) == 2
        assert all(
            award.user_id == owner.id and award.source == AwardSource.MANUAL for award in awards
        )
        grader = db.scalar(select(User).where(User.username == "teacher"))
        audit = db.scalars(select(AuditLog).where(AuditLog.action == "score.manual_grade")).all()
        assert len(audit) == 2 and all(row.user_id == grader.id for row in audit)


@pytest.mark.parametrize(("allowed_exit", "awarded"), [(0, 200), (1, 0)])
def test_selective_firewall_requires_healthy_client(allowed_exit, awarded):
    from pathlib import Path

    from app.services.scenario_service import challenges_from_topology
    from orchestrator.topology import load_topology

    path = Path(__file__).resolve().parents[2] / "topologies/scenario-02-ospf-ids/topology.yaml"
    challenge = next(
        c for c in challenges_from_topology(load_topology(path)) if c.key == "block-attacker-ssh"
    )
    with sync_session() as db:
        owner = User(username="owner", email="owner@example.org", password_hash="unused")
        scenario = Scenario(slug="ospf", title="OSPF", topology_yaml=path.read_text())
        db.add_all([owner, scenario])
        db.flush()
        challenge.scenario_id = scenario.id
        sandbox = Sandbox(scenario_id=scenario.id, owner_id=owner.id, status=SandboxStatus.RUNNING)
        db.add_all([challenge, sandbox])
        db.flush()
        sid = sandbox.id
        for name in ("attacker", "h1"):
            db.add(SandboxNode(sandbox_id=sid, name=name, kind="host", container_name=name))
    with (
        patch("app.workers.tasks.scoring.DockerRuntime") as runtime,
        patch("app.workers.tasks.scoring.event_bus.publish_sync"),
    ):
        rt = runtime.return_value
        rt.get.side_effect = lambda name: name
        rt.exec.side_effect = [MagicMock(exit_code=n, output="") for n in (1, allowed_exit)]
        assert run_checks(str(sid))[0]["passed"] == bool(awarded)
        assert [call.args[0] for call in rt.exec.call_args_list] == ["attacker", "h1"]
    with sync_session() as db:
        assert (
            db.scalar(select(func.sum(Award.points)).where(Award.sandbox_id == sid)) or 0
        ) == awarded


async def test_challenges_show_latest_result_from_requested_sandbox(client, student_headers):
    from datetime import UTC, datetime, timedelta

    with sync_session() as db:
        owner = db.scalar(select(User).where(User.username == "student1"))
        scenario = Scenario(slug="history", title="History", topology_yaml="{}")
        db.add(scenario)
        db.flush()
        labs = [Sandbox(scenario_id=scenario.id, owner_id=owner.id) for _ in range(2)]
        challenge = Challenge(
            scenario_id=scenario.id,
            key="health",
            title="Health",
            points=10,
            type=ChallengeType.CHECK,
        )
        db.add_all([challenge, *labs])
        db.flush()
        start = datetime.now(UTC)
        for i, (lab, detail) in enumerate(
            [(labs[0], "first"), (labs[0], "latest"), (labs[1], "other")]
        ):
            db.add(
                CheckResult(
                    sandbox_id=lab.id,
                    challenge_id=challenge.id,
                    detail=detail,
                    passed=False,
                    checked_at=start + timedelta(seconds=i),
                )
            )
        sid = labs[0].id
    response = await client.get(f"/api/v1/sandboxes/{sid}/challenges", headers=student_headers)
    assert response.status_code == 200
    (row,) = response.json()
    assert row["last_detail"] == "latest"


@pytest.mark.parametrize("code", [-15, -9, -1, 124, 125, 126, 127, 129, 130, 134, 137, 139, 143])
def test_failed_probe_cannot_award_defensive_points(code):
    plan = plan_check(
        CheckSpec.model_validate(
            {
                "kind": "attack_blocked",
                "node": "pc",
                "command": "fixture",
                "expect_exit_code": None,
                "expect_regex": "blocked",
            }
        )
    )
    assert not evaluate(plan, code, "blocked")


def test_invalid_stored_check_does_not_interrupt_other_grading():
    with sync_session() as db:
        user = User(username="config-test", email="config@example.org", password_hash="unused")
        scenario = Scenario(slug="config-test", title="Config test", topology_yaml="{}")
        db.add_all([user, scenario])
        db.flush()
        sandbox = Sandbox(scenario_id=scenario.id, owner_id=user.id, status=SandboxStatus.RUNNING)
        db.add(sandbox)
        db.flush()
        sid = sandbox.id
        db.add(SandboxNode(sandbox_id=sid, name="pc", kind="host", container_name="fixture"))
        db.add_all(
            [
                Challenge(
                    scenario_id=scenario.id,
                    key=key,
                    title=key,
                    points=10,
                    type=ChallengeType.CHECK,
                    spec=spec,
                )
                for key, spec in (
                    ("invalid", {"hidden_checks": None}),
                    ("valid", {"check": {"kind": "command", "node": "pc", "command": "true"}}),
                )
            ]
        )
    with (
        patch("app.workers.tasks.scoring.DockerRuntime") as runtime,
        patch("app.workers.tasks.scoring.event_bus.publish_sync"),
    ):
        runtime.return_value.exec.return_value = MagicMock(exit_code=0, output="")
        assert {event["challenge"]: event["passed"] for event in run_checks(str(sid))} == {
            "invalid": False,
            "valid": True,
        }
        runtime.return_value.exec.assert_called_once()
    with sync_session() as db:
        assert db.scalar(select(func.sum(Award.points)).where(Award.sandbox_id == sid)) == 10
