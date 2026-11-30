"""Capabilities permitted on the managed routing-lab path."""

from ipaddress import IPv4Address, IPv4Interface, IPv4Network

from orchestrator.topology.schema import (
    DESKTOP_PORTS,
    CheckKind,
    ConsoleType,
    Node,
    NodeKind,
    Topology,
)
from orchestrator.wireguard import MANAGED_PEER_IPV4, MANAGED_SERVER_IPV4, validate_endpoint

IMAGES = {
    NodeKind.HOST: "cyberrange/host:latest",
    NodeKind.ROUTER: "cyberrange/router:latest",
    NodeKind.SERVER: "cyberrange/server:latest",
    NodeKind.IDS: "cyberrange/ids:latest",
    NodeKind.DESKTOP: "cyberrange/desktop:latest",
    NodeKind.VPN: "cyberrange/vpn:latest",
}


def _supports_vpn(node: Node, topo: Topology, endpoint: str) -> bool:
    if (
        node.student_access
        or node.console.type != ConsoleType.NONE
        or node.routes
        or len(node.interfaces) != 1
    ):
        return False
    interface = node.interfaces[0]
    target = next(
        (network.subnet for network in topo.networks if network.name == interface.network), None
    )
    if not interface.ip or not target:
        return False
    try:
        address = IPv4Interface(interface.ip)
        lab = IPv4Network(target)
        validate_endpoint(endpoint, lab)
    except ValueError:
        return False
    return (
        address.network == lab
        and lab.prefixlen in range(1, 31)
        and address.ip not in (lab.network_address, lab.broadcast_address)
        and not any(IPv4Address(peer) in lab for peer in (MANAGED_SERVER_IPV4, MANAGED_PEER_IPV4))
    )


def supports_runtime(
    topo: Topology,
    *,
    network_driver: str,
    desktop_enabled: bool = False,
    vpn_endpoint: str | None = None,
) -> bool:
    if topo.attacks or topo.traffic:
        return False
    ids = topo.monitoring.ids
    if ids and (
        network_driver != "linux-bridge"
        or not ids.networks
        or len(set(ids.networks)) != len(ids.networks)
    ):
        return False
    vpn_nodes = [node for node in topo.nodes if node.kind == NodeKind.VPN]
    if vpn_nodes and (
        len(vpn_nodes) != 1
        or network_driver != "linux-bridge"
        or not vpn_endpoint
        or not _supports_vpn(vpn_nodes[0], topo, vpn_endpoint)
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
