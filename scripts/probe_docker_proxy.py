"""Kiểm thử quyền của API qua docker-socket-proxy (C7, docs/08 §6).

Chạy trong container api, nơi API thật gọi Docker qua `DOCKER_HOST=tcp://docker-proxy:2375`:

    docker compose exec -T -e PROBE_TARGET=cr-abc123-h1 api python - < scripts/probe_docker_proxy.py

`PROBE_TARGET` là một container sandbox đang chạy (tên dạng `cr-<sid6>-<node>`). Các thao tác
ghi chỉ dùng biến thể vô hại: tạo container nhưng không start, gửi SIGWINCH, xóa container không
tồn tại. Nếu proxy lỡ cho tạo container, script in ID để xóa từ host.
"""

from __future__ import annotations

import os

import docker

api = docker.APIClient(base_url=os.environ.get("DOCKER_HOST", "tcp://docker-proxy:2375"))
TARGET = os.environ["PROBE_TARGET"]
PLATFORM = "cyberrange-postgres-1"
rows: list[tuple[str, str, str, str]] = []
created: str | None = None


def raw(method: str, path: str, **kwargs) -> int:
    """Gọi thẳng Docker Engine API qua proxy, trả về HTTP status."""
    return api.request(method, api._url(path), **kwargs).status_code


def record(method_path: str, expected: str, status: int) -> None:
    actual = "chặn" if status == 403 else "cho phép"
    rows.append(
        (method_path, expected, f"{actual} ({status})", "OK" if actual == expected else "SAI")
    )


try:
    # ---- cần cho readiness và terminal ------------------------------------------ #
    record("GET /_ping", "cho phép", raw("GET", "/_ping"))
    record("GET /version", "cho phép", raw("GET", "/version"))
    r = api.request(
        "POST",
        api._url("/containers/{0}/exec", TARGET),
        json={"Cmd": ["true"], "AttachStdin": False, "Tty": False},
    )
    record("POST /containers/<sandbox>/exec", "cho phép", r.status_code)
    if r.status_code == 201:
        eid = r.json()["Id"]
        record(
            "POST /exec/<id>/start",
            "cho phép",
            raw("POST", f"/exec/{eid}/start", json={"Detach": True}),
        )
        record("GET /exec/<id>/json", "cho phép", raw("GET", f"/exec/{eid}/json"))
        record(
            "POST /exec/<id>/resize",
            "cho phép",
            raw("POST", f"/exec/{eid}/resize", params={"h": 24, "w": 80}),
        )

    # ---- ngoài phạm vi: phải bị chặn --------------------------------------------- #
    record("GET /info", "chặn", raw("GET", "/info"))
    record("GET /containers/json", "chặn", raw("GET", "/containers/json"))
    record("HEAD /containers/json", "chặn", raw("HEAD", "/containers/json"))
    record("GET /containers/<sandbox>/json", "chặn", raw("GET", f"/containers/{TARGET}/json"))
    record("GET /images/json", "chặn", raw("GET", "/images/json"))
    record("GET /networks", "chặn", raw("GET", "/networks"))
    record("GET /volumes", "chặn", raw("GET", "/volumes"))
    record("GET /events", "chặn", raw("GET", "/events", params={"until": "1"}))
    record(
        "POST /containers/<platform>/exec",
        "chặn",
        raw("POST", f"/containers/{PLATFORM}/exec", json={"Cmd": ["id"]}),
    )
    r = api.request(
        "POST",
        api._url("/containers/create"),
        json={
            "Image": "alpine:3.20",
            "Cmd": ["true"],
            "HostConfig": {"Privileged": True, "Binds": ["/:/host"]},
        },
    )
    record("POST /containers/create (privileged, mount /)", "chặn", r.status_code)
    created = r.json().get("Id") if r.status_code == 201 else None
    record(
        "POST /containers/<sandbox>/kill",
        "chặn",
        raw("POST", f"/containers/{TARGET}/kill", params={"signal": "SIGWINCH"}),
    )
    record("POST /containers/<sandbox>/start", "chặn", raw("POST", f"/containers/{TARGET}/start"))
    record(
        "DELETE /containers/<không tồn tại>",
        "chặn",
        raw("DELETE", "/containers/cr-000000-khongco"),
    )
    record(
        "POST /containers/<sandbox>/exec qua %2F",
        "chặn",
        raw("POST", f"/containers/{TARGET}%2F..%2F{PLATFORM}/exec", json={"Cmd": ["id"]}),
    )
    # Gọi thẳng base_url để tránh api._url chuẩn hóa mất /../ và /v..
    record(
        "POST /v1.45/containers/<sandbox>/../../containers/json",
        "chặn",
        api.request(
            "POST", f"{api.base_url}/v1.45/containers/{TARGET}/../../containers/json"
        ).status_code,
    )
    record(
        "POST /v../containers/<sandbox>/exec",
        "chặn",
        api.request(
            "POST", f"{api.base_url}/v../containers/{TARGET}/exec", json={"Cmd": ["id"]}
        ).status_code,
    )
finally:
    api.close()

w = max(len(x[0]) for x in rows)
print(f"{'method path'.ljust(w)} | mong đợi | thực tế         | kết quả")
for mp, exp, act, ok in rows:
    print(f"{mp.ljust(w)} | {exp.ljust(8)} | {act.ljust(15)} | {ok}")
failed = sum(x[3] == "SAI" for x in rows)
print("SỐ DÒNG SAI:", failed)
print("CREATED_ID:", created or "-")
raise SystemExit(1 if failed else 0)
