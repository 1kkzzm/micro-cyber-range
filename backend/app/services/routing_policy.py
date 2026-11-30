"""Capabilities permitted on the managed routing-lab path."""

from orchestrator.topology.schema import DESKTOP_PORTS, CheckKind, ConsoleType, NodeKind, Topology

IMAGES = {
    NodeKind.HOST: "cyberrange/host:latest",
    NodeKind.ROUTER: "cyberrange/router:latest",
    NodeKind.SERVER: "cyberrange/server:latest",
    NodeKind.IDS: "cyberrange/ids:latest",
    NodeKind.DESKTOP: "cyberrange/desktop:latest",
}


def supports_runtime(topo: Topology, *, network_driver: str, desktop_enabled: bool = False) -> bool:
    if topo.attacks or topo.traffic:
        return False
    ids = topo.monitoring.ids
    if ids and (
        network_driver != "linux-bridge"
        or not ids.networks
        or len(set(ids.networks)) != len(ids.networks)
    ):
        return False
    for node in topo.nodes:
        if IMAGES.get(node.kind) != node.image or node.exec or node.env:
            return False
        if node.kind == NodeKind.DESKTOP:
            if (
                not desktop_enabled
                or network_driver != "linux-bridge"
                or node.console.type not in DESKTOP_PORTS
            ):
                return False
        elif node.console.type in DESKTOP_PORTS:
            return False
        if node.kind == NodeKind.IDS:
            if (
                ids is None
                or ids.node != node.name
                or node.student_access
                or node.console.type != ConsoleType.NONE
                or node.routes
                or len(node.interfaces) != 1
            ):
                return False
            interface = node.interfaces[0]
            if interface.name != "eth1" or interface.ip is not None:
                return False
            if interface.network not in ids.networks:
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
