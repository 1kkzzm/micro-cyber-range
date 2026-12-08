from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import UUID

import yaml
from sqlalchemy import update

from app.db.session import sync_session
from app.models import Award, Challenge, LabOperation, Sandbox, SandboxStatus
from app.services import (
    event_bus,
    flag_service,
    learning_service,
    sandbox_service,
    scenario_service,
)
from app.workers.tasks import provision

API = "/api/v1"
FIXTURE = Path(__file__).resolve().parents[2] / "topologies/examples/3-node-ping.yaml"
ANSWER = "CR{worksheet-test-data}"


async def test_admin_can_start_a_personal_workspace(
    client, admin_headers, instructor_headers, monkeypatch
):
    dispatched = []
    monkeypatch.setattr(sandbox_service, "dispatch", dispatched.append)
    created = await client.post(
        f"{API}/scenarios",
        headers=instructor_headers,
        json={"topology_yaml": FIXTURE.read_text(encoding="utf-8"), "is_published": True},
    )
    assert created.status_code == 201, created.text
    scenario_id = created.json()["id"]
    entry = await client.get(f"{API}/learning/labs/{scenario_id}", headers=admin_headers)
    assert entry.json()["can_practice"] and entry.json()["mode"] == "network"
    preview = await client.get(f"{API}/learning/labs/{scenario_id}", headers=instructor_headers)
    assert not preview.json()["can_practice"]
    request = {"scenario_id": scenario_id, "practice": True}
    forbidden = await client.post(f"{API}/sandboxes", headers=instructor_headers, json=request)
    assert forbidden.status_code == 403
    started = await client.post(f"{API}/sandboxes", headers=admin_headers, json=request)
    assert started.status_code == 202, started.text
    admin = (await client.get(f"{API}/auth/me", headers=admin_headers)).json()
    assert started.json()["owner_id"] == admin["id"]
    assert dispatched == [started.json()["job_id"]]


async def test_expired_lab_waits_for_a_pending_node_operation(
    client, instructor_headers, student_headers, monkeypatch
):
    monkeypatch.setattr(sandbox_service, "dispatch", lambda _job_id: None)
    created = await client.post(
        f"{API}/scenarios",
        headers=instructor_headers,
        json={"topology_yaml": FIXTURE.read_text(encoding="utf-8"), "is_published": True},
    )
    assert created.status_code == 201, created.text
    scenario_id = created.json()["id"]
    learner = (await client.get(f"{API}/auth/me", headers=student_headers)).json()["id"]
    assigned = await client.post(
        f"{API}/assignments",
        headers=instructor_headers,
        json={"scenario_id": scenario_id, "student_ids": [learner]},
    )
    assert assigned.status_code == 201, assigned.text
    started = await client.post(
        f"{API}/sandboxes", headers=student_headers, json={"scenario_id": scenario_id}
    )
    assert started.status_code == 202, started.text
    sandbox_id = UUID(started.json()["id"])
    provision_id = UUID(started.json()["job_id"])
    sandbox_url = f"{API}/sandboxes/{sandbox_id}"
    entry_url = f"{API}/learning/labs/{scenario_id}"

    async def assert_entry(expected_action):
        response = await client.get(entry_url, headers=student_headers)
        assert response.status_code == 200, response.text
        assert response.json()["action"] == expected_action
        assert response.json()["sandbox_id"] == str(sandbox_id)

    expired_at = datetime(2000, 1, 1, tzinfo=UTC)
    with sync_session() as db:
        db.get(Sandbox, sandbox_id).expires_at = expired_at
    # An expired pending lab can still cancel its queued provision job.
    await assert_entry("cleanup")

    with sync_session() as db:
        sandbox = db.get(Sandbox, sandbox_id)
        sandbox.status = SandboxStatus.RUNNING
        sandbox.expires_at = None
        db.get(LabOperation, provision_id).status = "succeeded"
    stopped = await client.post(f"{sandbox_url}/nodes/h1/actions/stop", headers=student_headers)
    assert stopped.status_code == 202, stopped.text
    node_operation_id = UUID(stopped.json()["job_id"])
    await assert_entry("resume")

    with sync_session() as db:
        db.get(Sandbox, sandbox_id).expires_at = expired_at
    await assert_entry("waiting")
    with sync_session() as db:
        db.get(LabOperation, node_operation_id).status = "running"
    await assert_entry("waiting")

    with sync_session() as db:
        db.get(LabOperation, node_operation_id).status = "succeeded"
    await assert_entry("cleanup")
    closed = await client.delete(sandbox_url, headers=student_headers)
    assert closed.status_code == 202, closed.text
    await assert_entry("waiting")


