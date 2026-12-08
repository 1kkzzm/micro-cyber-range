import asyncio
import base64
import codecs
from pathlib import Path
from unittest.mock import AsyncMock

from app.core.config import settings
from app.services import event_bus, tcp_challenge

API = "/api/v1"
CTF = Path(__file__).resolve().parents[2] / "topologies/scenario-03-ctf-fundamentals/topology.yaml"


async def test_standalone_delivery_and_scoring(
    client, admin_headers, instructor_headers, student_headers, monkeypatch
):
    monkeypatch.setattr(event_bus.get_async_redis(), "eval", AsyncMock(return_value=1))
    created = await client.post(
        f"{API}/scenarios",
        json={"is_published": True, "topology_yaml": CTF.read_text(encoding="utf-8")},
        headers=instructor_headers,
    )
    assert created.status_code == 201, created.text
    assert "nodes: []" in created.json()["topology_yaml"]
    scenario = created.json()["id"]
    root = f"{API}/learning/labs/{scenario}"
    file_url = f"{root}/challenges/dispatch/file"
    assert (await client.get(file_url, headers=student_headers)).status_code == 404
    student = (await client.get(f"{API}/auth/me", headers=student_headers)).json()["id"]
    assigned = await client.post(
        f"{API}/assignments",
        headers=instructor_headers,
        json={"scenario_id": scenario, "student_ids": [student]},
    )
    assert assigned.status_code == 201

    entry = (await client.get(root, headers=student_headers)).json()
    assert entry["mode"] == "files" and len(entry["standalone"]) == 8
    assert all(item["mode"] == "file" for item in entry["standalone"].values())
    launch = await client.post(
        f"{API}/sandboxes", headers=student_headers, json={"scenario_id": scenario}
    )
    assert launch.status_code == 409
    assert (
        await client.get(f"{root}/challenges/hidden/file", headers=student_headers)
    ).status_code == 404

    attachment = await client.get(file_url, headers=student_headers)
    assert attachment.status_code == 200
    assert attachment.headers["cache-control"] == "no-store"
    assert attachment.headers["content-disposition"].endswith("ctf-dispatch.b64")
    flag = base64.b64decode(attachment.content).decode()
    assert attachment.content != (await client.get(file_url, headers=admin_headers)).content

    async def submit(key, flag, url=root):
        response = await client.post(
            f"{url}/challenges/{key}/submissions", headers=student_headers, json={"flag": flag}
        )
        assert response.status_code == 200, response.text
        return response.json()

    assert not (await submit("dispatch", "wrong"))["correct"]
    assert (await submit("dispatch", flag))["points_awarded"] == 50
    assert (await submit("dispatch", flag))["already_solved"]
    token_file = await client.get(f"{root}/challenges/reversed/file", headers=student_headers)
    assert token_file.status_code == 200
    token_flag = codecs.decode(token_file.text[::-1], "rot_13")
    assert (await submit("reversed", token_flag))["total_score"] == 175

    tcp = CTF.parent.parent / "ctf-tcp-line-protocol/topology.yaml"
    created = await client.post(
        f"{API}/scenarios",
        json={"is_published": True, "topology_yaml": tcp.read_text(encoding="utf-8")},
        headers=instructor_headers,
    )
    assert created.status_code == 201, created.text
    tcp_scenario = created.json()["id"]
    tcp_root = f"{API}/learning/labs/{tcp_scenario}"
    assert (
        await client.post(
            f"{API}/assignments",
            headers=instructor_headers,
            json={"scenario_id": tcp_scenario, "student_ids": [student]},
        )
    ).status_code == 201
    path = (await client.get(f"{API}/learning/path", headers=student_headers)).json()
    assert {lab["mode"]: len(lab["challenges"]) for topic in path for lab in topic["labs"]} == {
        "files": 8,
        "instance": 1,
    }

    monkeypatch.setattr(settings, "ctf_tcp_port", 10000)
    instance = await client.post(
        f"{tcp_root}/challenges/tcp-frame/instance", headers=student_headers
    )
    assert instance.status_code == 201, instance.text
    async with await asyncio.start_server(
        tcp_challenge.handle_connection, "127.0.0.1", 0
    ) as server:
        port = server.sockets[0].getsockname()[1]
        async with asyncio.timeout(5):
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            try:
                assert b"instance code" in await reader.readline()
                writer.write(instance.json()["code"].encode() + b"\n")
                await writer.drain()
                token = (await reader.readline()).split()[-1]
                writer.write(token[::-1] + b"\n")
                await writer.drain()
                received = (await reader.readline()).decode().strip()
            finally:
                writer.close()
                await writer.wait_closed()
    assert (await submit("tcp-frame", received, tcp_root))["total_score"] == 50
    detail = (await client.get(root, headers=student_headers)).json()
    assert detail["action"] == "start" and detail["sandbox_id"] is None
    assert all(detail["standalone"][key]["solved"] for key in ("dispatch", "reversed"))
    scoreboard = await client.get(
        f"{API}/scoreboard?scenario_id={scenario}", headers=student_headers
    )
    assert scoreboard.json()["entries"][0]["score"] == 175
