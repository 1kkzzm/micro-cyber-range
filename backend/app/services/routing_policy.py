"""Capabilities permitted on the managed routing-lab path."""

from orchestrator.topology.schema import CheckKind, NodeKind, Topology

IMAGES = {
    NodeKind.HOST: "cyberrange/host:latest",
    NodeKind.ROUTER: "cyberrange/router:latest",
    NodeKind.SERVER: "cyberrange/server:latest",
}


def supports_runtime(topo: Topology) -> bool:
    if topo.attacks or topo.traffic or topo.monitoring.ids:
        return False
    for node in topo.nodes:
        if IMAGES.get(node.kind) != node.image or node.exec or node.env:
            return False
        if any(
            node.kind != NodeKind.ROUTER or f.dst != "/etc/frr/frr.conf" or f.mode != "0644"
            for f in node.files
        ):
            return False
    return all(
        challenge.type == "check"
        and challenge.check is not None
        and all(
            check.kind in {CheckKind.PING, CheckKind.PING_BLOCKED}
            for check in [challenge.check, *challenge.hidden_checks]
        )
        for challenge in topo.challenges
    )
