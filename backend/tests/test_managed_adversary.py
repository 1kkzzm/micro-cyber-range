"""Managed adversary path: attacker nodes, declared attacks and the Metasploit gate."""

import uuid
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.db.session import sync_session
from app.models import AttackRun, AuditLog, JobStatus, Sandbox, SandboxStatus, Scenario, User
from app.services import routing_policy
from app.workers.tasks.attacks import run_attack, run_campaign
from orchestrator.naming import LABEL_MANAGED, LABEL_SANDBOX
from orchestrator.topology import load_topology, parse_topology

ROOT = Path(__file__).resolve().parents[2]
CAMPAIGN = ROOT / "topologies/scenario-10-adversary-campaign/topology.yaml"
MSF = ROOT / "topologies/scenario-11-msf-payload/topology.yaml"

CAMPAIGN_TEXT = CAMPAIGN.read_text(encoding="utf-8")
MSF_TEXT = MSF.read_text(encoding="utf-8")


def _managed(topo, **kwargs) -> bool:
    return routing_policy.supports_runtime(topo, network_driver="linux-bridge", **kwargs)


def _running_sandbox(topology_yaml: str) -> str:
    with sync_session() as db:
        owner = User(username="adversary", email="adversary@test.local", password_hash="unused")
        scenario = Scenario(
            slug=f"adversary-{uuid.uuid4().hex[:12]}",
            title="Adversary",
            topology_yaml=topology_yaml,
        )
        db.add_all([owner, scenario])
        db.flush()
        sandbox = Sandbox(scenario_id=scenario.id, owner_id=owner.id, status=SandboxStatus.RUNNING)
        db.add(sandbox)
        db.flush()
        return str(sandbox.id)


def _queued_run(sid: str, key: str) -> str:
    with sync_session() as db:
        run = AttackRun(
            sandbox_id=uuid.UUID(sid),
            attack_key=key,
            kind="attack",
            status=JobStatus.QUEUED,
            params={},
        )
        db.add(run)
        db.flush()
        return str(run.id)


def test_campaign_lab_is_supported_on_the_managed_bridge():
    topo = load_topology(CAMPAIGN)
    assert {attack.key for attack in topo.attacks} == {"recon-nmap", "ssh-bruteforce", "syn-flood"}
    assert _managed(topo)
    # The lab depends on the IDS mirror, which only exists on linux-bridge.
    assert not routing_policy.supports_runtime(topo, network_driver="docker")


def test_attack_support_does_not_admit_the_waf_and_flag_scenario():
    """Scenario 02 declares attacks but still needs flag/command support that managed lacks."""
    topo = load_topology(ROOT / "topologies/scenario-02-ospf-ids/topology.yaml")
    assert topo.attacks
    assert not _managed(topo)


def test_existing_managed_lab_keeps_its_policy():
    topo = load_topology(ROOT / "topologies/scenario-02-routing-monitor/topology.yaml")
    assert _managed(topo)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        # The attacker node must stay operator-only.
        (
            "console: { type: none }\n    student_access: false",
            "console: { type: none }\n    student_access: true",
        ),
        # Only scripts shipped in the selected image may be declared.
        ("script: hydra_ssh.sh", "script: _lib.sh"),
        ("script: hydra_ssh.sh", "script: msf_ssh_login.sh"),
        # Attack destinations must stay inside a sandbox segment.
        ("target: 10.250.30.10, user: ops", "target: 8.8.8.8, user: ops"),
        ("target: 10.250.30.0/24, mode: syn", "target: 203.0.113.0/24, mode: syn"),
        # Values become one argv element; shell/msfconsole metacharacters are rejected.
        ("user: ops, tasks: 2", "user: ops;exit, tasks: 2"),
        # MITRE ids are display-only metadata and must be well formed.
        ("mitre: T1498", "mitre: T1498.999.1"),
    ],
)
def test_managed_attack_contract_rejects_unsafe_declarations(old, new):
    topo = parse_topology(CAMPAIGN_TEXT.replace(old, new, 1))
    assert not _managed(topo)


MANY_ARGS = ", ".join([f"p{index}: {index}" for index in range(1, 17)])


