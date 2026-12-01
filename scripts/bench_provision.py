"""Benchmark Sandbox Provisioning Time (Spec 3.9 #1: < 15s cho 5 node = 100%).

Chạy trực tiếp orchestrator (không qua API) để đo đúng thời gian dựng:
    sudo -E uv run python scripts/bench_provision.py \
        --topology topologies/scenario-01-waf-sqli/topology.yaml --runs 5

Tùy chọn:
    --network-only  bỏ phần nội dung (files, exec, flag, IDS mirror — thuộc role D/B) để đo riêng lõi
                    mạng: bridge + container + veth + route. Dùng khi phần của D chưa xong.
    --keep-last     giữ sandbox của lần chạy cuối (để bench_resources.sh đo RAM idle).
    --image N=IMG   tạm thay image của node N (lặp được) — vd khi image của node đó chưa build được.
                    Thay thế được ghi vào cột `image_overrides` của CSV để báo cáo minh bạch.

Mỗi lần chạy ghi thời gian từng bước (profile) từ các event của engine:
    networks_s  : tạo xong mọi bridge
    nodes_s     : container cuối cùng chạy (tạo song song)
    interfaces_s: gắn xong mọi veth
    provision_s : tổng (gồm route, files, exec, mirror)

Xuất CSV vào docs/report/data/provision_times.csv để vẽ biểu đồ trong báo cáo.
"""

from __future__ import annotations

import argparse
import csv
import platform
import statistics
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def network_only(topo):
    """Bản sao topology chỉ giữ phần lõi mạng (networks, nodes, interfaces, routes)."""
    nodes = [n.model_copy(update={"files": [], "exec": []}) for n in topo.nodes]
    return topo.model_copy(
        update={"nodes": nodes, "challenges": [], "monitoring": type(topo.monitoring)()}
    )


def override_images(topo, overrides: dict[str, str]):
    names = {n.name for n in topo.nodes}
    unknown = set(overrides) - names
    if unknown:
        raise SystemExit(f"--image: node không tồn tại: {sorted(unknown)}")
    nodes = [
        n.model_copy(update={"image": overrides[n.name]}) if n.name in overrides else n
        for n in topo.nodes
    ]
    return topo.model_copy(update={"nodes": nodes})


def main() -> None:
    from orchestrator.engine import Orchestrator
    from orchestrator.topology import load_topology

    ap = argparse.ArgumentParser()
    ap.add_argument("--topology", type=Path, required=True)
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--network-only", action="store_true")
    ap.add_argument("--keep-last", action="store_true")
    ap.add_argument("--image", action="append", default=[], metavar="NODE=IMAGE")
    ap.add_argument("--out", type=Path, default=ROOT / "docs/report/data/provision_times.csv")
    args = ap.parse_args()

    topo = load_topology(args.topology)
    if args.network_only:
        topo = network_only(topo)
    overrides = dict(item.split("=", 1) for item in args.image)
    if overrides:
        topo = override_images(topo, overrides)
    mode = "network-only" if args.network_only else "full"
    overrides_txt = ";".join(f"{k}={v}" for k, v in overrides.items())
    orch = Orchestrator()
    rows = []
    for i in range(args.runs):
        sid = str(uuid.uuid4())
        marks: dict[str, float] = {}
        t0 = time.perf_counter()

        def on_event(ev: dict, t0: float = t0, marks: dict = marks) -> None:
            now = time.perf_counter() - t0
            if ev.get("type") == "provision.step":
                marks[f"{ev['step']}_s"] = now
            elif ev.get("type") == "node.status":
                marks["nodes_s"] = now  # node cuối cùng báo running

        # Flag giả cho mỗi challenge kiểu flag (backend sinh HMAC thật; ở đây chỉ cần đủ để inject).
        flags = {
            c.key: f"CR{{bench-{sid[:8]}-{c.key}}}" for c in topo.challenges if c.type == "flag"
        }
        orch.provision(sid, topo, base_dir=args.topology.parent, flags=flags, on_event=on_event)
        up = time.perf_counter() - t0
        last = i == args.runs - 1
        down = None
        if not (last and args.keep_last):
            t1 = time.perf_counter()
            orch.teardown(sid)
            down = round(time.perf_counter() - t1, 2)
        rows.append(
            {
                "run": i + 1,
                "mode": mode,
                "nodes": len(topo.nodes),
                "networks_s": round(marks.get("networks_s", 0), 2),
                "nodes_s": round(marks.get("nodes_s", 0), 2),
                "interfaces_s": round(marks.get("interfaces_s", 0), 2),
                "provision_s": round(up, 2),
                "teardown_s": down,
                "image_overrides": overrides_txt,
            }
        )
        print(rows[-1])
        if last and args.keep_last:
            print(f"Giữ sandbox {sid} (dọn bằng: sudo crange down {sid})")

    ups = [r["provision_s"] for r in rows]
    sd = statistics.stdev(ups) if len(ups) > 1 else 0.0
    grade = "100%" if max(ups) < 15 else "80%" if max(ups) <= 30 else "<=50%"
    print(
        f"\n[{mode}] {len(topo.nodes)} node, {args.runs} lần: provision mean={statistics.mean(ups):.2f}s "
        f"± {sd:.2f}  max={max(ups):.2f}s  -> {grade} theo thang Spec"
    )
    print(f"host: {platform.node()} kernel {platform.release()}")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    print(f"-> {args.out}")


if __name__ == "__main__":
    main()
