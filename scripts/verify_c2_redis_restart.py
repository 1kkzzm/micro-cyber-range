#!/usr/bin/env python3
"""Nghiệm thu C2 trên PostgreSQL và Redis thật trong một Compose project tạm."""

import argparse
import http.client
import json
import os
import secrets
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from http.cookies import SimpleCookie
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
INITIAL_REV = "88abdcbb04ca"
FIX_REV = "c2d4e6f80123"


def run(command, *, env, timeout=120):
    result = subprocess.run(
        command, cwd=ROOT, env=env, text=True, capture_output=True, timeout=timeout, check=False
    )
    if result.returncode:
        # Không in stdout/stderr của config vì có secret.
        raise RuntimeError(f"Docker Compose thất bại ({result.returncode}): {' '.join(command)}")
    return result.stdout.strip()


def require(condition, label):
    if not condition:
        raise RuntimeError(f"FAIL {label}")
    print(f"PASS {label}", flush=True)


def verify(compose, password, contract):
    def query(sql):
        return compose(
            "exec",
            "-T",
            "postgres",
            "psql",
            "-U",
            "cyberrange",
            "-d",
            "cyberrange",
            "-v",
            "ON_ERROR_STOP=1",
            "-At",
            "-c",
            sql,
        )

    def redis(*args):
        return compose("exec", "-T", "redis", "redis-cli", *args)

    compose("build", "api", timeout=900)
    compose("up", "-d", "--wait", "--wait-timeout", "90", "postgres", "redis", "docker-proxy")
    compose("run", "--rm", "--no-deps", "-T", "api", "alembic", "upgrade", INITIAL_REV)
    require(query("SELECT version_num FROM alembic_version") == INITIAL_REV, "schema ban đầu")
    compose(
        "run",
        "--rm",
        "--no-deps",
        "-T",
        "api",
        "python",
        "-c",
        "import asyncio; from app.main import bootstrap_admin; asyncio.run(bootstrap_admin())",
    )
    admin_before = query("SELECT id FROM users WHERE username = 'admin'")
    require(bool(admin_before), "tạo user thử trước migration")

    def migrate(*args):
        return compose("run", "--rm", "--no-deps", "-T", "api", "alembic", *args)

    migrate("upgrade", FIX_REV)
    require(query("SELECT version_num FROM alembic_version") == FIX_REV, f"revision {FIX_REV}")
    require(query("SELECT id FROM users WHERE username = 'admin'") == admin_before, "giữ user cũ")
    require(
        query(
            "SELECT indexname FROM pg_indexes WHERE tablename = 'used_refresh_tokens' "
            "ORDER BY indexname"
        ).splitlines()
        == ["ix_used_refresh_tokens_expires_at", "pk_used_refresh_tokens"],
        "bảng thu hồi có khóa chính và index hạn dùng",
    )
    migrate("downgrade", INITIAL_REV)
    require(
        query("SELECT version_num FROM alembic_version") == INITIAL_REV
        and query("SELECT to_regclass('used_refresh_tokens') IS NULL") == "t"
        and query("SELECT id FROM users WHERE username = 'admin'") == admin_before,
        "downgrade C2 trên DB thử: bỏ bảng thu hồi và giữ user",
    )
    migrate("upgrade", FIX_REV)
    query(
        "INSERT INTO used_refresh_tokens (jti_hash, expires_at) "
        "VALUES (repeat('0', 64), now() + interval '1 day')"
    )
    heads = migrate("heads").splitlines()
    require(len(heads) == 1 and heads[0].endswith(" (head)"), "Alembic có đúng một head")
    head = heads[0].split()[0]
    migrate("upgrade", "head")
    require(
        query("SELECT version_num FROM alembic_version") == head, f"Alembic head hiện hành: {head}"
    )
    require(query("SELECT id FROM users WHERE username = 'admin'") == admin_before, "head giữ user")
    require(
        query("SELECT count(*) FROM used_refresh_tokens WHERE jti_hash = repeat('0', 64)") == "1",
        "head giữ dấu vết thu hồi đã có ở revision C2",
    )
    migrate("check")
    require(True, "Alembic: schema PostgreSQL khớp metadata")
    query("DELETE FROM used_refresh_tokens WHERE jti_hash = repeat('0', 64)")
    compose("up", "-d", "--wait", "--wait-timeout", "90", "api")
    port = int(compose("port", "api", "8000").rsplit(":", 1)[1])
    print(f"API loopback port: {port}", flush=True)

    def request(path, *, token=None, access=None, body=None, post=False):
        headers = {}
        if token:
            headers["Cookie"] = f"cr_refresh={token}"
        if access:
            headers["Authorization"] = f"Bearer {access}"
        if body is not None:
            body = json.dumps(body)
            headers["Content-Type"] = "application/json"
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=8)
        try:
            connection.request("POST" if post else "GET", f"/api/v1/{path}", body, headers)
            response = connection.getresponse()
            cookies = SimpleCookie(response.getheader("Set-Cookie", ""))
            data = response.read()
            is_json = response.getheader("Content-Type", "").startswith("application/json")
            return response.status, cookies, json.loads(data) if data and is_json else None
        finally:
            connection.close()

    def ready():
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            try:
                if request("health/ready")[0] == 200:
                    return True
            except (OSError, http.client.HTTPException):
                pass  # API có thể đang khởi động lại.
            time.sleep(1)
        return False

    def issued_token(cookies, data):
        if contract == "cookie":
            require("refresh_token" not in data, "refresh token chỉ đi qua cookie")
            return cookies["cr_refresh"].value
        require("cr_refresh" not in cookies, "hợp đồng C2 dùng JSON")
        return data["refresh_token"]

    def login():
        code, cookies, data = request(
            "auth/login", body={"username": "admin", "password": password}, post=True
        )
        if code != 200:
            raise RuntimeError(f"Login tài khoản thử thất bại: HTTP {code}")
        return issued_token(cookies, data), data["access_token"]

    def refresh(token):
        if contract == "json":
            return request("auth/refresh", body={"refresh_token": token}, post=True)
        return request("auth/refresh", token=token, post=True)

    require(ready(), "readiness 200 trước khi thử")
    r1, access = login()
    code, cookies, data = refresh(r1)
    require(code == 200, "rotate R1 thành R2")
    r2 = issued_token(cookies, data)
    logged_out = None
    if contract == "cookie":
        logged_out, _ = login()
        require(request("auth/logout", token=logged_out, post=True)[0] == 204, "logout phiên khác")
    used_before = query("SELECT count(*) FROM used_refresh_tokens")
    require(used_before == ("2" if logged_out else "1"), "dấu vết đã commit")

    marker = f"c2-verify:{secrets.token_hex(8)}"
    require(redis("SET", marker, "1") == "OK", "tạo sentinel tạm trong Redis")
    redis_before = redis("INFO", "server").splitlines()
    run_id_before = next(line for line in redis_before if line.startswith("run_id:"))
    compose("restart", "redis")
    require(ready(), "readiness 200 sau Redis restart")
    redis_after = redis("INFO", "server").splitlines()
    run_id_after = next(line for line in redis_after if line.startswith("run_id:"))
    require(
        run_id_before != run_id_after and redis("EXISTS", marker) == "0", "Redis mất dữ liệu tạm"
    )
    require(
        query("SELECT count(*) FROM used_refresh_tokens") == used_before, "PostgreSQL giữ dấu vết"
    )
    require(refresh(r1)[0] == 401, "R1 bị từ chối sau restart")
    if logged_out:
        require(refresh(logged_out)[0] == 401, "token logout bị từ chối sau restart")
    with ThreadPoolExecutor(max_workers=3) as pool:
        codes = sorted(item[0] for item in pool.map(refresh, [r2, r2, r2]))
    require(codes == [200, 401, 401], f"refresh R2 đồng thời: {codes}")

    compose("stop", "redis")
    code, _, state = request("health/ready")
    require(code == 503 and state["redis"] == "error" and state["db"] == "ok", "Redis dừng: 503")
    outage_token, _ = login()
    require(refresh(outage_token)[0] == 200, "refresh vẫn 200 khi Redis dừng")
    compose("start", "redis")
    require(ready(), "readiness hồi phục")
    compose("restart", "postgres")
    require(ready(), "readiness sau restart PostgreSQL")
    compose("restart", "api")
    # Docker có thể cấp cổng loopback tạm mới khi container được khởi động lại.
    port = int(compose("port", "api", "8000").rsplit(":", 1)[1])
    print(f"API loopback port sau restart: {port}", flush=True)
    require(ready(), "readiness sau restart API")
    require(refresh(r1)[0] == 401, "R1 vẫn bị từ chối sau restart PostgreSQL/API")

    bad_password = secrets.token_hex(24)
    code, _, _ = request(
        "auth/login", body={"username": "admin", "password": bad_password}, post=True
    )
    require(code == 401, "login sai trả 401")
    code, _, audit = request("admin/audit", access=access)
    require(
        code == 200
        and {"auth.login", "auth.login_failed"} <= {row["action"] for row in audit}
        and all(value not in json.dumps(audit) for value in (password, bad_password, r1, r2)),
        "audit có hai loại login và không chứa password/token thử",
    )
    print(
        "PostgreSQL:",
        query("SHOW server_version"),
        "| Redis:",
        next(line.split(":", 1)[1] for line in redis_after if line.startswith("redis_version:")),
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", choices=("json", "cookie"), default="cookie")
    args = parser.parse_args()
    project = f"mcr-c2-{secrets.token_hex(5)}"
    password = secrets.token_hex(24)
    env = {
        **os.environ,
        "POSTGRES_PASSWORD": secrets.token_hex(24),
        "CR_ENV": "prod",
        "CR_JWT_SECRET": secrets.token_hex(32),
        "CR_FLAG_SECRET": secrets.token_hex(32),
        "CR_BOOTSTRAP_ADMIN_PASSWORD": password,
    }
    base = ["docker", "compose", "-p", project]
    spec = json.loads(
        run([*base, "-f", "docker-compose.yml", "config", "--format", "json"], env=env)
    )
    services = spec["services"]
    spec["services"] = {
        name: services[name] for name in ("api", "postgres", "redis", "docker-proxy")
    }
    for service in spec["services"].values():
        service.pop("ports", None)
    services["api"]["ports"] = [{"host_ip": "127.0.0.1", "target": 8000}]
    del services["api"]["image"]  # Compose tạo image theo project và dọn bằng --rmi local.
    # Bảo đảm tên Compose resources thuộc đúng project tạm.
    spec["volumes"] = {
        name: {**volume, "name": f"{project}_{name}"} for name, volume in spec["volumes"].items()
    }
    spec["networks"] = {
        name: {**network, "name": f"{project}_{name}"}
        for name, network in spec["networks"].items()
        if any(name in service.get("networks", {}) for service in spec["services"].values())
    }
    with TemporaryDirectory(prefix="mcr-c2-") as directory:
        config = Path(directory) / "compose.json"
        config.write_text(json.dumps(spec), encoding="utf-8")

        def compose(*args, timeout=120):
            return run([*base, "-f", str(config), *args], env=env, timeout=timeout)

        print(f"Compose project: {project}", flush=True)
        try:
            verify(compose, password, args.contract)
        except BaseException:
            try:
                compose("down", "--volumes", "--remove-orphans", "--rmi", "local")
            except (RuntimeError, subprocess.TimeoutExpired) as exc:
                print(f"Cần kiểm tra cleanup của {project}: {exc}", flush=True)
            raise
        else:
            compose("down", "--volumes", "--remove-orphans", "--rmi", "local")


if __name__ == "__main__":
    main()
