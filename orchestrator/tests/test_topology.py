from pathlib import Path

import pytest

from orchestrator.exceptions import TopologyValidationError
from orchestrator.topology import load_topology, parse_topology

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = [
    ROOT / "topologies/examples/3-node-ping.yaml",
    ROOT / "topologies/examples/vm-node.yaml",
    ROOT / "topologies/scenario-08-vm-route-recovery/topology.yaml",
    ROOT / "topologies/examples/ospf-routing/topology.yaml",
    ROOT / "topologies/scenario-02-routing-monitor/topology.yaml",
    ROOT / "topologies/scenario-01-waf-sqli/topology.yaml",
    ROOT / "topologies/scenario-02-ospf-ids/topology.yaml",
    ROOT / "topologies/scenario-10-adversary-campaign/topology.yaml",
    ROOT / "topologies/scenario-11-msf-payload/topology.yaml",
]

MINIMAL = """
apiVersion: cyberrange.io/v1
kind: Lab
metadata: {name: t1, title: T}
networks: [{name: n1, subnet: 10.0.0.0/24}]
nodes:
  - name: a
    kind: host
    image: x
    interfaces: [{name: eth1, network: n1, ip: 10.0.0.1/24}]
"""


@pytest.mark.parametrize("path", SAMPLES, ids=lambda p: p.parent.name)
def test_sample_topologies_are_valid(path: Path):
    topo = load_topology(path)
    assert topo.nodes
    assert len(topo.nodes) <= 10


def test_minimal_ok():
    topo = parse_topology(MINIMAL)
    assert topo.node("a").interfaces[0].ip == "10.0.0.1/24"


def test_yaml_syntax_error():
    with pytest.raises(TopologyValidationError) as e:
        parse_topology("nodes: [")
    assert "cú pháp" in e.value.errors[0]


def test_unknown_network_reference():
    bad = MINIMAL.replace("network: n1", "network: nope")
    with pytest.raises(TopologyValidationError) as e:
        parse_topology(bad)
    assert any("không tồn tại" in m for m in e.value.errors)


def test_ip_outside_subnet():
    bad = MINIMAL.replace("10.0.0.1/24", "10.9.9.9/24")
    with pytest.raises(TopologyValidationError) as e:
        parse_topology(bad)
    assert any("không thuộc" in m for m in e.value.errors)


def test_topology_rejects_overlapping_subnets_and_overbroad_interfaces():
    with pytest.raises(TopologyValidationError, match="n2.*chồng lấn n1"):
        parse_topology(
            MINIMAL.replace("10.0.0.0/24}]", "10.0.0.0/24}, {name: n2, subnet: 10.0.0.128/25}]")
        )
    with pytest.raises(TopologyValidationError, match="prefix.*vượt phạm vi"):
        parse_topology(MINIMAL.replace("subnet: 10.0.0.0/24", "subnet: 10.0.0.0/25"))
    assert (
        len(
            parse_topology(
                MINIMAL.replace("10.0.0.0/24}]", "10.0.0.0/24}, {name: n2, subnet: 10.0.1.0/24}]")
            ).networks
        )
        == 2
    )


def test_extra_field_rejected():
    with pytest.raises(TopologyValidationError):
        parse_topology(MINIMAL + "\nfoo: bar\n")


def test_too_many_nodes():
    nodes = "\n".join(f"  - {{name: n{i}, kind: host, image: x}}" for i in range(11))
    text = MINIMAL.split("nodes:")[0] + "nodes:\n" + nodes
    with pytest.raises(TopologyValidationError):
        parse_topology(text)


def test_static_routes_require_reachable_next_hop():
    text = (ROOT / "topologies/examples/3-node-ping.yaml").read_text()
    with pytest.raises(TopologyValidationError, match="via"):
        parse_topology(text.replace("via: 10.0.1.1", "via: 10.9.1.1"))


def test_effective_memory_limit_and_missing_assets(tmp_path):
    text = (ROOT / "topologies/examples/3-node-ping.yaml").read_text()
    with pytest.raises(TopologyValidationError, match="RAM"):
        parse_topology(text.replace("memory: 64m", "memory: 2g"))
    topology_path = tmp_path / "topology.yaml"
    topology_path.write_text(
        text.replace(
            "kind: router",
            "kind: router\n    files: [{src: configs/router.conf, dst: /etc/frr/frr.conf}]",
        )
    )
    with pytest.raises(TopologyValidationError, match="configs/router.conf"):
        load_topology(topology_path)
