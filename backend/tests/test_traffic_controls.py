from pathlib import Path
from unittest.mock import patch

from sqlalchemy import select

from app.db.session import sync_session
from app.models import Sandbox, SandboxStatus, Scenario, User
from app.workers.tasks.attacks import apply_traffic_request

SOURCE = Path(__file__).resolve().parents[2] / "topologies/scenario-02-ospf-ids/topology.yaml"
MANAGED = (
    Path(__file__).resolve().parents[2] / "topologies/scenario-07-traffic-monitoring/topology.yaml"
)


async def test_managed_traffic_catalog_is_staff_only(client, instructor_headers, student_headers):
    topology = MANAGED.read_text(encoding="utf-8")
    created = await client.post(
        "/api/v1/scenarios",
        headers=instructor_headers,
        json={"topology_yaml": topology, "is_published": True},
    )
    assert created.status_code == 201
    with sync_session() as db:
        scenario = db.scalar(select(Scenario).where(Scenario.slug == "traffic-monitoring"))
        sandbox = Sandbox(
            scenario_id=scenario.id, owner_id=scenario.author_id, status=SandboxStatus.RUNNING
        )
        db.add(sandbox)
        db.flush()
        path = f"/api/v1/sandboxes/{sandbox.id}/traffic"
    assert (await client.get(path, headers=student_headers)).status_code == 403
    response = await client.get(path, headers=instructor_headers)
    assert response.status_code == 200
    assert [(profile["name"], profile["from"]) for profile in response.json()] == [
        ("normal-http", "generator"),
        ("normal-icmp", "generator"),
    ]


async def test_staff_controls_declared_profile(client, instructor_headers, student_headers):
    with sync_session() as db:
        scenario = Scenario(slug="controls", title="Controls", topology_yaml=SOURCE.read_text())
        owner = db.scalar(select(User).where(User.username == "student1"))
        db.add(scenario)
        db.flush()
        sandbox = Sandbox(scenario_id=scenario.id, owner_id=owner.id, status=SandboxStatus.RUNNING)
        db.add(sandbox)
        db.flush()
        sid = str(sandbox.id)
    base = f"/api/v1/sandboxes/{sid}"
    route = base + "/traffic/h1-ping-srv/start"
    assert (await client.post(route, headers=student_headers)).status_code == 403
    assert (
        await client.post(base + "/traffic/unknown/start", headers=instructor_headers)
    ).status_code == 404
    with patch.object(apply_traffic_request, "apply_async") as queue:
        res = await client.post(route, headers=instructor_headers)
        assert res.status_code == 202
        row = res.json()
        assert row["kind"] == "traffic" and row["status"] == "queued"
        assert queue.call_args.kwargs["args"] == [row["id"]]
    with patch("app.workers.tasks.attacks.control_traffic") as control:
        apply_traffic_request(row["id"])
        apply_traffic_request(row["id"])
        control.assert_called_once_with(sid, "h1-ping-srv", "start")
    history = await client.get(base + "/attack-runs", headers=instructor_headers)
    assert history.json()[0]["status"] == "succeeded"
