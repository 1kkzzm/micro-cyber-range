from pathlib import Path

from app.services import sandbox_service

TOPOLOGY = (
    Path(__file__).resolve().parents[2] / "topologies/examples/3-node-ping.yaml"
).read_text()
ROOT = "/api/v1"


async def test_scenario_requires_strong_if_match_for_edits_and_delete(client, instructor_headers):
    staff = instructor_headers
    created = await client.post(
        f"{ROOT}/scenarios", headers=staff, json={"topology_yaml": TOPOLOGY}
    )
    assert created.status_code == 201, created.text
    url = f"{ROOT}/scenarios/{created.json()['id']}"
    assert created.headers["location"] == url
    current = await client.get(url, headers=staff)
    etag = current.headers["etag"]
    assert etag.startswith('"') and not etag.startswith("W/")
    body = {"is_published": True}
    for method in ("PATCH", "PUT", "DELETE"):
        kwargs = {} if method == "DELETE" else {"json": body}
        result = await client.request(method, url, headers=staff, **kwargs)
        assert result.status_code == 428, result.text
        assert "no-store" in result.headers["cache-control"]

    weak = await client.patch(url, headers={**staff, "If-Match": f"W/{etag}"}, json=body)
    assert weak.status_code == 412, weak.text
    invalid = await client.patch(url, headers={**staff, "If-Match": f"*, {etag}"}, json=body)
    assert invalid.status_code == 400, invalid.text
    updated = await client.patch(
        url,
        headers={**staff, "If-Match": f'"wrong,tag", {etag}'},
        json=body,
    )
    assert updated.status_code == 200, updated.text
    assert updated.headers["etag"] != etag
    stale = await client.patch(
        url, headers={**staff, "If-Match": etag}, json={"is_published": False}
    )
    assert stale.status_code == 412, stale.text
    assert (await client.delete(url, headers={**staff, "If-Match": etag})).status_code == 412
    assert (
        await client.delete(url, headers={**staff, "If-Match": updated.headers["etag"]})
    ).status_code == 204


async def test_accepted_sandbox_links_to_scoped_operation(
    client,
    instructor_headers,
    student_headers,
    monkeypatch,
):
    monkeypatch.setattr(sandbox_service, "dispatch", lambda _: None)
    scenario = await client.post(
        f"{ROOT}/scenarios", headers=instructor_headers, json={"topology_yaml": TOPOLOGY}
    )
    scenario_body = {"scenario_id": scenario.json()["id"]}
    accepted = await client.post(
        f"{ROOT}/sandboxes", headers=instructor_headers, json=scenario_body
    )
    assert accepted.status_code == 202, accepted.text
    created = accepted.json()
    location = accepted.headers["location"]
    assert location == created["status_url"]
    assert location == f"{ROOT}/sandboxes/{created['id']}/operations/{created['job_id']}"
    result = await client.get(location, headers=instructor_headers)
    assert result.status_code == 200 and result.json()["status"] == "queued"
    assert result.json()["action"] == "provision"
    assert result.headers["cache-control"] == "private, no-store"
    assert (await client.get(location, headers=student_headers)).status_code == 403
    destroyed = await client.delete(f"{ROOT}/sandboxes/{created['id']}", headers=instructor_headers)
    assert destroyed.status_code == 202, destroyed.text
    assert destroyed.headers["location"] == destroyed.json()["status_url"]
    assert (await client.get(location, headers=instructor_headers)).json()["status"] == "cancelled"
