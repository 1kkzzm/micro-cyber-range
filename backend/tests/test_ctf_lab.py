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

CTF = Path(__file__).resolve().parents[2] / "topologies/ctf-linux-file-discovery/topology.yaml"
WEB = CTF.parent.parent / "scenario-05-web-security-evidence/topology.yaml"
SOC = CTF.parent.parent / "scenario-06-soc-incident-triage/topology.yaml"
API = "/api/v1"
STATIC_REVERSE_ANSWER = "CR{reverse_101}"


@pytest.mark.parametrize(
    ("fixture", "count", "points"), [(CTF, 1, 25), (WEB, 6, 450), (SOC, 6, 525)]
)
async def test_ctf_lab_provisions_and_scores_all_artifacts(
    client, instructor_headers, student_headers, monkeypatch, fixture, count, points
):
    artifacts = {}

    class Runtime:
        def require_apparmor(self):
            pass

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
    challenges = [item for item in load_topology(fixture).challenges if item.delivery != "tcp"]
    injected = [challenge for challenge in challenges if challenge.flag.inject]
    assert len(challenges) == count
    assert len(artifacts) == len(injected)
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
        if injection is None:
            flag = STATIC_REVERSE_ANSWER
        else:
            flag = flag_service.generate_flag(sandbox["id"], challenge.key)
            artifact = artifacts[injection.path]
            assert decoders[injection.encoding](artifact) == (
                injection.content or "{flag}"
            ).replace("{flag}", flag)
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
    topology = load_topology(WEB)
    assert routing_policy.supports_runtime(topology, network_driver="docker")
    injected = [challenge for challenge in topology.challenges if challenge.flag.inject]
    injected[0].flag.inject.path = injected[-1].flag.inject.path
    assert not routing_policy.supports_runtime(topology, network_driver="linux-bridge")


async def test_static_flag_is_scored_without_injection(
    client, instructor_headers, student_headers, monkeypatch
):
    answer = "CR{static-test-answer}"
    sha256 = flag_service.digest(answer)
    topology = CTF.read_text(encoding="utf-8").split("challenges:", 1)[0]
    topology += f"""challenges:
  - key: review
    title: Static worksheet
    type: flag
    points: 10
    flag:
      sha256: "{sha256}"
"""

    class Runtime:
        def require_apparmor(self):
            pass

        def create_and_start(self, sid, node, resources, env):
            return SimpleNamespace(id=node.name, name=node.name), 1

    monkeypatch.setattr(sandbox_service, "dispatch", lambda job_id: None)
    monkeypatch.setattr(event_bus.get_async_redis(), "eval", AsyncMock(return_value=1))
    monkeypatch.setattr(
        provision, "build_engine", lambda: Orchestrator(runtime=Runtime(), network=object())
    )
    created = await client.post(
        f"{API}/scenarios",
        headers=instructor_headers,
        json={"topology_yaml": topology, "is_published": True},
    )
    assert created.status_code == 201, created.text
    scenario = created.json()["id"]
    student = (await client.get(f"{API}/auth/me", headers=student_headers)).json()["id"]
    assigned = await client.post(
        f"{API}/assignments",
        headers=instructor_headers,
        json={"scenario_id": scenario, "student_ids": [student]},
    )
    assert assigned.status_code == 201
    public = await client.get(f"{API}/scenarios/{scenario}", headers=student_headers)
    assert public.status_code == 200 and sha256 not in public.text
    lab = await client.post(
        f"{API}/sandboxes", headers=student_headers, json={"scenario_id": scenario}
    )
    assert lab.status_code == 202, lab.text
    provision.execute_lab_job.run(lab.json()["job_id"])
    sandbox = lab.json()["id"]
    path = f"{API}/sandboxes/{sandbox}"
    assert (await client.get(path, headers=student_headers)).json()["status"] == "running"
    for flag, correct, points in (
        (flag_service.generate_flag(sandbox, "review"), False, 0),
        (f" {answer}\n", True, 10),
        (answer, True, 0),
    ):
        result = await client.post(
            f"{path}/submissions",
            headers=student_headers,
            json={"challenge_key": "review", "flag": flag},
        )
        assert result.status_code == 200, result.text
        assert (result.json()["correct"], result.json()["points_awarded"]) == (correct, points)