async def test_learning_progress_from_published_challenge_to_new_attempt(
    client, instructor_headers, student_headers, monkeypatch
):
    monkeypatch.setattr(sandbox_service, "dispatch", lambda _job_id: None)
    monkeypatch.setattr(event_bus.get_async_redis(), "eval", AsyncMock(return_value=1))
    monkeypatch.setattr(
        learning_service, "utcnow", lambda: datetime(2026, 12, 7, 17, 1, tzinfo=UTC)
    )
    topology = yaml.safe_load(FIXTURE.read_text(encoding="utf-8"))
    created = await client.post(
        f"{API}/scenarios",
        headers=instructor_headers,
        json={
            "topology_yaml": yaml.safe_dump(topology),
            "learning_topic": "Networking",
            "learning_order": 2,
        },
    )
    assert created.status_code == 201, created.text
    scenario_id = created.json()["id"]
    url = f"{API}/scenarios/{scenario_id}"
    entry_url = f"{API}/learning/labs/{scenario_id}"
    current = await client.get(url, headers=instructor_headers)
    scenario_headers = {**instructor_headers, "If-Match": current.headers["ETag"]}
    topology["challenges"].append(
        {
            "key": "worksheet",
            "title": "Network worksheet",
            "type": "flag",
            "points": 25,
            "category": "Fundamentals",
            "difficulty": "medium",
            "rating": 4,
            "flag": {"sha256": flag_service.digest(ANSWER)},
        }
    )
    published = await client.patch(
        url,
        headers=scenario_headers,
        json={
            "topology_yaml": yaml.safe_dump(topology),
            "is_published": True,
        },
    )
    assert published.status_code == 200, published.text
    assert (await client.get(f"{API}/challenges", headers=student_headers)).json()["total"] == 0
    assert (await client.get(entry_url, headers=student_headers)).status_code == 404
    learner = (await client.get(f"{API}/auth/me", headers=student_headers)).json()["id"]
    assigned = await client.post(
        f"{API}/assignments",
        headers=instructor_headers,
        json={
            "scenario_id": scenario_id,
            "student_ids": [learner],
        },
    )
    assert assigned.status_code == 201

    async def entry():
        response = await client.get(entry_url, headers=student_headers)
        assert response.status_code == 200, response.text
        assert response.headers["Cache-Control"] == "no-store"
        return response.json()

    assert (await entry())["action"] == "start"

    async def start_lab():
        response = await client.post(
            f"{API}/sandboxes", headers=student_headers, json={"scenario_id": scenario_id}
        )
        assert response.status_code == 202, response.text
        return response.json()["id"], response.json()["job_id"]

    async def submit(sandbox_id):
        response = await client.post(
            f"{API}/sandboxes/{sandbox_id}/submissions",
            headers=student_headers,
            json={"challenge_key": "worksheet", "flag": ANSWER},
        )
        assert response.status_code == 200, response.text
        return response.json()

    old_id, _ = await start_lab()
    current_entry = await entry()
    assert (current_entry["action"], current_entry["sandbox_id"]) == ("resume", old_id)
    with sync_session() as db:
        db.get(Sandbox, UUID(old_id)).status = SandboxStatus.RUNNING
    assert (await submit(old_id))["points_awarded"] == 25
    with sync_session() as db:
        db.execute(update(Award).values(awarded_at=datetime(2026, 12, 7, 16, 59, tzinfo=UTC)))
        # The mocked provisioner never created runtime resources.
        db.get(Sandbox, UUID(old_id)).status = SandboxStatus.STOPPED
        db.get(Sandbox, UUID(old_id)).expires_at = datetime(2026, 12, 7, 17, tzinfo=UTC)
        db.execute(
            update(LabOperation)
            .where(LabOperation.sandbox_id == UUID(old_id))
            .values(status="succeeded")
        )
    expired_entry = await entry()
    assert (expired_entry["action"], expired_entry["sandbox_id"]) == ("cleanup", old_id)
    expired_catalog = (await client.get(f"{API}/challenges", headers=student_headers)).json()
    assert all(item["sandbox_id"] is None for item in expired_catalog["items"])
    close = await client.delete(f"{API}/sandboxes/{old_id}", headers=student_headers)
    assert close.status_code == 202, close.text
    assert (await entry())["action"] == "waiting"
    provision.execute_lab_job.run(close.json()["job_id"])
    assert (await client.get(f"{API}/sandboxes/{old_id}", headers=student_headers)).json()[
        "status"
    ] == "destroyed"
    assert (await entry())["action"] == "start"

    new_id, _ = await start_lab()
    new_attempt = (
        await client.get(f"{API}/sandboxes/{new_id}/challenges", headers=student_headers)
    ).json()
    # Solved state follows the learner across sandboxes, not the sandbox id.
    assert {row["key"]: row["solved"] for row in new_attempt} == {
        "h1-reach-h2": False,
        "worksheet": True,
    }
    before_repeat = (await client.get(f"{API}/learning/progress", headers=student_headers)).json()
    assert before_repeat == {
        "points": 25,
        "solved": 1,
        "streak_days": 1,
        "labs": [{"scenario_id": scenario_id, "solved": 1, "total": 2}],
    }
    repeat = await submit(new_id)
    assert repeat["points_awarded"] == 0 and repeat["already_solved"] is True
    with sync_session() as db:
        db.execute(
            update(Award)
            .where(Award.sandbox_id == UUID(new_id))
            .values(
                awarded_at=datetime(2026, 12, 7, 17, 1, tzinfo=UTC),
            )
        )
    assert (
        await client.get(f"{API}/learning/progress", headers=student_headers)
    ).json() == before_repeat

    catalog = (
        await client.get(
            f"{API}/challenges",
            headers=student_headers,
            params={
                "q": "worksheet",
                "category": "Fundamentals",
                "difficulty": "medium",
                "solved": "true",
                "limit": 1,
            },
        )
    ).json()
    assert catalog["total"] == 1 and len(catalog["items"]) == 1
    item = catalog["items"][0]
    assert item["solves"] == 1 and item["rating"] == 4 and item["release_date"]
    assert item["sandbox_id"] == new_id and "flag" not in item and "spec" not in item
    manual = await client.post(
        f"{API}/sandboxes/{new_id}/grade",
        headers=instructor_headers,
        json={"challenge_key": "h1-reach-h2"},
    )
    assert manual.status_code == 200, manual.text
    with sync_session() as db:
        db.execute(
            update(Award)
            .where(Award.sandbox_id == UUID(new_id))
            .values(
                awarded_at=datetime(2026, 12, 7, 17, 1, tzinfo=UTC),
            )
        )
    progress = (await client.get(f"{API}/learning/progress", headers=student_headers)).json()
    assert (progress["solved"], progress["points"], progress["streak_days"]) == (2, 35, 2)
    path = (await client.get(f"{API}/learning/path", headers=student_headers)).json()
    assert path[0]["title"] == "Networking"
    entries = path[0]["labs"][0]["challenges"]
    assert [item["key"] for item in entries] == ["h1-reach-h2", "worksheet"]
    assert entries[0]["difficulty"] == "easy" and all(item["solved"] for item in entries)

    topology["challenges"].append({**topology["challenges"][1], "key": "second-worksheet"})
    current = await client.get(url, headers=instructor_headers)
    edit_headers = {**instructor_headers, "If-Match": current.headers["ETag"]}
    change = await client.patch(
        url, headers=edit_headers, json={"topology_yaml": yaml.safe_dump(topology)}
    )
    assert change.status_code == 409
    topology["metadata"]["name"] = "networking-revised"
    copy = await client.post(
        f"{url}/draft-copy", headers=edit_headers, json={"topology_yaml": yaml.safe_dump(topology)}
    )
    assert copy.status_code == 201, copy.text
    assert copy.json()["id"] != scenario_id and not copy.json()["is_published"]
    assert len(copy.json()["challenges"]) == 3 and copy.json()["learning_topic"] == "Networking"
    assert (await client.get(f"{API}/challenges", headers=student_headers)).json()["total"] == 2


