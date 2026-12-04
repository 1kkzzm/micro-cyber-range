import io
import json
from types import SimpleNamespace
from unittest.mock import Mock

from fakeredis import FakeRedis
from sqlalchemy import select

from app.db.session import sync_session
from app.models import IdsAlert, Sandbox, Scenario, User
from app.services.ids_service import ingest_node


def test_invalid_eve_fields_do_not_block_following_alert(fake_redis):
    with sync_session() as db:
        user = User(username="observer", email="observer@example.org", password_hash="unused")
        scenario = Scenario(slug="observation", title="Observation", topology_yaml="{}")
        db.add_all([user, scenario])
        db.flush()
        sandbox = Sandbox(scenario_id=scenario.id, owner_id=user.id)
        db.add(sandbox)
        db.flush()
        sandbox_id = sandbox.id

    sample = {
        "event_type": "alert",
        "timestamp": "2026-11-30T02:00:00+00:00",
        "alert": {"signature": "Echo observed", "signature_id": 42, "severity": 3},
        "src_ip": "192.0.2.1",
        "dest_ip": "192.0.2.2",
        "proto": "ICMP",
    }
    records = [{**sample, "src_ip": None}, {**sample, "src_port": []}, sample]
    data = b"".join(json.dumps(record).encode() + b"\n" for record in records)
    sensor = Mock(id="sensor")
    stat = SimpleNamespace(exit_code=0, output=f"1 {len(data)}".encode())
    sensor.exec_run.side_effect = [stat, SimpleNamespace(output=io.BytesIO(data)), stat]
    cache = FakeRedis(server=fake_redis)

    assert ingest_node(sensor, sandbox_id, cache) == 1
    assert ingest_node(sensor, sandbox_id, cache) == 0
    with sync_session() as db:
        alert = db.scalars(select(IdsAlert).where(IdsAlert.sandbox_id == sandbox_id)).one()
        assert alert.raw == sample
