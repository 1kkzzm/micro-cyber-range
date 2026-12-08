from pathlib import Path

import pytest
from httpx import AsyncClient

from app.core.config import settings

ROOT = Path(__file__).resolve().parents[2]
SCENARIO_2 = (ROOT / "topologies/scenario-02-ospf-ids/topology.yaml").read_text()


async def test_validate_ok(client: AsyncClient, instructor_headers):
    r = await client.post(
        "/api/v1/scenarios/validate",
        content=SCENARIO_2,
        headers={**instructor_headers, "Content-Type": "text/plain"},
    )
    assert r.status_code == 200
    assert r.json()["valid"] is True
    assert r.json()["node_count"] == 7


async def test_validate_errors(client: AsyncClient, instructor_headers):
    bad = SCENARIO_2.replace("network: lan-b", "network: lan-zzz", 1)
    r = await client.post(
        "/api/v1/scenarios/validate",
        content=bad,
        headers={**instructor_headers, "Content-Type": "text/plain"},
    )
    body = r.json()
    assert body["valid"] is False
    assert any("lan-zzz" in e for e in body["errors"])


async def test_preview_graph(client: AsyncClient, instructor_headers):
    r = await client.post(
        "/api/v1/scenarios/preview",
        content=SCENARIO_2,
        headers={**instructor_headers, "Content-Type": "text/plain"},
    )
    assert r.status_code == 200
    g = r.json()
    ids = {n["id"] for n in g["nodes"]}
    assert {"r1", "r2", "r3", "net:lan-a"} <= ids
    assert all(e["target"].startswith("net:") for e in g["edges"])


async def test_student_cannot_validate(client: AsyncClient, student_headers):
    r = await client.post(
        "/api/v1/scenarios/validate",
        content=SCENARIO_2,
        headers={**student_headers, "Content-Type": "text/plain"},
    )
    assert r.status_code == 403


async def test_archive_hides_assigned_scenario_and_restores_it_as_draft(
    client, instructor_headers, student_headers
):
    data = (ROOT / "topologies/scenario-03-ctf-fundamentals/topology.yaml").read_text(
        encoding="utf-8"
    )
    created = await client.post(
        "/api/v1/scenarios",
        headers=instructor_headers,
        json={"topology_yaml": data, "is_published": True},
    )
    assert created.status_code == 201, created.text
    scenario = created.json()["id"]
    url = f"/api/v1/scenarios/{scenario}"
    student = (await client.get("/api/v1/auth/me", headers=student_headers)).json()["id"]
    assigned = await client.post(
        "/api/v1/assignments",
        headers=instructor_headers,
        json={"scenario_id": scenario, "student_ids": [student]},
    )
    assert assigned.status_code == 201
    assert (await client.get(url, headers=student_headers)).status_code == 200
    current = await client.get(url, headers=instructor_headers)
    version = {**instructor_headers, "If-Match": current.headers["etag"]}
    archived = await client.patch(url, headers=version, json={"is_archived": True})
    assert archived.status_code == 200, archived.text
    assert archived.json()["is_archived"] and not archived.json()["is_published"]
    assert (await client.get(url, headers=student_headers)).status_code == 404
    active = await client.get("/api/v1/scenarios", headers=instructor_headers)
    assert active.json()["total"] == 0
    inactive = await client.get("/api/v1/scenarios?archived=true", headers=instructor_headers)
    assert inactive.json()["items"][0]["id"] == scenario
    version["If-Match"] = archived.headers["etag"]
    assert (
        await client.patch(url, headers=version, json={"is_published": True})
    ).status_code == 409
    restored = await client.patch(url, headers=version, json={"is_archived": False})
    assert restored.status_code == 200, restored.text
    assert not restored.json()["is_published"] and not restored.json()["is_archived"]


@pytest.mark.parametrize(
    ("source", "slug"),
    [
        ("examples/vm-node.yaml", "example-vm-node"),
        ("scenario-08-vm-route-recovery/topology.yaml", "vm-route-recovery"),
    ],
)
async def test_publish_vm_requires_enabled_linux_bridge_and_guest_console(
    client: AsyncClient, instructor_headers, monkeypatch, source, slug
):
    vm_yaml = (ROOT / "topologies" / source).read_text(encoding="utf-8")
    body = {"topology_yaml": vm_yaml, "is_published": True}
    monkeypatch.setattr(settings, "vm_enabled", False)
    monkeypatch.setattr(settings, "network_driver", "linux-bridge")
    path = "/api/v1/scenarios"
    assert (await client.post(path, json=body, headers=instructor_headers)).status_code == 422

    monkeypatch.setattr(settings, "vm_enabled", True)
    monkeypatch.setattr(settings, "network_driver", "docker")
    assert (await client.post(path, json=body, headers=instructor_headers)).status_code == 422
    monkeypatch.setattr(settings, "network_driver", "linux-bridge")
    alternate_shell = vm_yaml.replace("shell: vm-console", "shell: /bin/sh")
    response = await client.post(
        path, json={**body, "topology_yaml": alternate_shell}, headers=instructor_headers
    )
    assert response.status_code == 422

    response = await client.post(path, json=body, headers=instructor_headers)
    assert response.status_code == 201
    assert response.json()["slug"] == slug
