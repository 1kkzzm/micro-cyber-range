import uuid
from pathlib import Path
from unittest.mock import AsyncMock

from sqlalchemy import select

from app.db.session import sync_session
from app.models import Challenge
from app.services import event_bus, flag_service

API = "/api/v1"
ROOT = Path(__file__).resolve().parents[2] / "topologies"
SCENARIOS = {
    "ctf-modern-crypto": {
        "rsa-common-modulus": "rsa_common_modulus.txt",
        "stream-nonce-reuse": "stream_cipher.txt",
    },
    "ctf-modern-reverse": {"license-vm": "license_check.py"},
    "ctf-modern-forensics": {"nginx-forensics": "access.log.gz"},
}


async def test_split_advanced_challenges_are_published_and_scored(
    client, instructor_headers, student_headers, monkeypatch
):
    monkeypatch.setattr(event_bus.get_async_redis(), "eval", AsyncMock(return_value=1))
    student = (await client.get(f"{API}/auth/me", headers=student_headers)).json()["id"]
    created: dict[str, str] = {}
    for folder, expected in SCENARIOS.items():
        response = await client.post(
            f"{API}/scenarios",
            json={
                "is_published": True,
                "topology_yaml": (ROOT / folder / "topology.yaml").read_text(encoding="utf-8"),
            },
            headers=instructor_headers,
        )
        assert response.status_code == 201, response.text
        scenario = response.json()["id"]
        created[folder] = scenario
        assigned = await client.post(
            f"{API}/assignments",
            headers=instructor_headers,
            json={"scenario_id": scenario, "student_ids": [student]},
        )
        assert assigned.status_code == 201
        entry = (
            await client.get(f"{API}/learning/labs/{scenario}", headers=student_headers)
        ).json()
        assert entry["mode"] == "files" and entry["sandbox_id"] is None
        assert set(entry["standalone"]) == set(expected)
        for key, filename in expected.items():
            file = await client.get(
                f"{API}/learning/labs/{scenario}/challenges/{key}/file",
                headers=student_headers,
            )
            assert file.status_code == 200, file.text
            assert file.content
            assert file.headers["content-disposition"].endswith(filename)

    crypto = created["ctf-modern-crypto"]
    root = f"{API}/learning/labs/{crypto}"
    with sync_session() as db:
        challenge = db.scalar(
            select(Challenge).where(
                Challenge.scenario_id == uuid.UUID(crypto),
                Challenge.key == "rsa-common-modulus",
            )
        )
        flag = flag_service.standalone_flag(student, challenge.id)
    submit = await client.post(
        f"{root}/challenges/rsa-common-modulus/submissions",
        headers=student_headers,
        json={"flag": flag},
    )
    assert submit.status_code == 200, submit.text
    body = submit.json()
    assert body["correct"] and body["points_awarded"] == 300 and body["total_score"] == 300
    again = await client.post(
        f"{root}/challenges/rsa-common-modulus/submissions",
        headers=student_headers,
        json={"flag": flag},
    )
    assert again.json()["already_solved"] is True
