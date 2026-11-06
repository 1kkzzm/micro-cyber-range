from pathlib import Path

from httpx import AsyncClient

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


async def test_stub_returns_501(client: AsyncClient, instructor_headers):
    """Endpoint chưa làm trả 501 + chỉ rõ owner. Xóa test này khi đã hiện thực."""
    r = await client.get("/api/v1/scenarios", headers=instructor_headers)
    assert r.status_code == 501
    assert "TODO(LAB)" in r.json()["detail"]
