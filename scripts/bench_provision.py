"""Benchmark Sandbox Provisioning Time (Spec 3.9 #1: < 15s cho 5 node = 100%).

Chạy trực tiếp orchestrator (không qua API) để đo đúng thời gian dựng:
    sudo -E uv run python scripts/bench_provision.py --topology topologies/scenario-01-waf-sqli/topology.yaml --runs 5

Xuất CSV vào docs/report/data/provision_times.csv để vẽ biểu đồ trong báo cáo.
"""

from __future__ import annotations

import argparse
import csv
import statistics
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    from orchestrator.engine import Orchestrator
    from orchestrator.topology import load_topology

    ap = argparse.ArgumentParser()
    ap.add_argument("--topology", type=Path, required=True)
    ap.add_argument("--runs", type=int, default=5)
    args = ap.parse_args()

    topo = load_topology(args.topology)
    orch = Orchestrator()
    rows = []
    for i in range(args.runs):
        sid = str(uuid.uuid4())
        t0 = time.perf_counter()
        orch.provision(sid, topo, base_dir=args.topology.parent)
        up = time.perf_counter() - t0
        t1 = time.perf_counter()
        orch.teardown(sid)
        down = time.perf_counter() - t1
        rows.append(
            {
                "run": i + 1,
                "nodes": len(topo.nodes),
                "provision_s": round(up, 2),
                "teardown_s": round(down, 2),
            }
        )
        print(rows[-1])

    ups = [r["provision_s"] for r in rows]
    print(
        f"\nprovision: mean={statistics.mean(ups):.2f}s  max={max(ups):.2f}s  "
        f"-> {'100%' if max(ups) < 15 else '80%' if max(ups) <= 30 else '<=50%'} theo thang Spec"
    )

    out = ROOT / "docs/report/data/provision_times.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    print(f"-> {out}")


if __name__ == "__main__":
    main()
