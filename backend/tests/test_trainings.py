from pathlib import Path

from app.core.security import create_token
from app.db.session import AsyncSessionLocal
from app.models import Award, AwardSource, Sandbox, User, UserRole
from app.services import sandbox_service

API = "/api/v1"
TOPOLOGIES = Path(__file__).resolve().parents[2] / "topologies"


async def _student(client, headers):
    return (await client.get(f"{API}/auth/me", headers=headers)).json()["id"]


async def _create_scenario(client, headers, folder):
    yaml = (TOPOLOGIES / folder / "topology.yaml").read_text(encoding="utf-8")
    response = await client.post(
        f"{API}/scenarios", headers=headers, json={"topology_yaml": yaml, "is_published": True}
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_training_publish_grants_ordered_labs_and_keeps_progress(
    client, student_headers, instructor_headers, monkeypatch
):
    monkeypatch.setattr(sandbox_service, "dispatch", lambda _: None)
    student_id = await _student(client, student_headers)
    async with AsyncSessionLocal() as db:
        outsider = User(
            username="outsider",
            email="outsider@training.test",
            password_hash="unused",
            role=UserRole.STUDENT,
        )
        db.add(outsider)
        await db.commit()
    outsider_headers = {
        "Authorization": f"Bearer {create_token(str(outsider.id), 'student', 'access')}"
    }
    ctf = await _create_scenario(client, instructor_headers, "scenario-03-ctf-fundamentals")
    defense = await _create_scenario(client, instructor_headers, "scenario-06-soc-incident-triage")
    labs = [
        {"scenario_id": ctf["id"], "mode": "ctf"},
        {"scenario_id": defense["id"], "mode": "defense"},
    ]
    draft = {"title": "Investigation foundations", "labs": labs, "student_ids": [student_id]}
    created = await client.post(f"{API}/trainings", headers=instructor_headers, json=draft)
    assert created.status_code == 201, created.text
    training_id = created.json()["id"]
    path = f"{API}/trainings/{training_id}"
    assert (await client.get(path, headers=student_headers)).status_code == 404
    entry = f"{API}/learning/labs/{ctf['id']}"
    assert (await client.get(entry, headers=student_headers)).status_code == 404
    assert (await client.post(f"{path}/publish", headers=student_headers)).status_code == 403

    edited = await client.put(
        path, headers=instructor_headers, json={**draft, "labs": list(reversed(labs))}
    )
    assert edited.status_code == 200, edited.text
    assert [lab["mode"] for lab in edited.json()["labs"]] == ["defense", "ctf"]
    published = await client.post(f"{path}/publish", headers=instructor_headers)
    assert published.status_code == 200, published.text
    assert (await client.put(path, headers=instructor_headers, json=draft)).status_code == 409
    assert (await client.get(path, headers=outsider_headers)).status_code == 404
    assert (await client.get(entry, headers=outsider_headers)).status_code == 404
    assert (await client.get(entry, headers=student_headers)).json()["action"] == "start"
    assert (await client.get(f"{API}/trainings", headers=student_headers)).json()["total"] == 1
    assert (await client.get(path, headers=student_headers)).json()["roster"] == []

    response = await client.post(
        f"{API}/sandboxes", headers=student_headers, json={"scenario_id": ctf["id"]}
    )
    assert response.status_code == 202, response.text
    from uuid import UUID

    async with AsyncSessionLocal() as db:
        sid = UUID(response.json()["id"])
        sandbox = await db.get(Sandbox, sid)
        assert sandbox is not None
        db.add_all(
            [
                Award(
                    sandbox_id=sid,
                    challenge_id=UUID(challenge["id"]),
                    user_id=UUID(student_id),
                    points=challenge["points"],
                    source=AwardSource.FLAG,
                )
                for challenge in ctf["challenges"]
            ]
        )
        await db.commit()
    personal = (await client.get(path, headers=student_headers)).json()
    ctf_progress = personal["labs"][1]
    assert ctf_progress["started"]
    assert ctf_progress["solved"] == ctf_progress["total"] == len(ctf["challenges"])
    staff = (await client.get(path, headers=instructor_headers)).json()
    assert staff["roster"][0]["complete"] == 1


async def test_training_requires_a_roster_and_prevents_duplicates(client, instructor_headers):
    base = f"{API}/trainings"
    created = await client.post(base, headers=instructor_headers, json={"title": "Empty draft"})
    assert created.status_code == 201, created.text
    assert (
        await client.post(f"{base}/{created.json()['id']}/publish", headers=instructor_headers)
    ).status_code == 422
    sid = "3e9eef0c-d5f8-41c1-92c0-1dcf08d18305"
    response = await client.post(
        base,
        headers=instructor_headers,
        json={"title": "Duplicate", "labs": [{"scenario_id": sid, "mode": "ctf"}] * 2},
    )
    assert response.status_code == 422
