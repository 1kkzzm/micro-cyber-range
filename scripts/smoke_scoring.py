"""Run inside the dedicated scoring API container; each run creates its own fixture."""

import io
import json
import os
import secrets
import uuid
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from redis import Redis
from sqlalchemy import func, select

from app.core.config import settings
from app.core.security import hash_password
from app.db.session import sync_session
from app.models import (
    AuditLog,
    Award,
    Challenge,
    ChallengeType,
    Sandbox,
    Scenario,
    Submission,
    User,
)
from app.services.flag_service import generate_flag
from app.services.ids_service import ingest_node


def request(path, token=None, body=None, status=200):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = Request(
        "http://localhost:8000/api/v1" + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers=headers,
    )
    try:
        response = urlopen(req, timeout=10)  # noqa: S310 - fixed loopback API
    except HTTPError as exc:
        response = exc
    with response:
        assert response.status == status, (path, response.status, status)
        return json.load(response)


def verify_alerts(sandbox_id, token, other_id):
    sample = {
        "timestamp": "2026-11-29T12:00:00+00:00",
        "event_type": "alert",
        "src_ip": "192.0.2.1",
        "dest_ip": "192.0.2.2",
        "proto": "TCP",
        "alert": {"signature": "Fixture HTTP", "signature_id": 9900001, "severity": 3},
    }
    data = b'bad-json\n{"event_type":"flow"}\n' + json.dumps(sample).encode() + b"\n"

    # Syntactically valid EVE, but its integer exceeds the PostgreSQL column range.
    invalid = {**sample, "alert": {**sample["alert"], "severity": 2**45}}
    data = json.dumps(invalid).encode() + b"\n" + data

    class FixtureSensor:
        id = str(sandbox_id)

        def exec_run(self, argv, stream=False):
            if argv[0] == "stat":
                return SimpleNamespace(exit_code=0, output=f"1 {len(data)}".encode())
            return SimpleNamespace(output=io.BytesIO(data))

    with Redis.from_url(settings.redis_url) as cache:
        sensor = FixtureSensor()
        assert ingest_node(sensor, sandbox_id, cache) == 1
        assert ingest_node(sensor, sandbox_id, cache) == 0
        cache.delete(f"ids:offset:{sensor.id}")
        assert ingest_node(sensor, sandbox_id, cache) == 0
    page = request(f"/sandboxes/{sandbox_id}/alerts?limit=1", token)
    assert page["total"] == 1 and page["items"][0]["signature_id"] == 9900001
    request(f"/sandboxes/{other_id}/alerts", token, status=403)
    print("PASS: EVE fixture ingestion, replay, pagination and alert access control")


def main():
    if os.environ.get("SCORING_FIXTURE") != "1":
        raise SystemExit("Use the API service in docker-compose.scoring.yml")
    tag = uuid.uuid4().hex[:12]
    password = os.environ.get("SCORING_DEMO_PASSWORD") or secrets.token_urlsafe(24)
    with sync_session() as db:
        users = [
            User(
                username=f"d-{tag}-{i}",
                email=f"d-{tag}-{i}@example.org",
                password_hash=hash_password(password),
            )
            for i in range(2)
        ]
        scenario = Scenario(slug=f"score-{tag}", title="Scoring demo", topology_yaml="{}")
        db.add_all([scenario, *users])
        db.flush()
        labs = [Sandbox(owner_id=user.id, scenario_id=scenario.id) for user in users]
        db.add_all(
            [
                *labs,
                Challenge(
                    key="demo",
                    title="Demo",
                    type=ChallengeType.FLAG,
                    points=50,
                    scenario_id=scenario.id,
                ),
            ]
        )
        db.flush()
    token = request("/auth/login", body={"username": users[0].username, "password": password})[
        "access_token"
    ]
    path = f"/sandboxes/{labs[0].id}"
    query = f"/scoreboard?scenario_id={scenario.id}"
    assert not request(path + "/challenges", token)[0]["solved"]
    request(f"/sandboxes/{labs[1].id}/challenges", token, status=403)

    def submit(value, status=200):
        return request(
            path + "/submissions", token, {"challenge_key": "demo", "flag": value}, status
        )

    assert not submit(generate_flag(str(labs[1].id), "demo"))["correct"]
    flag = generate_flag(str(labs[0].id), "demo")
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(submit, [flag, flag]))
    assert sorted(r["points_awarded"] for r in results) == [0, 50]
    assert sum(r["already_solved"] for r in results) == 1
    assert request(path + "/challenges", token)[0]["solved"]
    (entry,) = request(query, token)["entries"]
    assert (entry["score"], entry["solved"], entry["username"]) == (50, 1, users[0].username)
    for _ in range(7):
        assert not submit("incorrect")["correct"]
    submit(flag, 429)
    with sync_session() as db:
        for model, expected in ((Award, 1), (Submission, 10)):
            assert (
                db.scalar(
                    select(func.count()).select_from(model).where(model.sandbox_id == labs[0].id)
                )
                == expected
            )
        assert db.scalar(
            select(AuditLog.id).where(
                AuditLog.target_id == str(labs[0].id), AuditLog.action == "integrity.flag_shared"
            )
        )
    print(
        "PASS: login, owner access, cross-sandbox flag audit, concurrent submissions, leaderboard, rate limit"
    )
    verify_alerts(labs[0].id, token, labs[1].id)
    print(f"Student {users[0].username} | sandbox {labs[0].id} | scenario {scenario.id}")


if __name__ == "__main__":
    main()
