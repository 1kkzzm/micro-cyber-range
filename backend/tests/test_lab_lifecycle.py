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
    client, instructor_headers, student_headers, monkeypatch,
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
        f"{API}/assignments", headers=teacher,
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
                sandbox_id, provision_seconds=0.5, nodes={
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
    assert (await client.get(f"{url}/topology", headers=student)).status_code == 200
    assert (await client.delete(url, headers=student)).status_code == 202
    provision.execute_lab_job.run(sent[-1])
    assert (await client.get(url, headers=student)).json()["status"] == "destroyed"
    assert events.count("sandbox.destroyed") == 1
    assert (await client.delete(f"{API}/scenarios/{scenario_id}", headers=teacher)).status_code == 409
