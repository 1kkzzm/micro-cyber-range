"""Integration test thật: cần root + Docker + image đã build.

Chạy: sudo -E uv run pytest orchestrator/tests -m privileged
"""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.privileged
def test_three_node_ping_end_to_end():
    from orchestrator.engine import Orchestrator
    from orchestrator.topology import load_topology

    path = ROOT / "topologies/examples/3-node-ping.yaml"
    topo = load_topology(path)
    orch = Orchestrator()
    sid = "e2e00001-0000-0000-0000-000000000000"
    try:
        state = orch.provision(sid, topo, base_dir=path.parent)
        assert state.provision_seconds < 30
        h1 = orch.runtime.client.containers.get(state.nodes["h1"].container_name)
        res = orch.runtime.exec(h1, "ping -c 3 -W 1 10.0.2.10")
        assert res.exit_code == 0, res.output
    finally:
        orch.teardown(sid)
    managed = orch.net.list_managed()
    assert not [b for b in managed["bridges"] if b.startswith("cbe2e000")]
