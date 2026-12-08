from pathlib import Path
from uuid import UUID

from sqlalchemy import func, select

from app.db.session import sync_session
from app.models import LabOperation, Sandbox, SandboxStatus
from app.services import sandbox_service
from app.workers.tasks import provision
from orchestrator.exceptions import AppArmorUnavailable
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
    assert response.status_code == 503, response.text
    assert "worker" in response.json()["detail"]
    # A rejected dispatch must not leave a pending lab that blocks the quota.
    assert (await client.get(f"{API}/sandboxes", headers=student)).json()["total"] == 0
    with sync_session() as db:
        assert db.scalar(select(func.count()).select_from(Sandbox)) == 0
        assert db.scalar(select(func.count()).select_from(LabOperation)) == 0

    sent.clear()
    monkeypatch.setattr(sandbox_service, "dispatch", sent.append, raising=False)
    response = await client.post(f"{API}/sandboxes", json=request, headers=student)
    assert response.status_code == 202, response.text
    lab = response.json()
    url = f"{API}/sandboxes/{lab['id']}"
    assert lab["status"] == "pending"
    assert lab["lifecycle_revision"] == 1
    assert lab["expires_at"] is None
    assert len(lab["nodes"]) == 3
    assert (await client.post(f"{API}/sandboxes", json=request, headers=student)).status_code == 429

    events = []
    updates = []
    revisions_at_publish = []
    teardowns = []
    apparmor_available = True

    def publish(_, event):
        events.append(event)
        if event["type"] in ("provision.step", "provision.done", "sandbox.status"):
            with sync_session() as db:
                row = db.get(Sandbox, UUID(lab["id"]))
                revisions_at_publish.append((row.lifecycle_revision, event["lifecycle_revision"]))
                if event["type"] == "provision.done":
                    updates.append((row.status, {n.container_name for n in row.nodes}))

    class Runtime:
        def __init__(self):
            self.runtime = self

        def require_apparmor(self):
            if not apparmor_available:
                raise AppArmorUnavailable("AppArmor unavailable")

        def provision(self, sandbox_id, topo, *, base_dir, flags, on_event):
            on_event({"type": "provision.step", "step": "networks"})
            on_event({"type": "provision.step", "step": "interfaces"})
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
            teardowns.append(sandbox_id)

    monkeypatch.setattr(provision, "build_engine", Runtime)
    monkeypatch.setattr(provision.event_bus, "publish_sync", publish)
    provision.execute_lab_job.run(sent[0])
    provision.execute_lab_job.run(sent[0])
    assert updates == [("running", {"test-h1", "test-r1", "test-h2"})]
    info = (await client.get(url, headers=student)).json()
    assert info["status"] == "running"
    assert info["runtime_generation"] == lab["job_id"]
    assert info["expires_at"]
    graph = (await client.get(f"{url}/topology", headers=student)).json()
    assert graph["sandbox_status"] == "running"
    assert graph["lifecycle_revision"] == info["lifecycle_revision"]
    assert graph["runtime_generation"] == info["runtime_generation"]
    for _ in range(2):
        previous = graph
        reset = await client.post(f"{url}/actions/reset", headers=student)
        assert reset.status_code == 202, reset.text
        job = reset.json()["job_id"]
        pending = (await client.get(f"{url}/topology", headers=student)).json()
        assert pending["sandbox_status"] == "resetting"
        assert pending["runtime_generation"] == previous["runtime_generation"]
        assert pending["lifecycle_revision"] > previous["lifecycle_revision"]
        provision.execute_lab_job.run(job)
        graph = (await client.get(f"{url}/topology", headers=student)).json()
        assert graph["sandbox_status"] == "running"
        assert graph["runtime_generation"] == job
        assert graph["lifecycle_revision"] > pending["lifecycle_revision"]
    steps = [e for e in events if e["type"] == "provision.step"]
    assert [e["step_order"] for e in steps] == [1, 2, 1, 2, 1, 2]
    revisions = [e["lifecycle_revision"] for e in events]
    assert revisions == sorted(revisions)
    assert all(stored == published for stored, published in revisions_at_publish)

    apparmor_available = False
    reset = await client.post(f"{url}/actions/reset", headers=student)
    assert reset.status_code == 202, reset.text
    provision.execute_lab_job.run(reset.json()["job_id"])
    job = await client.get(reset.json()["status_url"], headers=student)
    assert job.json()["status"] == "failed"
    assert teardowns == [lab["id"], lab["id"]]
    with sync_session() as db:
        preserved = db.get(Sandbox, UUID(lab["id"]))
        assert preserved.runtime_state and preserved.needs_cleanup

    assert (await client.delete(url, headers=student)).status_code == 202
    provision.execute_lab_job.run(sent[-1])
    assert teardowns == [lab["id"], lab["id"], lab["id"]]
    assert (await client.get(url, headers=student)).json()["status"] == "destroyed"
    graph = (await client.get(f"{url}/topology", headers=student)).json()
    assert graph["sandbox_status"] == "destroyed"
    assert {node["status"] for node in graph["nodes"] if node["kind"] != "network"} == {"stopped"}
    assert sum(e["type"] == "sandbox.destroyed" for e in events) == 1
    scenario_url = f"{API}/scenarios/{scenario_id}"
    etag = (await client.get(scenario_url, headers=teacher)).headers["ETag"]
    assert (
        await client.delete(scenario_url, headers={**teacher, "If-Match": etag})
    ).status_code == 409


async def test_action_dispatch_failure_restores_previous_status(
    client, instructor_headers, student_headers, monkeypatch
):
    created = await client.post(
        f"{API}/scenarios",
        json={"is_published": True, "topology_yaml": TOPOLOGY},
        headers=instructor_headers,
    )
    scenario_id = created.json()["id"]
    owner = (await client.get(f"{API}/auth/me", headers=student_headers)).json()["id"]
    assigned = await client.post(
        f"{API}/assignments",
        headers=instructor_headers,
        json={"scenario_id": scenario_id, "student_ids": [owner]},
    )
    assert assigned.status_code == 201, assigned.text
    sent = []
    monkeypatch.setattr(sandbox_service, "dispatch", sent.append, raising=False)
    lab = (
        await client.post(
            f"{API}/sandboxes", json={"scenario_id": scenario_id}, headers=student_headers
        )
    ).json()
    with sync_session() as db:
        sandbox = db.get(Sandbox, UUID(lab["id"]))
        sandbox.status = SandboxStatus.RUNNING
        # Finish the provision request without a worker so the next action is admitted.
        provision_op = db.scalar(
            select(LabOperation).where(
                LabOperation.sandbox_id == sandbox.id, LabOperation.action == "provision"
            )
        )
        provision_op.status = "succeeded"

    def broken(job_id):
        raise OSError("broker down")

    monkeypatch.setattr(sandbox_service, "dispatch", broken)
    response = await client.post(
        f"{API}/sandboxes/{lab['id']}/actions/stop", headers=student_headers
    )
    assert response.status_code == 503, response.text
    assert "worker" in response.json()["detail"]
    with sync_session() as db:
        sandbox = db.get(Sandbox, UUID(lab["id"]))
        assert sandbox.status == SandboxStatus.RUNNING
        operation = db.scalar(
            select(LabOperation).where(
                LabOperation.sandbox_id == sandbox.id, LabOperation.action == "stop"
            )
        )
        assert operation.status == "failed"
        assert "worker" in (operation.error_message or "")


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