@pytest.mark.parametrize(
    ("old", "new"),
    [
        # Numeric args stay inside a sane range and keys follow the argv grammar.
        (
            "args: { target: 10.250.30.10, user: ops, tasks: 2 }",
            "args: { target: 10.250.30.10, user: ops, tasks: 2, port: 90000 }",
        ),
        (
            "args: { target: 10.250.30.10, user: ops, tasks: 2 }",
            "args: { target: 10.250.30.10, user: ops, tasks: 2, 'Bad Key': 1 }",
        ),
        (
            "args: { target: 10.250.30.10, user: ops, tasks: 2 }",
            f"args: {{ target: 10.250.30.10, user: ops, {MANY_ARGS} }}",
        ),
        # Only the two managed check ports are supported from an attacker source.
        (
            "check: { kind: port_closed, from: attacker, target: 10.250.30.10, port: 22 }",
            "check: { kind: port_closed, from: attacker, target: 10.250.30.10, port: 443 }",
        ),
        # Checks must come from a managed probe node and point at a real IPv4 target.
        (
            "check: { kind: port_closed, from: attacker, target: 10.250.30.10, port: 22 }",
            "check: { kind: port_closed, from: target, target: 10.250.30.10, port: 22 }",
        ),
        (
            "check: { kind: port_closed, from: attacker, target: 10.250.30.10, port: 22 }",
            "check: { kind: port_closed, from: attacker, target: target.local, port: 22 }",
        ),
        # An interactive attacker console is restricted to a plain shell without user override.
        (
            "console: { type: none }",
            "console: { type: shell, shell: /bin/bash, user: root }",
        ),
        (
            "console: { type: none }",
            "console: { type: shell, shell: /usr/bin/python3 }",
        ),
        # Attack tools need an addressable IPv4 interface.
        (
            "      - { name: eth1, network: monitored, ip: 10.250.30.66/24 }",
            "      - { name: eth1, network: monitored }",
        ),
    ],
)
def test_managed_attack_and_probe_contract_rejects_edge_cases(old, new):
    topo = parse_topology(CAMPAIGN_TEXT.replace(old, new, 1))
    assert not _managed(topo)


def test_attack_url_must_stay_inside_the_sandbox():
    with_url = CAMPAIGN_TEXT.replace(
        "  - key: syn-flood",
        "  - key: web-probe\n"
        "    title: Web probe\n"
        "    from: attacker\n"
        "    script: sqli_probe.sh\n"
        "    args: { url: http://10.250.30.10/login }\n"
        "    mitre: T1190\n"
        "  - key: syn-flood",
        1,
    )
    assert _managed(parse_topology(with_url))
    outside = parse_topology(
        with_url.replace("http://10.250.30.10/login", "http://192.0.2.10/login")
    )
    assert not _managed(outside)


def test_configured_policy_reads_the_msf_setting(monkeypatch):
    topo = load_topology(MSF)
    monkeypatch.setattr(settings, "network_driver", "linux-bridge")
    monkeypatch.setattr(settings, "msf_enabled", False)
    assert not routing_policy.supports_configured_runtime(topo)
    monkeypatch.setattr(settings, "msf_enabled", True)
    assert routing_policy.supports_configured_runtime(topo)


def test_attacker_image_cannot_be_swapped_for_the_metasploit_one():
    topo = parse_topology(
        CAMPAIGN_TEXT.replace(
            "image: cyberrange/attacker:latest", f"image: {routing_policy.MSF_IMAGE}"
        )
    )
    assert not _managed(topo)
    assert not _managed(topo, msf_enabled=True)


def test_msf_lab_requires_the_opt_in_setting():
    topo = load_topology(MSF)
    assert not _managed(topo)
    assert _managed(topo, msf_enabled=True)
    # Even when opted in, the msf node only runs payloads shipped in its image.
    swapped = parse_topology(MSF_TEXT.replace("script: msf_ssh_login.sh", "script: hydra_ssh.sh"))
    assert not _managed(swapped, msf_enabled=True)


