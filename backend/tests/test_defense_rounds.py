"""Round-based blue-team engine: scheduling, scoring and API state."""

import uuid
from pathlib import Path
from unittest.mock import patch

from app.core.config import settings
from app.db.session import sync_session
from app.models import DefenseRound, Sandbox, SandboxStatus, Scenario, User
from app.services import routing_policy
from app.workers.tasks import defense
from orchestrator.topology import load_topology, parse_topology

ROOT = Path(__file__).resolve().parents[2]
DEFENSE_LAB = ROOT / "topologies/scenario-10-adversary-campaign/topology.yaml"
DEFENSE_YAML = DEFENSE_LAB.read_text(encoding="utf-8")
API = "/api/v1"


def _fixture():
    with sync_session() as db:
        owner = User(username="blue", email="blue@test.local", password_hash="unused")
        scenario = Scenario(
            slug=f"defense-{uuid.uuid4().hex[:8]}", title="Defense", topology_yaml=DEFENSE_YAML
        )
        db.add_all([owner, scenario])
        db.flush()
        sandbox = Sandbox(scenario_id=scenario.id, owner_id=owner.id, status=SandboxStatus.RUNNING)
        db.add(sandbox)
        db.flush()
        return str(sandbox.id), str(scenario.id)


def test_defense_topology_is_valid_and_managed():
    topology = load_topology(DEFENSE_LAB)
    assert topology.defense is not None
    assert topology.defense.rounds == 3
    assert routing_policy.supports_runtime(topology, network_driver="linux-bridge")


def test_unknown_attack_key_is_rejected():
    broken = DEFENSE_YAML.replace(
        "attack_keys: [recon-nmap, ssh-bruteforce, syn-flood]",
        "attack_keys: [recon-nmap, missing]",
    )
    try:
        parse_topology(broken)
    except Exception as exc:  # TopologyValidationError
        assert "missing" in str(exc)
    else:
        raise AssertionError("defense with an unknown attack key must not validate")


def test_student_accessible_probe_is_rejected_by_managed_policy():
    broken = DEFENSE_YAML.replace(
        "sla: { kind: port_open, from: canary,", "sla: { kind: port_open, from: target,"
    )
    topology = parse_topology(broken)
    assert not routing_policy.supports_runtime(topology, network_driver="linux-bridge")


def test_start_round_launches_attacks_and_schedules_evaluation():
    sandbox_id, _ = _fixture()
    with (
        patch.object(defense, "run_campaign") as campaign,
        patch.object(defense.evaluate_defense_round, "apply_async") as evaluate,
        patch.object(defense.event_bus, "publish_sync"),
    ):
        round_id = defense.start_defense_round(sandbox_id)
    assert round_id
    with sync_session() as db:
        round_row = db.get(DefenseRound, uuid.UUID(round_id))
        assert round_row.round_no == 1 and round_row.status == "running"
        assert round_row.attack_keys == ["recon-nmap", "ssh-bruteforce", "syn-flood"]
    campaign.run.assert_called_once()
    assert campaign.run.call_args.args[1] == ["recon-nmap", "ssh-bruteforce", "syn-flood"]
    evaluate.assert_called_once()
    assert evaluate.call_args.kwargs["countdown"] == 90


def test_evaluate_round_scores_sla_and_defense_independently():
    sandbox_id, _ = _fixture()
    with (
        patch.object(defense, "run_campaign"),
        patch.object(defense.evaluate_defense_round, "apply_async"),
        patch.object(defense.event_bus, "publish_sync"),
    ):
        round_id = defense.start_defense_round(sandbox_id)
    with (
        patch.object(defense, "DockerRuntime"),
        patch.object(defense, "_run_check", side_effect=[True, False]),
        patch.object(defense.event_bus, "publish_sync") as publish,
    ):
        defense.evaluate_defense_round(sandbox_id, round_id)
    with sync_session() as db:
        round_row = db.get(DefenseRound, uuid.UUID(round_id))
        assert round_row.status == "finished"
        assert round_row.sla_passed is True and round_row.defense_passed is False
        assert round_row.points == 10
    assert publish.call_args.args[1]["type"] == "defense.round_finished"


def test_scheduler_starts_the_next_round_after_a_finished_one():
    sandbox_id, scenario_id = _fixture()
    with sync_session() as db:
        db.add(
            DefenseRound(
                sandbox_id=uuid.UUID(sandbox_id),
                round_no=1,
                status="finished",
                attack_keys=["recon-nmap"],
                points=20,
                detail="SLA PASS",
            )
        )
    with patch.object(defense.start_defense_round, "delay") as delay:
        assert defense.schedule_defense_rounds.run() == 1
    delay.assert_called_once_with(sandbox_id)


async def test_defense_api_returns_round_history(
    client, instructor_headers, student_headers, monkeypatch
):
    monkeypatch.setattr(settings, "network_driver", "linux-bridge")
    monkeypatch.setattr("app.services.sandbox_service.dispatch", lambda job_id: None)
    created = await client.post(
        f"{API}/scenarios",
        headers=instructor_headers,
        json={"topology_yaml": DEFENSE_YAML, "is_published": True},
    )
    assert created.status_code == 201, created.text
    scenario_id = created.json()["id"]
    learner = (await client.get(f"{API}/auth/me", headers=student_headers)).json()["id"]
    assigned = await client.post(
        f"{API}/assignments",
        headers=instructor_headers,
        json={"scenario_id": scenario_id, "student_ids": [learner]},
    )
    assert assigned.status_code == 201
    lab = await client.post(
        f"{API}/sandboxes", headers=student_headers, json={"scenario_id": scenario_id}
    )
    assert lab.status_code == 202, lab.text
    sandbox_id = uuid.UUID(lab.json()["id"])
    with sync_session() as db:
        db.add(
            DefenseRound(
                sandbox_id=sandbox_id,
                round_no=1,
                status="finished",
                sla_passed=True,
                defense_passed=True,
                points=20,
                attack_keys=["ssh-bruteforce"],
                detail="SLA PASS · Defense PASS",
            )
        )
    response = await client.get(f"{API}/sandboxes/{sandbox_id}/defense", headers=student_headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["enabled"] is True
    assert (body["rounds"], body["points_sla"], body["points_defense"]) == (3, 10, 10)
    assert body["total_points"] == 20
    assert body["history"][0]["round_no"] == 1 and body["history"][0]["defense_passed"] is True
    assert (
        await client.get(f"{API}/sandboxes/{sandbox_id}/defense", headers=instructor_headers)
    ).status_code == 200