async def test_release_is_recorded_per_challenge_and_unknown_legacy_dates_stay_unknown(
    client, instructor_headers, student_headers, monkeypatch
):
    topology = yaml.safe_load(FIXTURE.read_text(encoding="utf-8"))
    first, legacy = topology["challenges"][0], {**topology["challenges"][0], "key": "legacy"}
    topology["challenges"].append(legacy)
    monkeypatch.setattr(scenario_service, "utcnow", lambda: datetime(2026, 11, 1, tzinfo=UTC))
    create = await client.post(
        f"{API}/scenarios",
        headers=instructor_headers,
        json={
            "topology_yaml": yaml.safe_dump(topology),
            "is_published": True,
            "learning_topic": "Custom topic",
        },
    )
    assert create.status_code == 201, create.text
    scenario_id = create.json()["id"]
    url = f"{API}/scenarios/{scenario_id}"
    learner = (await client.get(f"{API}/auth/me", headers=student_headers)).json()["id"]
    assigned = await client.post(
        f"{API}/assignments",
        headers=instructor_headers,
        json={
            "scenario_id": scenario_id,
            "student_ids": [learner],
        },
    )
    assert assigned.status_code == 201
    with sync_session() as db:
        db.execute(
            update(Challenge)
            .where(Challenge.scenario_id == UUID(scenario_id), Challenge.key == "legacy")
            .values(first_published_at=None, release_tracked=False)
        )

    async def patch(body):
        current = await client.get(url, headers=instructor_headers)
        response = await client.patch(
            url, headers={**instructor_headers, "If-Match": current.headers["ETag"]}, json=body
        )
        assert response.status_code == 200, response.text
        return response.json()

    async def release_dates():
        catalog = await client.get(f"{API}/challenges", headers=student_headers)
        assert catalog.status_code == 200, catalog.text
        return {item["key"]: item["release_date"] for item in catalog.json()["items"]}

    monkeypatch.setattr(scenario_service, "utcnow", lambda: datetime(2026, 12, 7, 17, tzinfo=UTC))
    topology["challenges"].append({**first, "key": "late-addition"})
    await patch({"topology_yaml": yaml.safe_dump(topology)})
    expected = {first["key"]: "2026-11-01", "legacy": None, "late-addition": "2026-12-08"}
    assert await release_dates() == expected

    await patch({"is_published": False})
    topology["challenges"].append({**first, "key": "new-draft"})
    await patch({"topology_yaml": yaml.safe_dump(topology)})
    assert await release_dates() == {}
    monkeypatch.setattr(scenario_service, "utcnow", lambda: datetime(2026, 12, 9, tzinfo=UTC))
    await patch({"is_published": True})
    assert await release_dates() == {**expected, "new-draft": "2026-12-09"}

    assert (await patch({"learning_order": 4}))["learning_topic"] == "Custom topic"
    assert (await patch({"learning_topic": "  "}))["learning_topic"] == "routing"
    assert (await client.get(url, headers=instructor_headers)).json()["learning_topic"] == "routing"
