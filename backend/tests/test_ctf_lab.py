import base64
import codecs
import gzip
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.services import event_bus, flag_service, routing_policy, sandbox_service
from app.workers.tasks import provision
from orchestrator.engine import Orchestrator
from orchestrator.topology import load_topology

CTF = Path(__file__).resolve().parents[2] / "topologies/scenario-03-ctf-fundamentals/topology.yaml"
WEB = CTF.parent.parent / "scenario-05-web-security-evidence/topology.yaml"
SOC = CTF.parent.parent / "scenario-06-soc-incident-triage/topology.yaml"
API = "/api/v1"


@pytest.mark.parametrize(
    ("fixture", "count", "points"), [(CTF, 8, 650), (WEB, 6, 450), (SOC, 6, 525)]
)
async def test_ctf_lab_provisions_and_scores_all_artifacts(
    client, instructor_headers, student_headers, monkeypatch, fixture, count, points
):
    artifacts = {}

    class Runtime:
        def create_and_start(self, sid, node, resources, env):
            assert not node.interfaces
            return SimpleNamespace(id=node.name, name=node.name), 1

        def get(self, name):
            return name

        def put_file(self, container, path, data, mode):
            assert container in {"workstation", "analyst"} and mode == 0o644
            artifacts[path] = data

    dispatched = []
    monkeypatch.setattr(sandbox_service, "dispatch", dispatched.append)
    # The project's fakeredis fixture does not load the Lua extension.
    monkeypatch.setattr(event_bus.get_async_redis(), "eval", AsyncMock(return_value=1))
    monkeypatch.setattr(
        provision, "build_engine", lambda: Orchestrator(runtime=Runtime(), network=object())
    )

    created = await client.post(
        f"{API}/scenarios",
        json={"is_published": True, "topology_yaml": fixture.read_text(encoding="utf-8")},
        headers=instructor_headers,
    )
    assert created.status_code == 201, created.text
    scenario_id = created.json()["id"]
    student = (await client.get(f"{API}/auth/me", headers=student_headers)).json()
    assigned = await client.post(
        f"{API}/assignments",
        headers=instructor_headers,
        json={"scenario_id": scenario_id, "student_ids": [student["id"]]},
    )
    assert assigned.status_code == 201, assigned.text
    created = await client.post(
        f"{API}/sandboxes", headers=student_headers, json={"scenario_id": scenario_id}
    )
    assert created.status_code == 202, created.text
    sandbox = created.json()
    assert dispatched == [sandbox["job_id"]]
    provision.execute_lab_job.run(dispatched[0])
    sandbox_url = f"{API}/sandboxes/{sandbox['id']}"
    current = await client.get(sandbox_url, headers=student_headers)
    assert current.json()["status"] == "running", current.text

    decoders = {
        "text": bytes.decode,
        "base64": lambda data: base64.b64decode(data, validate=True).decode(),
        "hex": lambda data: bytes.fromhex(data.decode()).decode(),
        "rot13": lambda data: codecs.decode(data.decode(), "rot_13"),
        "gzip": lambda data: gzip.decompress(data).decode(),
    }
    challenges = load_topology(fixture).challenges
    assert len(challenges) == len(artifacts) == count
    key = challenges[0].key
    wrong = await client.post(
        f"{sandbox_url}/submissions",
        headers=student_headers,
        json={"challenge_key": key, "flag": flag_service.generate_flag("other", key)},
    )
    assert wrong.status_code == 200 and not wrong.json()["correct"], wrong.text
    total = 0
    for challenge in challenges:
        injection = challenge.flag.inject
        flag = flag_service.generate_flag(sandbox["id"], challenge.key)
        artifact = artifacts[injection.path]
        assert decoders[injection.encoding](artifact) == (injection.content or "{flag}").replace(
            "{flag}", flag
        )
        total += challenge.points
        submission = await client.post(
            f"{sandbox_url}/submissions",
            headers=student_headers,
            json={"challenge_key": challenge.key, "flag": flag},
        )
        assert submission.status_code == 200, submission.text
        assert submission.json()["total_score"] == total
    scoreboard = await client.get(f"{API}/scoreboard", headers=student_headers)
    assert scoreboard.json()["entries"][0]["score"] == points


def test_managed_flag_artifacts_require_a_challenge_specific_offline_path():
    topology = load_topology(CTF)
    assert routing_policy.supports_runtime(topology, network_driver="docker")
    topology.challenges[0].flag.inject.path = topology.challenges[-1].flag.inject.path
    assert not routing_policy.supports_runtime(topology, network_driver="linux-bridge")
