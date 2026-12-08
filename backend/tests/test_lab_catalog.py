import json
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import yaml

ROOT = Path(__file__).resolve().parents[2]
TOPOLOGY = (ROOT / "topologies/examples/3-node-ping.yaml").read_text()
WEB = (ROOT / "topologies/scenario-04-web-access-policy/topology.yaml").read_text(encoding="utf-8")
SCENARIOS = "/api/v1/scenarios"
ASSIGNMENTS = "/api/v1/assignments"


async def test_import_json_is_strict_and_stored_as_editable_yaml(client, instructor_headers):
    invalid = await client.post(
        f"{SCENARIOS}/import",
        headers=instructor_headers,
        files={"file": ("topology.json", TOPOLOGY, "application/json")},
    )
    assert invalid.status_code == 422
    source = yaml.safe_load(TOPOLOGY)
    source["metadata"]["title"] = "Kiểm tra import JSON"
    imported = await client.post(
        f"{SCENARIOS}/import",
        headers=instructor_headers,
        files={
            "file": ("topology.JSON", json.dumps(source, ensure_ascii=False), "application/json")
        },
    )
    assert imported.status_code == 201, imported.text
    assert yaml.safe_load(imported.json()["topology_yaml"]) == source
    assert imported.json()["is_published"] is False


async def test_publish_checks_runtime_for_new_and_draft_web_labs(client, instructor_headers):
    headers = instructor_headers
    unsupported = WEB.replace("target: 10.43.40.10", "target: 10.43.40.199")
    body = {"topology_yaml": unsupported, "is_published": True}
    assert (await client.post(SCENARIOS, headers=headers, json=body)).status_code == 422
    draft = await client.post(SCENARIOS, headers=headers, json={**body, "is_published": False})
    assert draft.status_code == 201, draft.text
    url = draft.headers["Location"]
    current = await client.get(url, headers=headers)
    write_headers = {**headers, "If-Match": current.headers["ETag"]}
    denied = await client.patch(url, headers=write_headers, json={"is_published": True})
    assert denied.status_code == 422, denied.text
    published = await client.patch(
        url, headers=write_headers, json={"is_published": True, "topology_yaml": WEB}
    )
    assert published.status_code == 200 and published.json()["is_published"], published.text


async def test_publish_confines_background_traffic_to_the_sandbox(client, instructor_headers):
    source = yaml.safe_load(WEB)
    source["nodes"].append(
        {
            "name": "background",
            "kind": "traffic",
            "image": "cyberrange/traffic:latest",
            "interfaces": [{"name": "eth1", "network": "lab", "ip": "10.43.40.25/24"}],
            "console": {"type": "none"},
            "student_access": False,
        }
    )
    source["traffic"] = [
        {"name": f"background-{kind}", "from": "background", "profile": kind, "target": "web"}
        for kind in ("http", "dns", "icmp")
    ]
    for change in ({"target": "http://web:8080/"}, {"rate": "3/s"}, {"profile": "mixed"}):
        invalid = deepcopy(source)
        invalid["traffic"][0].update(change)
        response = await client.post(
            SCENARIOS,
            headers=instructor_headers,
            json={"topology_yaml": yaml.safe_dump(invalid), "is_published": True},
        )
        assert response.status_code == 422, response.text

    response = await client.post(
        SCENARIOS,
        headers=instructor_headers,
        json={"topology_yaml": yaml.safe_dump(source), "is_published": True},
    )
    assert response.status_code == 201 and response.json()["is_published"], response.text


async def test_scenario_visibility_lifecycle(client, admin_headers, student_headers):
    teacher, student = admin_headers, student_headers
    response = await client.post(SCENARIOS, headers=teacher, json={"topology_yaml": TOPOLOGY})
    assert response.status_code == 201, response.text
    sid = response.json()["id"]
    url = f"{SCENARIOS}/{sid}"
    user = (await client.get("/api/v1/auth/me", headers=student)).json()["id"]
    assert (await client.get(url, headers=student)).status_code == 404
    response = await client.post(
        ASSIGNMENTS, headers=teacher, json={"scenario_id": sid, "student_ids": [user, user]}
    )
    assert response.status_code == 201, response.text
    assert len(response.json()) == 1
    assignment = response.json()[0]["id"]
    assert (await client.get(SCENARIOS, headers=student)).json()["total"] == 0
    etag = (await client.get(url, headers=teacher)).headers["ETag"]
    response = await client.patch(
        url, headers={**teacher, "If-Match": etag}, json={"is_published": True}
    )
    assert response.status_code == 200, response.text
    assert (await client.get(SCENARIOS, headers=student)).json()["total"] == 1
    response = await client.get(url, headers=student)
    assert response.status_code == 200, response.text
    assert "topology_yaml" not in response.json()
    assert (await client.get(f"{url}/graph", headers=student)).status_code == 200
    assert (await client.get(ASSIGNMENTS, headers=student)).json()[0]["id"] == assignment
    assert (await client.delete(f"{ASSIGNMENTS}/{assignment}", headers=teacher)).status_code == 204
    assert (await client.get(f"{url}/graph", headers=student)).status_code == 404
    etag = (await client.get(url, headers=teacher)).headers["ETag"]
    assert (await client.delete(url, headers={**teacher, "If-Match": etag})).status_code == 204


async def test_stale_update_and_duplicate_slug(client, instructor_headers):
    body = {"topology_yaml": TOPOLOGY}
    created = await client.post(SCENARIOS, headers=instructor_headers, json=body)
    assert created.status_code == 201, created.text
    assert (await client.post(SCENARIOS, headers=instructor_headers, json=body)).status_code == 409
    url = f"{SCENARIOS}/{created.json()['id']}"
    etag = (await client.get(url, headers=instructor_headers)).headers["ETag"]
    headers = {**instructor_headers, "If-Match": etag}
    edited = await client.patch(
        url,
        headers=headers,
        json={"topology_yaml": TOPOLOGY.replace("checkpoint v0.5", "v1")},
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["version"] == 2
    assert edited.json()["challenges"][0]["id"] == created.json()["challenges"][0]["id"]
    assert (
        await client.patch(url, headers=headers, json={"is_published": True})
    ).status_code == 412


async def test_import_bundle_checks_assets_before_persist(
    client, instructor_headers, tmp_path, monkeypatch
):
    monkeypatch.setenv("CR_SCENARIO_BUNDLES_DIR", str(tmp_path))
    source = TOPOLOGY.replace(
        "kind: router",
        "kind: router\n    files: [{src: configs/router.conf, dst: /etc/frr/frr.conf}]",
    )

    async def upload(paths):
        buf = BytesIO()
        with ZipFile(buf, "w") as zip_file:
            zip_file.writestr("topology.yaml", source)
            for path in paths:
                zip_file.writestr(path, "! test router config\n")
        return await client.post(
            f"{SCENARIOS}/import",
            headers=instructor_headers,
            files={"file": ("scenario.zip", buf.getvalue(), "application/zip")},
        )

    assert (await upload(["../outside"])).status_code == 422
    assert (await upload([])).status_code == 422
    assert not list(tmp_path.iterdir())
    response = await upload(["configs/router.conf"])
    assert response.status_code == 201, response.text
    assert len(list(tmp_path.glob("*/configs/router.conf"))) == 1
