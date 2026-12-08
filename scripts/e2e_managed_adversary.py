#!/usr/bin/env python3
"""UAT quản lý: chiến dịch Adversary chạy qua API managed + chữ ký IDS tương ứng.

Kịch bản (mục 7 của bảng đối chiếu 10 bước, docs/09-testing-benchmarks.md):
  1. Instructor import và publish topology `scenario-10-adversary-campaign`.
  2. Giao bài cho một sinh viên; sinh viên tạo sandbox qua API managed.
  3. Instructor bấm **Run campaign** (POST /campaign/run) — worker chạy lần lượt
     nmap → hydra → hping3 trong node attacker, output phát qua WebSocket.
  4. Đọc `/alerts` tới khi thấy đủ SID 9000001 (recon), 9000002 (SSH brute force)
     và 9000003 (SYN flood). Ghi thời gian và bằng chứng ra JSON.
  5. Teardown sandbox (trừ khi `--keep`).

Chạy từ gốc repo, trên stack đã cài ở chế độ managed (linux-bridge + IDS):

    uv run python scripts/e2e_managed_adversary.py \
        --instructor teacher --instructor-password '...' \
        --student sv01 --student-password '...' \
        --output docs/report/data/managed-adversary-uat.json

Mật khẩu demo do `CR_SEED_DEMO=1 ./setup.sh ...` in một lần khi seed. Script chỉ
dùng thư viện chuẩn nên chạy được cả trên host và trong container API.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TOPOLOGY = ROOT / "topologies/scenario-10-adversary-campaign/topology.yaml"
EXPECTED_SIDS = {9000001: "recon", 9000002: "ssh-bruteforce", 9000003: "syn-flood"}
SLUG = "adversary-campaign"


def utcnow() -> str:
    return datetime.now(UTC).isoformat()


class Api:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")

    def request(
        self,
        method: str,
        path: str,
        *,
        token: str | None = None,
        body: dict | None = None,
        expect: int | tuple[int, ...] = 200,
        headers: dict[str, str] | None = None,
        with_headers: bool = False,
    ):
        request_headers = {"Accept": "application/json", **(headers or {})}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            request_headers["Content-Type"] = "application/json"
        if token:
            request_headers["Authorization"] = f"Bearer {token}"
        request = Request(  # noqa: S310 - operator-provided base URL
            self.base_url + path, data=data, headers=request_headers, method=method
        )
        try:
            response = urlopen(request, timeout=30)  # noqa: S310 - operator-provided base URL
        except HTTPError as exc:
            response = exc
        raw = response.read()
        status = response.status
        response_headers = dict(response.headers)
        response.close()
        wanted = (expect,) if isinstance(expect, int) else expect
        if status not in wanted:
            raise RuntimeError(
                f"{method} {path} -> HTTP {status}: {raw[:400].decode(errors='replace')}"
            )
        payload = json.loads(raw) if raw else None
        return (payload, response_headers) if with_headers else payload

    def login(self, username: str, password: str) -> str:
        return self.request(
            "POST", "/auth/login", body={"username": username, "password": password}
        )["access_token"]

    def me(self, token: str) -> dict:
        return self.request("GET", "/auth/me", token=token)


def wait_for(description: str, probe, timeout: float, interval: float = 1.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = probe()
        if result:
            return result
        time.sleep(interval)
    raise TimeoutError(f"Hết thời gian chờ {description}")


def publish_scenario(api: Api, instructor: str, topology_yaml: str) -> dict:
    listed = api.request("GET", "/scenarios?" + urlencode({"limit": 100}), token=instructor)
    items = listed["items"] if isinstance(listed, dict) else listed
    existing = next((item for item in items if item["slug"] == SLUG), None)
    if existing is None:
        return api.request(
            "POST",
            "/scenarios",
            token=instructor,
            body={"topology_yaml": topology_yaml, "is_published": True},
            expect=201,
        )
    if not existing["is_published"]:
        current, response_headers = api.request(
            "GET", f"/scenarios/{existing['id']}", token=instructor, with_headers=True
        )
        etag = next(
            (value for key, value in response_headers.items() if key.lower() == "etag"), None
        )
        if etag is None:
            raise RuntimeError("GET scenario không trả ETag; không publish được scenario đã có")
        api.request(
            "PATCH",
            f"/scenarios/{current['id']}",
            token=instructor,
            body={"is_published": True},
            headers={"If-Match": etag},
            expect=200,
        )
        existing["is_published"] = True
    return existing


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-url",
        default=os.environ.get("CR_UAT_API", "http://127.0.0.1:8080/api/v1"),
        help="Gốc API (mặc định http://127.0.0.1:8080/api/v1)",
    )
    parser.add_argument("--instructor", default=os.environ.get("CR_UAT_INSTRUCTOR", "teacher"))
    parser.add_argument(
        "--instructor-password", default=os.environ.get("CR_UAT_INSTRUCTOR_PASSWORD", "")
    )
    parser.add_argument("--student", default=os.environ.get("CR_UAT_STUDENT", "sv01"))
    parser.add_argument("--student-password", default=os.environ.get("CR_UAT_STUDENT_PASSWORD", ""))
    parser.add_argument("--topology", type=Path, default=DEFAULT_TOPOLOGY)
    parser.add_argument("--timeout", type=float, default=600.0, help="Giây cho mỗi bước chờ")
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "docs/report/data/managed-adversary-uat.json",
        help="File JSON bằng chứng",
    )
    parser.add_argument("--keep", action="store_true", help="Không teardown sau khi chạy")
    args = parser.parse_args()
    if not args.instructor_password or not args.student_password:
        parser.error("Cần --instructor-password và --student-password (hoặc biến CR_UAT_*)")

    api = Api(args.base_url)
    topology_path = args.topology.resolve()
    started = time.monotonic()
    evidence: dict = {
        "recorded_at": utcnow(),
        "api_base_url": api.base_url,
        "scenario_source": topology_path.relative_to(ROOT).as_posix(),
        "expected_signature_ids": sorted(EXPECTED_SIDS),
        "pass": False,
    }
    sandbox_id: str | None = None

    try:
        instructor = api.login(args.instructor, args.instructor_password)
        student = api.login(args.student, args.student_password)
        student_id = api.me(student)["id"]

        scenario = publish_scenario(api, instructor, topology_path.read_text(encoding="utf-8"))
        evidence["scenario"] = {
            "id": scenario["id"],
            "slug": scenario["slug"],
            "version": scenario["version"],
        }
        api.request(
            "POST",
            "/assignments",
            token=instructor,
            body={"scenario_id": scenario["id"], "student_ids": [student_id]},
            expect=(200, 201),
        )

        provision_start = time.monotonic()
        sandbox = api.request(
            "POST", "/sandboxes", token=student, body={"scenario_id": scenario["id"]}, expect=202
        )
        sandbox_id = sandbox["id"]
        evidence["sandbox_id"] = sandbox_id
        lab = wait_for(
            "sandbox RUNNING",
            lambda: (
                (state := api.request("GET", f"/sandboxes/{sandbox_id}", token=instructor))[
                    "status"
                ]
                == "running"
                and state
            ),
            args.timeout,
            interval=0.5,
        )
        evidence["timings_seconds"] = {"provision": round(time.monotonic() - provision_start, 2)}
        evidence["runtime"] = {"status": lab["status"], "nodes": len(lab.get("nodes") or [])}

        campaign_start = time.monotonic()
        queued = api.request(
            "POST", f"/sandboxes/{sandbox_id}/campaign/run", token=instructor, expect=202
        )
        evidence["campaign_job_id"] = queued["job_id"]

        def campaign_done() -> list | None:
            rows = api.request("GET", f"/sandboxes/{sandbox_id}/attack-runs", token=instructor)
            if rows and all(row["status"] not in {"queued", "running"} for row in rows):
                return rows
            return None

        try:
            runs = wait_for("campaign completion", campaign_done, args.timeout)
        except TimeoutError as exc:
            evidence["campaign_error"] = str(exc)
            runs = api.request("GET", f"/sandboxes/{sandbox_id}/attack-runs", token=instructor)
        evidence["timings_seconds"]["campaign_total"] = round(time.monotonic() - campaign_start, 2)
        evidence["attacks"] = [
            {
                "key": row["attack_key"],
                "status": row["status"],
                "exit_code": row["exit_code"],
                "output_lines": len((row.get("output") or "").splitlines()),
            }
            for row in sorted(runs, key=lambda row: row["created_at"], reverse=True)
        ]

        seen: dict[int, dict] = {}

        def collect_alerts() -> bool:
            page = api.request(
                "GET",
                f"/sandboxes/{sandbox_id}/alerts?" + urlencode({"limit": 200}),
                token=instructor,
            )
            for alert in page["items"]:
                sid = alert["signature_id"]
                if sid in EXPECTED_SIDS and sid not in seen:
                    seen[sid] = {
                        "signature_id": sid,
                        "signature": alert["signature"],
                        "src_ip": alert["src_ip"],
                        "dest_ip": alert["dest_ip"],
                        "ts": alert["ts"],
                    }
            return len(seen) == len(EXPECTED_SIDS)

        try:
            wait_for("IDS signatures", collect_alerts, min(args.timeout, 120.0))
            signatures_ok = True
        except TimeoutError:
            signatures_ok = False
        evidence["timings_seconds"]["all_signatures"] = round(time.monotonic() - campaign_start, 2)
        evidence["alerts"] = [seen[sid] for sid in sorted(seen)]
        evidence["missing_signature_ids"] = sorted(set(EXPECTED_SIDS) - set(seen))

        attacks_finished = bool(evidence["attacks"]) and all(
            row["status"] in {"succeeded", "failed"} for row in evidence["attacks"]
        )
        evidence["pass"] = bool(
            attacks_finished
            and signatures_ok
            and all(alert["src_ip"] for alert in evidence["alerts"])
        )
    except (RuntimeError, TimeoutError) as exc:
        evidence["error"] = str(exc)
        evidence["pass"] = False
    finally:
        if sandbox_id and not args.keep:
            try:
                api.request("DELETE", f"/sandboxes/{sandbox_id}", token=student, expect=202)
                wait_for(
                    "sandbox destroyed",
                    lambda: (
                        api.request("GET", f"/sandboxes/{sandbox_id}", token=instructor)["status"]
                        in {"destroyed", "error"}
                    ),
                    60.0,
                )
                evidence["teardown"] = "done"
            except (RuntimeError, TimeoutError) as exc:
                evidence["teardown"] = f"failed: {exc}"
        evidence["duration_seconds"] = round(time.monotonic() - started, 2)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(evidence, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    print(
        json.dumps(
            {
                key: evidence.get(key)
                for key in ("pass", "error", "missing_signature_ids", "teardown")
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    print(f"Bằng chứng: {args.output}")
    return 0 if evidence["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
