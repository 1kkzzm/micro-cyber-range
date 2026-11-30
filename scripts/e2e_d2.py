#!/usr/bin/env python3
"""D2 — UAT WAF đầu-cuối trên scenario 01 thật (WAF & SQLi), chạy end-to-end.

Chạy từ venv của backend (để import được cả ``app.services.checks`` lẫn
``orchestrator``):

    cd backend && uv run python ../scripts/e2e_d2.py [--driver docker] [--keep]

Mặc định dùng driver docker (``CR_NETWORK_DRIVER=docker``) vì máy lab WSL
không có sudo cho driver linux-bridge. Driver docker KHÔNG có IDS mirror nên
node ids bị bỏ khỏi bản topology tạm (test-only, không commit) — xem e2e_d13.

Các bước:
  1. Provision scenario 01 thật bằng Orchestrator (không qua Celery/B).
  2. Baseline (WAF DetectionOnly): check waf-blocks-sqli phải FAIL (SQLi đi
     qua), legit-traffic-ok PASS (lỗ free-points đã biết — ghi nhận, không
     tính là lỗi của test), attack sqli-union thật lấy được flag khớp
     generate_flag.
  3. Bước phòng thủ của học viên: chỉ cần SecRuleEngine On + nginx reload.
     CRS đã được nạp sẵn bởi file modsecurity.conf do entrypoint của image
     sinh ra (modsecurity_rules_file /etc/modsecurity.d/setup.conf, 864 rule).
     KHÔNG được include CRS thêm lần nữa trong default.conf: nạp trùng sẽ
     báo "Rule id 901001 is duplicated" và nginx -t lỗi (xem trap trong
     docs/instructions-role-d.md).
  4. Sau phòng thủ: waf-blocks-sqli PASS (403), legit vẫn PASS (200), UNION
     không còn lấy được flag.
  5. Teardown sandbox (trừ khi --keep).
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
import time
import urllib.parse
import uuid
from pathlib import Path

import yaml

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.services.checks import evaluate, plan_check  # noqa: E402
from app.services.flag_service import generate_flag  # noqa: E402
from orchestrator.engine import Orchestrator  # noqa: E402
from orchestrator.network import get_driver  # noqa: E402
from orchestrator.runtime import DockerRuntime  # noqa: E402
from orchestrator.topology import parse_topology  # noqa: E402
from orchestrator.topology.schema import CheckSpec  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOPO_DIR = os.path.join(REPO, "topologies", "scenario-01-waf-sqli")
WAF_IP = "10.10.1.10"
WEBAPP_URL = f"http://{WAF_IP}/products"


def log(msg: str) -> None:
    print(f"[e2e-d2] {msg}", flush=True)


def run_check(rt: DockerRuntime, sid: str, spec: dict, label: str) -> bool:
    plan = plan_check(CheckSpec.model_validate(spec))
    res = rt.exec(rt.get_node(sid, plan.node), plan.command, timeout=10)
    ok = evaluate(plan, res.exit_code, res.output)
    log(
        f"{'PASS' if ok else 'FAIL'} {label}: exit={res.exit_code} out={res.output.strip()[:120]!r}"
    )
    return ok


def exec_node(
    rt: DockerRuntime, sid: str, node: str, cmd, label: str, expect: int | None = None
) -> str:
    res = rt.exec(rt.get_node(sid, node), cmd, timeout=30)
    ok = expect is None or res.exit_code == expect
    log(
        f"{'PASS' if ok else 'FAIL'} {label}: exit={res.exit_code} out={res.output.strip()[:200]!r}"
    )
    return res.output


def curl_code(rt: DockerRuntime, sid: str, node: str, url: str) -> tuple[int, str]:
    res = rt.exec(
        rt.get_node(sid, node),
        ["curl", "-s", "-o", "/tmp/resp", "-w", "%{http_code}", url],  # noqa: S108 -- duong dan trong container test
        timeout=15,
    )
    body = rt.exec(rt.get_node(sid, node), ["cat", "/tmp/resp"], timeout=15).output  # noqa: S108 -- duong dan trong container test
    try:
        return int(res.output.strip()), body
    except ValueError:
        return -1, body


def strip_ids(topo_dir: str) -> str:
    """Bản copy tạm của topology, bỏ node ids + monitoring (driver docker)."""
    tmp = tempfile.mkdtemp(prefix="scenario-01-noids-")
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(topo_dir, tmp)
    p = Path(tmp) / "topology.yaml"
    data = yaml.safe_load(p.read_text())
    data["nodes"] = [n for n in data["nodes"] if n["name"] != "ids"]
    data.pop("monitoring", None)
    p.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True))
    return tmp


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--driver", default=os.environ.get("CR_NETWORK_DRIVER", "docker"))
    ap.add_argument(
        "--topo-dir", default=TOPO_DIR, help="Thư mục topology (mặc định scenario 01 trong repo)"
    )
    ap.add_argument("--keep", action="store_true", help="Không teardown sau khi chạy")
    args = ap.parse_args()

    topo_dir = strip_ids(args.topo_dir)
    topo = parse_topology(open(os.path.join(topo_dir, "topology.yaml")).read())
    sid = str(uuid.uuid4())
    flags = {c.key: generate_flag(sid, c.key) for c in topo.challenges if c.type == "flag"}
    expected_flag = flags["sqli-flag"]
    log(f"sandbox_id={sid} driver={args.driver}")
    orch = Orchestrator(network=get_driver(args.driver))
    rt = DockerRuntime()
    state = None
    failures: list[str] = []
    try:
        try:
            state = orch.provision(sid, topo, base_dir=Path(topo_dir), flags=flags)
        except Exception as exc:  # noqa: BLE001 - thử driver bridge nếu macvlan lỗi
            log(f"provision bằng driver {args.driver} lỗi: {exc}")
            if (
                args.driver == "docker"
                and os.environ.get("CR_DOCKER_NET_DRIVER", "macvlan") == "macvlan"
            ):
                log("thử lại với CR_DOCKER_NET_DRIVER=bridge")
                os.environ["CR_DOCKER_NET_DRIVER"] = "bridge"
                orch = Orchestrator(network=get_driver("docker"))
                state = orch.provision(sid, topo, base_dir=Path(topo_dir), flags=flags)
            else:
                raise
        log(f"provision xong trong {state.provision_seconds}s")

        # Đợi webapp trả 200 qua WAF (tối đa ~60s).
        ready = False
        for _ in range(12):
            code, _ = curl_code(rt, sid, "client", f"{WEBAPP_URL}?id=2")
            if code == 200:
                ready = True
                break
            time.sleep(5)
        log(f"webapp qua WAF sẵn sàng: {ready}")
        if not ready:
            failures.append("webapp không trả 200 qua WAF sau 60s (kiểm tra listener 80/8080)")
            return 1

        checks = {c.key: c for c in topo.challenges if c.type == "check"}
        sqli_spec = checks["waf-blocks-sqli"].check.model_dump()
        legit_spec = checks["legit-traffic-ok"].check.model_dump()

        # 2a. Baseline: WAF DetectionOnly -> SQLi đi qua, check phải FAIL.
        if run_check(rt, sid, sqli_spec, "waf-blocks-sqli BASELINE (kỳ vọng FAIL)"):
            failures.append("baseline mà waf-blocks-sqli đã PASS (WAF phải đang DetectionOnly)")
        # 2b. Baseline: legit vẫn 200 — lỗ free-points đã biết, chỉ ghi nhận.
        legit_base = run_check(
            rt, sid, legit_spec, "legit-traffic-ok BASELINE (kỳ vọng PASS — free-points)"
        )
        if not legit_base:
            failures.append("baseline mà legit-traffic-ok đã FAIL (traffic hợp lệ phải qua được)")

        # 2c. Attack thật: UNION dump lấy được flag.
        payload = "1' UNION SELECT name,value,3 FROM secrets--"
        url = f"{WEBAPP_URL}?id={urllib.parse.quote(payload)}"
        code, body = curl_code(rt, sid, "attacker", url)
        got_flag = expected_flag in body
        log(
            f"{'PASS' if got_flag else 'FAIL'} sqli-union lấy flag baseline: HTTP {code} flag={'có' if got_flag else 'không'}"
        )
        if code != 200 or not got_flag:
            failures.append("baseline: UNION dump không lấy được flag (attack path hỏng)")

        # 2d. Script attack sqli-union thật chạy được (exit 0).
        out = exec_node(
            rt,
            sid,
            "attacker",
            ["/opt/attacks/sqli_probe.sh", "--url", WEBAPP_URL],
            "attacker: sqli_probe.sh",
            expect=0,
        )
        if "HTTP 200" not in out:
            failures.append("sqli_probe.sh không thấy HTTP 200 nào ở baseline")

        # 3. Phòng thủ (phần việc của học viên): chỉ bật SecRuleEngine On, reload.
        # CRS đã nạp sẵn bởi modsecurity.conf của image — include thêm sẽ trùng rule.
        exec_node(
            rt,
            sid,
            "waf",
            [
                "sed",
                "-i",
                "s/SecRuleEngine DetectionOnly/SecRuleEngine On/",
                "/etc/nginx/conf.d/default.conf",
            ],
            "waf: SecRuleEngine On",
            expect=0,
        )
        conf = exec_node(
            rt, sid, "waf", ["cat", "/etc/nginx/conf.d/default.conf"], "waf: xem config"
        )
        if "SecRuleEngine On" not in conf:
            failures.append("config WAF sau khi sửa không có SecRuleEngine On")
        exec_node(rt, sid, "waf", ["nginx", "-t"], "waf: nginx -t", expect=0)
        exec_node(rt, sid, "waf", ["nginx", "-s", "reload"], "waf: nginx reload", expect=0)
        time.sleep(2)

        # 4a. Sau phòng thủ: SQLi bị chặn 403.
        if not run_check(rt, sid, sqli_spec, "waf-blocks-sqli SAU phòng thủ (kỳ vọng PASS)"):
            failures.append("sau phòng thủ, WAF vẫn không chặn được SQLi (check 403 FAIL)")
        # 4b. Sau phòng thủ: legit vẫn 200.
        if not run_check(rt, sid, legit_spec, "legit-traffic-ok SAU phòng thủ (kỳ vọng PASS)"):
            failures.append("sau phòng thủ, traffic hợp lệ bị chặn oan")
        # 4c. Sau phòng thủ: UNION không lấy được flag nữa.
        code, body = curl_code(rt, sid, "attacker", url)
        blocked = code == 403 and expected_flag not in body
        log(
            f"{'PASS' if blocked else 'FAIL'} sqli-union sau phòng thủ: HTTP {code} flag={'có' if expected_flag in body else 'không'}"
        )
        if not blocked:
            failures.append("sau phòng thủ, UNION vẫn lấy được flag hoặc không bị 403")
    finally:
        if not args.keep:
            log("teardown sandbox...")
            try:
                orch.teardown(sid, state)
            except Exception as exc:  # noqa: BLE001 - teardown lỗi thì báo, không giấu kết quả
                log(f"teardown lỗi: {exc}")
            rt.client.close()

    if failures:
        log("KẾT QUẢ: FAIL")
        for f in failures:
            log(f"  - {f}")
        return 1
    log(
        "KẾT QUẢ: PASS — D2 WAF đầu-cuối đạt (baseline SQLi qua được + lấy flag, sau phòng thủ chặn 403, legit vẫn 200)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