async def test_publish_and_start_a_managed_adversary_lab(
    client, instructor_headers, student_headers, monkeypatch
):
    monkeypatch.setattr(settings, "network_driver", "linux-bridge")
    monkeypatch.setattr(settings, "msf_enabled", False)
    created = await client.post(
        "/api/v1/scenarios",
        json={"topology_yaml": CAMPAIGN_TEXT, "is_published": True},
        headers=instructor_headers,
    )
    assert created.status_code == 201, created.text
    scenario_id = created.json()["id"]

    owner = (await client.get("/api/v1/auth/me", headers=student_headers)).json()["id"]
    assigned = await client.post(
        "/api/v1/assignments",
        json={"scenario_id": scenario_id, "student_ids": [owner], "due_at": "2028-01-01T00:00:00Z"},
        headers=instructor_headers,
    )
    assert assigned.status_code == 201, assigned.text

    with patch("app.services.sandbox_service.dispatch", lambda _: None):
        started = await client.post(
            "/api/v1/sandboxes", json={"scenario_id": scenario_id}, headers=student_headers
        )
    assert started.status_code == 202, started.text
    lab_id = started.json()["id"]
    with sync_session() as db:
        db.get(Sandbox, uuid.UUID(lab_id)).status = SandboxStatus.RUNNING

    catalog = await client.get(f"/api/v1/sandboxes/{lab_id}/attacks", headers=instructor_headers)
    assert catalog.status_code == 200
    assert [item["key"] for item in catalog.json()] == [
        "recon-nmap",
        "ssh-bruteforce",
        "syn-flood",
    ]
    with patch("app.api.routes.attacks.run_attack_task") as task:
        run = await client.post(
            f"/api/v1/sandboxes/{lab_id}/attacks/recon-nmap/run",
            json={"args_override": {}},
            headers=instructor_headers,
        )
        assert run.status_code == 202, run.text
        assert task.apply_async.call_args.kwargs["args"] == [run.json()["id"]]
    with patch("app.api.routes.attacks.run_campaign") as campaign:
        campaign.delay.return_value = MagicMock(id="campaign-job")
        queued = await client.post(
            f"/api/v1/sandboxes/{lab_id}/campaign/run", headers=instructor_headers
        )
        assert queued.status_code == 202, queued.text
        assert queued.json()["job_id"] == "campaign-job"
    with sync_session() as db:
        actions = db.scalars(select(AuditLog.action).order_by(AuditLog.created_at)).all()
        assert "attack.run" in actions and "campaign.run" in actions


async def test_msf_publish_follows_the_config_setting(client, instructor_headers, monkeypatch):
    monkeypatch.setattr(settings, "network_driver", "linux-bridge")
    monkeypatch.setattr(settings, "msf_enabled", False)
    body = {"topology_yaml": MSF_TEXT, "is_published": True}
    rejected = await client.post("/api/v1/scenarios", json=body, headers=instructor_headers)
    assert rejected.status_code == 422

    monkeypatch.setattr(settings, "msf_enabled", True)
    published = await client.post("/api/v1/scenarios", json=body, headers=instructor_headers)
    assert published.status_code == 201, published.text
    assert published.json()["slug"] == "msf-ssh-payload"


def test_msf_attack_runs_the_metasploit_script():
    sid = _running_sandbox(MSF_TEXT)
    run_id = _queued_run(sid, "msf-ssh-login")
    with (
        patch("app.workers.tasks.attacks.DockerRuntime") as runtime,
        patch("app.workers.tasks.attacks.event_bus.publish_sync"),
    ):
        runtime.return_value.get_node.return_value.labels = {
            LABEL_MANAGED: "true",
            LABEL_SANDBOX: sid,
        }
        runtime.return_value.exec_stream.return_value = MagicMock(
            exit_code=0, output="[+] Login Successful\n"
        )
        run_attack(run_id)
        cmd = runtime.return_value.exec_stream.call_args.args[1]
        assert cmd[0] == "/opt/attacks/msf_ssh_login.sh"
        assert "--target" in cmd and "10.250.31.10" in cmd
        assert runtime.return_value.exec_stream.call_args.kwargs["timeout"] == 900
    with sync_session() as db:
        row = db.get(AttackRun, uuid.UUID(run_id))
        assert row.status == JobStatus.SUCCEEDED


def test_campaign_runs_the_attacks_in_declaration_order():
    sid = _running_sandbox(CAMPAIGN_TEXT)
    with (
        patch("app.workers.tasks.attacks.chain") as campaign_chain,
        patch("app.workers.tasks.attacks.event_bus.publish_sync") as publish,
    ):
        ids = run_campaign(sid)
        assert len(ids) == 3
        assert len(campaign_chain.call_args.args) == 3
        assert publish.call_args.args[1]["type"] == "campaign.started"
    with sync_session() as db:
        keys = [db.get(AttackRun, uuid.UUID(run_id)).attack_key for run_id in ids]
    assert keys == ["recon-nmap", "ssh-bruteforce", "syn-flood"]
