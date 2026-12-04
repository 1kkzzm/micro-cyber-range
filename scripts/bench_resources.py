"""Đo RAM toàn máy Ubuntu và RAM container cho một sandbox 5 node đang chạy."""

from __future__ import annotations

import argparse
import csv
import os
import re
import statistics
import subprocess
import time
from datetime import datetime
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "docs/report/data"
CORE_SERVICES = {"api", "web", "worker", "redis", "postgres", "docker-proxy"}
PS_FORMAT = (
    '{{.ID}}|{{.Names}}|{{.Label "cyberrange.managed"}}|{{.Label "cyberrange.sandbox"}}'
    '|{{.Label "com.docker.compose.project"}}|{{.Label "com.docker.compose.service"}}'
)


def docker(*args: str) -> list[str]:
    return subprocess.check_output(["docker", *args], text=True, timeout=30).splitlines()


def verify_local_docker() -> None:
    context = os.getenv("DOCKER_CONTEXT")
    endpoint = os.getenv("DOCKER_HOST") if not context else None
    if not endpoint:
        [endpoint] = docker(
            "context",
            "inspect",
            "--format",
            "{{.Endpoints.docker.Host}}",
            *([context] if context else []),
        )
    [server_os] = docker("info", "--format", "{{.OperatingSystem}}")
    if not endpoint.startswith("unix://") or "docker desktop" in server_os.casefold():
        raise ValueError("Cần đo RAM trên cùng máy Linux với Docker Engine.")


def inventory(project: str) -> dict[str, str]:
    nodes = []
    services = set()
    containers = {}
    for line in docker("ps", "--no-trunc", "--format", PS_FORMAT):
        cid, name, managed, sandbox, compose, service = line.split("|")
        if managed == "true":
            nodes.append(sandbox)
        elif compose == project:
            services.add(service)
        else:
            continue
        containers[cid] = name
    if len(nodes) != 5 or not all(nodes) or len(set(nodes)) != 1:
        raise ValueError("Cần đúng một sandbox có 5 node đang chạy.")
    if missing := CORE_SERVICES - services:
        raise ValueError(f"Thiếu dịch vụ đang chạy: {', '.join(sorted(missing))}")
    return containers


def memory_mib(usage: str) -> float:
    value = usage.partition("/")[0].strip()
    match = re.fullmatch(r"(\d+(?:\.\d+)?)(B|KiB|MiB|GiB|TiB)", value)
    if not match:
        raise ValueError(f"Docker không trả số liệu RAM hợp lệ: {value!r}")
    scale = {"B": 2**-20, "KiB": 2**-10, "MiB": 1, "GiB": 1024, "TiB": 1024**2}
    return float(match[1]) * scale[match[2]]


def host_used_kib() -> int:
    values = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, _, value = line.partition(":")
        if key in {"MemTotal", "MemAvailable"}:
            values[key] = int(value.split()[0])
    return values["MemTotal"] - values["MemAvailable"]


def measure(runs: int, idle: int, gap: int, project: str):
    containers = inventory(project)
    time.sleep(idle)
    rows = []
    host_samples = []
    for run in range(1, runs + 1):
        host_kib = host_used_kib()
        readings = docker(
            "stats",
            "--no-stream",
            "--no-trunc",
            "--format",
            "{{.ID}}|{{.MemUsage}}|{{.CPUPerc}}",
            *containers,
        )
        seen = set()
        total = 0.0
        for line in readings:
            cid, memory, cpu = line.split("|")
            if cid not in containers or cid in seen:
                raise ValueError("Danh sách thống kê Docker thay đổi trong lúc đo.")
            seen.add(cid)
            mem = memory_mib(memory)
            total += mem
            rows.append(
                (run, containers[cid], round(mem, 3), float(cpu.removesuffix("%")), host_kib)
            )
        if seen != containers.keys() or inventory(project) != containers:
            raise ValueError("Thiếu mẫu hoặc tập container đã thay đổi. Hãy đo lại.")
        host_samples.append(host_kib)
        print(f"Lượt {run}: container {total:.1f} MiB, toàn máy {host_kib / 1024:.1f} MiB")
        if run < runs:
            time.sleep(gap)
    return rows, host_samples


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--idle", type=int, default=0)
    parser.add_argument("--gap", type=int, default=0)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.runs < 1 or min(args.idle, args.gap) < 0:
        parser.error("Cần ít nhất một lượt; thời gian chờ phải không âm.")
    try:
        verify_local_docker()
        rows, host = measure(
            args.runs, args.idle, args.gap, os.getenv("COMPOSE_PROJECT_NAME", "cyberrange")
        )
    except (KeyError, OSError, ValueError, subprocess.SubprocessError) as exc:
        raise SystemExit(f"Phép đo chưa hợp lệ: {exc}") from exc
    out = args.out or DATA / datetime.now().strftime("resources_%Y%m%d_%H%M%S_%f.csv")
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(("run", "container", "mem_mb", "cpu_pct", "host_used_kib"))
        writer.writerows(rows)
    sd = statistics.stdev(host) if len(host) > 1 else 0.0
    passed = max(host) * 1024 < 2_500_000_000
    print(
        f"RAM toàn máy: {statistics.mean(host) / 1024:.1f} ± {sd / 1024:.1f} MiB; "
        f"max {max(host) / 1024:.1f} MiB. Ngưỡng 2,5 GB: {'ĐẠT' if passed else 'KHÔNG ĐẠT'}."
    )
    print(out)


if __name__ == "__main__":
    main()
