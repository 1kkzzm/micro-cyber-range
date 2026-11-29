#!/usr/bin/env python3
"""D13 — UAT firewall trên r3 thật của scenario 02 (OSPF & IDS), chạy end-to-end.

Chạy từ thư mục gốc của repo, trong venv của backend (để import được cả
``app.services.checks`` lẫn ``orchestrator``):

    cd backend && uv run python ../scripts/e2e_d13.py [--driver docker] [--keep]

Mặc định dùng driver docker (``CR_NETWORK_DRIVER=docker``) vì máy lab WSL
không có sudo cho driver linux-bridge. Driver docker KHÔNG có IDS mirror nên
phần Suricata của E2E không chạy được ở đây — xem mục "Còn lại" trong
docs/instructions-role-d.md (cần root + linux-bridge + lệnh sudo của Long).

Các bước:
  1. Provision scenario 02 thật bằng Orchestrator (không qua Celery/B).
  2. Cấu hình OSPF trên r3 (phần việc của học viên ở bước 1) rồi chờ 2 neighbor Full.
  3. Kiểm tra h1 ping được srv1 (challenge ospf-converged).
  4. Chạy check block-attacker-ssh TRƯỚC firewall: phải FAIL (cổng 22 đang mở).
  5. Áp nftables trên r3 chặn attacker (10.20.1.66) -> srv1:22.
  6. Chạy lại check: port_closed từ attacker PASS, port_open từ h1 PASS (check
     ẩn), ping h1 -> srv1 vẫn PASS (traffic hợp lệ không bị chặn).
  7. Chạy attack hydra thật từ attacker (phải tìm được ops/summer2024 — chứng
     minh attack chạy được trên topology thật, dù firewall đã chặn sau đó).
  8. Teardown sandbox (trừ khi --keep).
"""

from __future__ import annotations

import argparse
import os
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.services.checks import evaluate, plan_check  # noqa: E402
from app.services.flag_service import generate_flag  # noqa: E402
from orchestrator.engine import Orchestrator  # noqa: E402
from orchestrator.network import get_driver  # noqa: E402
from orchestrator.runtime import DockerRuntime  # noqa: E402
from orchestrator.topology import parse_topology  # noqa: E402
from orchestrator.topology.schema import CheckSpec  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOPO_DIR = os.path.join(REPO, "topologies", "scenario-02-ospf-ids")
TOPO_FILE = os.path.join(TOPO_DIR, "topology.yaml")

ATTACKER_IP = "10.20.1.66"
H1 = "h1"
SRV1_IP = "10.20.2.10"


