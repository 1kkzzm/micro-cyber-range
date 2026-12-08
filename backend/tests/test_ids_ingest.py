import json
from types import SimpleNamespace
from unittest.mock import patch

import fakeredis
from sqlalchemy import func, select

from app.db.session import sync_session
from app.models import IdsAlert, Sandbox, SandboxStatus, Scenario, User
from app.services.ids_service import CURSOR_TTL_SECONDS, ingest_node


def test_ids_cursor_resumes_complete_lines_and_expires_without_duplicate_alerts(fake_redis):
    with sync_session() as db:
        owner = User(username="ids-reader", email="ids@example.org", password_hash="unused")
        scenario = Scenario(slug="ids-ingest", title="IDS ingest", topology_yaml="{}")
        db.add_all((owner, scenario))
        db.flush()
        sandbox = Sandbox(scenario_id=scenario.id, owner_id=owner.id, status=SandboxStatus.RUNNING)
        db.add(sandbox)
        db.flush()
        sandbox_id = sandbox.id

    def record(timestamp):
        return (
            json.dumps(
                {
                    "event_type": "alert",
                    "timestamp": timestamp,
                    "alert": {"signature": "Lab ICMP", "signature_id": 9000010, "severity": 3},
                    "src_ip": "192.0.2.1",
                    "dest_ip": "192.0.2.2",
                    "proto": "ICMP",
                }
            ).encode()
            + b"\n"
        )

    first = record("2026-01-01T00:00:00+00:00")
    second = record("2026-01-01T00:00:01+00:00")
    eve = first + second[:-1]

    def sensor_exec(args, *, stream=False):
        if args[0] == "stat":
            return SimpleNamespace(exit_code=0, output=f"123 {len(eve)}".encode())
        assert stream and args[0] == "tail"
        return SimpleNamespace(output=(chunk for chunk in (eve[int(args[2]) - 1 :],)))

    sensor = SimpleNamespace(id="sensor", exec_run=sensor_exec)
    cache = fakeredis.FakeRedis(server=fake_redis)
    key = "ids:offset:sensor"
    with patch("app.services.ids_service.publish_sync") as publish:
        assert ingest_node(sensor, sandbox_id, cache) == 1
        assert cache.get(key) == f"123:{len(first)}".encode()
        assert 0 < cache.ttl(key) <= CURSOR_TTL_SECONDS

        eve += b"\n"
        assert ingest_node(sensor, sandbox_id, cache) == 1
        assert cache.get(key) == f"123:{len(first) + len(second)}".encode()

        cache.delete(key)
        assert ingest_node(sensor, sandbox_id, cache) == 0
        assert publish.call_count == 2
        assert all(call.args[0] == f"sandbox:{sandbox_id}" for call in publish.call_args_list)

    with sync_session() as db:
        assert (
            db.scalar(
                select(func.count()).select_from(IdsAlert).where(IdsAlert.sandbox_id == sandbox_id)
            )
            == 2
        )
