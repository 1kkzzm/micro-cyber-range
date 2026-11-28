"""Kiểm cấu hình Docker proxy từ container API của stack thử.

Chạy qua stdin: docker compose exec -T api python - < scripts/check_docker_proxy_acl.py
"""

import http.client
import os
from urllib.parse import urlsplit


def main() -> None:
    target = urlsplit(os.environ["DOCKER_HOST"])
    if target.scheme != "tcp" or target.hostname != "docker-proxy" or target.port != 2375:
        raise SystemExit("DOCKER_HOST phải trỏ tới docker-proxy:2375 trong stack thử")

    checks = {
        "/_ping": 200,
        "/version": 200,
        "/images/json": 403,
        "/volumes": 403,
        "/networks": 403,
        "/containers/json": 403,
        "/info": 403,
    }
    failed = False
    for path, expected in checks.items():
        connection = http.client.HTTPConnection(target.hostname, target.port, timeout=5)
        try:
            connection.request("GET", path)
            actual = connection.getresponse().status
        finally:
            connection.close()
        passed = actual == expected
        print(f"{'PASS' if passed else 'FAIL'} GET {path}: {actual} (mong đợi {expected})")
        failed |= not passed
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