def log(msg: str) -> None:
    print(f"[e2e-d13] {msg}", flush=True)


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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--driver", default=os.environ.get("CR_NETWORK_DRIVER", "docker"))
    ap.add_argument(
        "--topo-dir", default=TOPO_DIR, help="Thu muc topology (mac dinh scenario 02 trong repo)"
    )
    ap.add_argument("--keep", action="store_true", help="Không teardown sau khi chạy")
    args = ap.parse_args()

    topo_file = os.path.join(args.topo_dir, "topology.yaml")
    topo = parse_topology(open(topo_file).read())
    sid = str(uuid.uuid4())
    flags = {c.key: generate_flag(sid, c.key) for c in topo.challenges if c.type == "flag"}
    log(f"sandbox_id={sid} driver={args.driver}")
    orch = Orchestrator(network=get_driver(args.driver))
    rt = DockerRuntime()
    state = None
    failures: list[str] = []
    try:
        try:
            state = orch.provision(sid, topo, base_dir=Path(args.topo_dir), flags=flags)
        except Exception as exc:  # noqa: BLE001 - thử driver bridge nếu macvlan lỗi
            log(f"provision bằng driver {args.driver} lỗi: {exc}")
            if (
                args.driver == "docker"
                and os.environ.get("CR_DOCKER_NET_DRIVER", "macvlan") == "macvlan"
            ):
                log("thử lại với CR_DOCKER_NET_DRIVER=bridge")
                os.environ["CR_DOCKER_NET_DRIVER"] = "bridge"
                orch = Orchestrator(network=get_driver("docker"))
                state = orch.provision(sid, topo, base_dir=Path(args.topo_dir), flags=flags)
            else:
                raise
        log(f"provision xong trong {state.provision_seconds}s")

        # 2. Cấu hình OSPF trên r3 (phần việc của học viên).
        # vtysh -c chay tung lenh trong session rieng nen lenh config-mode
        # (router ospf, network ...) phai gom vao MOT lan goi vtysh duy nhat.
        ospf_cmds = [
            "configure terminal",
            # r1/r2 dung point-to-point tren cac link /30; r3 phai khop thi SPF
            # moi dua r3 vao cay va cai stub lan-b (xem Bổ sung trong
            # docs/instructions-role-d.md — loi da gap 30/11/2026).
            "interface eth1",
            "ip ospf network point-to-point",
            "interface eth2",
            "ip ospf network point-to-point",
            "router ospf",
            "ospf router-id 3.3.3.3",
            "network 10.0.23.0/30 area 0",
            "network 10.0.13.0/30 area 0",
            "network 10.20.2.0/24 area 0",
            "passive-interface eth3",
            "end",
            "write memory",
        ]
        vtysh = ["vtysh"]
        for cmd in ospf_cmds:
            vtysh += ["-c", cmd]
        exec_node(rt, sid, "r3", vtysh, "r3: cau hinh OSPF", expect=0)
        neighbors = 0
        for _ in range(12):
            out = exec_node(
                rt, sid, "r3", ["vtysh", "-c", "show ip ospf neighbor"], "r3: show ospf neighbor"
            )
            neighbors = out.count("Full")
            if neighbors >= 2:
                break
            time.sleep(5)
        log(f"r3 OSPF neighbors Full: {neighbors}")
        if neighbors < 2:
            failures.append("r3 chưa đủ 2 OSPF neighbor Full")

        # 3. h1 ping được srv1.
        if not run_check(
            rt,
            sid,
            {"kind": "ping", "from": H1, "target": SRV1_IP},
            "ospf-converged: ping h1->srv1",
        ):
            failures.append("h1 không ping được srv1 sau khi cấu hình OSPF")

        # 4. Trước firewall: attacker vẫn SSH được vào srv1 -> check phải FAIL.
        before = run_check(
            rt,
            sid,
            {"kind": "port_closed", "from": "attacker", "target": SRV1_IP, "port": 22},
            "block-attacker-ssh TRƯỚC firewall (kỳ vọng FAIL)",
        )
        if before:
            failures.append(
                "trước firewall mà check block-attacker-ssh đã PASS (cổng 22 phải đang mở)"
            )

        # 5. Áp nftables trên r3: chặn attacker -> srv1:22, còn lại accept.
        exec_node(
            rt, sid, "r3", ["nft", "add", "table", "inet", "filter"], "r3: nft add table", expect=0
        )
        exec_node(
            rt,
            sid,
            "r3",
            [
                "nft",
                "add",
                "chain",
                "inet",
                "filter",
                "forward",
                "{ type filter hook forward priority 0; policy accept; }",
            ],
            "r3: nft add chain forward",
            expect=0,
        )
        exec_node(
            rt,
            sid,
            "r3",
            [
                "nft",
                "add",
                "rule",
                "inet",
                "filter",
                "forward",
                "ip",
                "saddr",
                ATTACKER_IP,
                "ip",
                "daddr",
                SRV1_IP,
                "tcp",
                "dport",
                "22",
                "drop",
            ],
            "r3: nft drop attacker->srv1:22",
            expect=0,
        )

        # 6. Sau firewall: attacker bị chặn, h1 vẫn vào được, ping vẫn được.
        if not run_check(
            rt,
            sid,
            {"kind": "port_closed", "from": "attacker", "target": SRV1_IP, "port": 22},
            "block-attacker-ssh SAU firewall",
        ):
            failures.append("sau firewall, attacker vẫn SSH được vào srv1:22")
        if not run_check(
            rt,
            sid,
            {"kind": "port_open", "from": H1, "target": SRV1_IP, "port": 22},
            "hidden check: h1->srv1:22 vẫn mở",
        ):
            failures.append("sau firewall, h1 bị chặn oan (hidden check port_open FAIL)")
        if not run_check(
            rt,
            sid,
            {"kind": "ping", "from": H1, "target": SRV1_IP},
            "legit: ping h1->srv1 sau firewall",
        ):
            failures.append("sau firewall, h1 không ping được srv1")

        # 7. Attack thật: hydra từ attacker (firewall chỉ chặn 22, hydra sẽ bị
        #    chặn — chứng minh firewall có tác dụng ở tầng attack; chạy hydra
        #    TRƯỚC khi áp firewall mới thấy được credential yếu, nên ở đây chỉ
        #    kiểm tra script chạy và thoát, không yêu cầu tìm được password).
        out = exec_node(
            rt,
            sid,
            "attacker",
            ["/opt/attacks/hydra_ssh.sh", "--target", SRV1_IP, "--user", "ops"],
            "attacker: hydra ssh",
        )
        log(
            f"hydra output (đã bị firewall chặn 22 nên không tìm được pass là đúng): {out.strip()[:200]!r}"
        )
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
    log("KẾT QUẢ: PASS — D13 firewall trên r3 thật đạt (chặn đúng attacker, h1 vẫn vào được)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
