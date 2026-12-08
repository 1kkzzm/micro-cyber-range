import pytest

from orchestrator.exceptions import TopologyValidationError
from orchestrator.topology.parser import parse_topology


def test_parse_topology_rejects_yaml_alias_bomb() -> None:
    billion_laughs = """
apiVersion: cyberrange.io/v1
kind: Lab
metadata:
  name: bomb
  title: Bomb
  l0: &l0 ["lol", "lol", "lol", "lol", "lol"]
  l1: &l1 [*l0, *l0, *l0, *l0, *l0]
  l2: &l2 [*l1, *l1, *l1, *l1, *l1]
  l3: &l3 [*l2, *l2, *l2, *l2, *l2]
  l4: &l4 [*l3, *l3, *l3, *l3, *l3]
  l5: &l5 [*l4, *l4, *l4, *l4, *l4]
  l6: &l6 [*l5, *l5, *l5, *l5, *l5]
networks:
  - { name: lan1, subnet: 10.0.1.0/24 }
nodes:
  - name: h1
    kind: host
    image: cyberrange/host:latest
    interfaces:
      - { name: eth1, network: lan1, ip: 10.0.1.10/24 }
"""
    with pytest.raises(TopologyValidationError) as exc:
        parse_topology(billion_laughs)
    assert any("mở rộng" in err.lower() or "alias" in err.lower() for err in exc.value.errors)


def test_parse_topology_allows_literal_quoted_anchor_text() -> None:
    yaml_text = """
apiVersion: cyberrange.io/v1
kind: Lab
metadata:
  name: quoted-test
  title: "Ref &anchor and *alias literally"
networks:
  - { name: lan1, subnet: 10.0.1.0/24 }
nodes:
  - name: h1
    kind: host
    image: cyberrange/host:latest
    interfaces:
      - { name: eth1, network: lan1, ip: 10.0.1.10/24 }
  - name: h2
    kind: host
    image: cyberrange/host:latest
    interfaces:
      - { name: eth1, network: lan1, ip: 10.0.1.20/24 }
"""
    topo = parse_topology(yaml_text)
    assert topo.metadata.title == "Ref &anchor and *alias literally"
