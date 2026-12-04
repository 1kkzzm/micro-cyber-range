import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import bench_resources as bench


def ps(n=5):
    return [f"n{i}|node{i}|true|lab||" for i in range(n)] + [
        f"{s}|platform-{s}|||cyberrange|{s}" for s in bench.CORE_SERVICES
    ]


@pytest.mark.parametrize(
    "case",
    ["empty", "four", "two-labs", "missing-service", "stats-failed", "missing-row", "invalid-unit"],
)
def test_invalid_run_never_records_a_pass(monkeypatch, case):
    nodes = ps(4 if case == "four" else 5)
    if case == "empty":
        nodes = []
    if case == "two-labs":
        nodes[0] = nodes[0].replace("|lab|", "|other|")
    if case == "missing-service":
        nodes.pop()

    def docker(command, *args):
        if command == "ps":
            return nodes
        if case == "stats-failed":
            raise subprocess.CalledProcessError(1, command)
        stats = [line.split("|")[0] + "|20MiB / 256MiB|0.1%" for line in nodes]
        if case == "missing-row":
            return stats[:-1]
        return ["n0|--|0.0%", *stats[1:]] if case == "invalid-unit" else stats

    monkeypatch.setattr(bench, "docker", docker)
    monkeypatch.setattr(bench, "host_used_kib", lambda: 2_000_000)
    with pytest.raises((ValueError, subprocess.CalledProcessError)):
        bench.measure(1, 0, 0, "cyberrange")


def test_host_and_container_samples_remain_separate(monkeypatch):
    items = ps()
    monkeypatch.setattr(
        bench,
        "docker",
        lambda cmd, *args: (
            items if cmd == "ps" else [row.split("|")[0] + "|512KiB / 256MiB|0.1%" for row in items]
        ),
    )
    monkeypatch.setattr(bench, "host_used_kib", lambda: 2_500_000)
    rows, host = bench.measure(1, 0, 0, "cyberrange")
    assert len(rows) == 11 and all(row[2] == 0.5 for row in rows)
    assert host == [2_500_000] and rows[0][-1] == host[0]
