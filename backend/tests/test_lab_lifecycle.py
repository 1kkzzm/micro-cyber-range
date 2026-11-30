from pathlib import Path
from uuid import UUID

from app.db.session import sync_session
from app.models import Sandbox
from app.services import sandbox_service
from app.workers.tasks import provision
from orchestrator.state import NodeState, SandboxState

TOPOLOGY = (
    Path(__file__).resolve().parents[2] / "topologies/examples/3-node-ping.yaml"
).read_text()
API = "/api/v1"


async def test_lab_job_is_durable_and_ready_event_follows_commit(
    client,
    instructor_headers,
    student_headers,
    monkeypatch,
):
    teacher, student = instructor_headers, student_headers
    created = await client.post(
        f"{API}/scenarios",
        json={"is_published": True, "topology_yaml": TOPOLOGY},
        headers=teacher,
    )
    scenario_id = created.json()["id"]
    request = {"scenario_id": scenario_id}
    assert (await client.post(f"{API}/sandboxes", json=request, headers=student)).status_code == 404
    uid = (await client.get(f"{API}/auth/me", headers=student)).json()["id"]
    response = await client.post(
        f"{API}/assignments",
        headers=teacher,
        json={"scenario_id": scenario_id, "student_ids": [uid], "due_at": "2020-01-01T00:00:00Z"},
    )
    assert response.status_code == 201

    sent = []

    def enqueue(job_id):
        sent.append(job_id)
        raise OSError("broker down")

    monkeypatch.setattr(sandbox_service, "dispatch", enqueue, raising=False)
    response = await client.post(f"{API}/sandboxes", json=request, headers=student)
    assert response.status_code == 202, response.text
    lab = response.json()
    url = f"{API}/sandboxes/{lab['id']}"
    assert lab["status"] == "pending"
    assert lab["expires_at"] is None
    assert len(lab["nodes"]) == 3
    assert (await client.post(f"{API}/sandboxes", json=request, headers=student)).status_code == 429

    events = []
    updates = []

    def publish(_, event):
        events.append(event["type"])
        if event["type"] == "provision.done":
            with sync_session() as db:
                row = db.get(Sandbox, UUID(lab["id"]))
                updates.append((row.status, {n.container_name for n in row.nodes}))

    class Runtime:
        def provision(self, sandbox_id, topo, *, base_dir, on_event):
            on_event({"type": "provision.done", "seconds": 0.5})
            return SandboxState(
                sandbox_id,
                provision_seconds=0.5,
                nodes={
                    n.name: NodeState(n.name, n.kind, n.name, f"test-{n.name}", status="running")
                    for n in topo.nodes
                },
            )

        def teardown(self, sandbox_id):
            pass

    monkeypatch.setattr(provision, "build_engine", Runtime)
    monkeypatch.setattr(provision.event_bus, "publish_sync", publish)
    provision.execute_lab_job.run(sent[0])
    provision.execute_lab_job.run(sent[0])
    assert updates == [("running", {"test-h1", "test-r1", "test-h2"})]
    info = (await client.get(url, headers=student)).json()
    assert info["status"] == "running"
    assert info["expires_at"]
    graph = (await client.get(f"{url}/topology", headers=student)).json()
    assert graph["sandbox_status"] == "running"
    assert (await client.delete(url, headers=student)).status_code == 202
    provision.execute_lab_job.run(sent[-1])
    assert (await client.get(url, headers=student)).json()["status"] == "destroyed"
    graph = (await client.get(f"{url}/topology", headers=student)).json()
    assert graph["sandbox_status"] == "destroyed"
    assert {node["status"] for node in graph["nodes"] if node["kind"] != "network"} == {"stopped"}
    assert events.count("sandbox.destroyed") == 1
    scenario_url = f"{API}/scenarios/{scenario_id}"
    etag = (await client.get(scenario_url, headers=teacher)).headers["ETag"]
    assert (
        await client.delete(scenario_url, headers={**teacher, "If-Match": etag})
    ).status_code == 409


async def test_expiry_queues_one_destroy_for_a_stopped_lab(monkeypatch):
    from datetime import timedelta

    from app.db.base import utcnow
    from app.models import LabOperation, SandboxStatus, Scenario, User, UserRole
    from app.workers.tasks import maintenance

    sent = []
    monkeypatch.setattr(sandbox_service, "dispatch", sent.append)
    with sync_session() as db:
        owner = User(
            username="expiry",
            email="expiry@test.local",
            password_hash="unused",
            role=UserRole.STUDENT,
        )
        scenario = Scenario(slug="expiry-fixture", title="Expiry", topology_yaml=TOPOLOGY)
        db.add_all([owner, scenario])
        db.flush()
        expired = Sandbox(
            scenario_id=scenario.id,
            owner_id=owner.id,
            status=SandboxStatus.STOPPED,
            expires_at=utcnow() - timedelta(seconds=1),
            needs_cleanup=True,
        )
        later = Sandbox(
            scenario_id=scenario.id,
            owner_id=owner.id,
            status=SandboxStatus.STOPPED,
            expires_at=utcnow() + timedelta(minutes=1),
            needs_cleanup=True,
        )
        db.add_all([expired, later])

    assert maintenance.expire_sandboxes.run() == 1
    assert maintenance.expire_sandboxes.run() == 0
    with sync_session() as db:
        job = db.get(LabOperation, UUID(sent[0]))
        assert job.sandbox_id == expired.id and job.action == "destroy"
        assert db.get(Sandbox, expired.id).status == SandboxStatus.DESTROYING
        assert db.get(Sandbox, later.id).status == SandboxStatus.STOPPED


async def test_managed_lab_rejects_unapproved_image(client, instructor_headers, monkeypatch):
    src = TOPOLOGY.replace("cyberrange/host:latest", "test/other-host:latest")
    created = await client.post(
        f"{API}/scenarios", headers=instructor_headers, json={"topology_yaml": src}
    )
    assert created.status_code == 201, created.text
    sent = []
    monkeypatch.setattr(sandbox_service, "dispatch", sent.append)
    response = await client.post(
        f"{API}/sandboxes", headers=instructor_headers, json={"scenario_id": created.json()["id"]}
    )
    assert response.status_code == 422
    assert sent == []
