"""Capabilities permitted on the managed lab path."""

import re
from ipaddress import IPv4Address, IPv4Interface, IPv4Network, ip_interface

from app.core.config import settings
from orchestrator.topology.schema import (
    DESKTOP_PORTS,
    CheckKind,
    CheckSpec,
    ConsoleType,
    Node,
    NodeKind,
    Topology,
)
from orchestrator.traffic import traffic_command
from orchestrator.wireguard import MANAGED_PEER_IPV4, MANAGED_SERVER_IPV4, validate_endpoint

IMAGES = {
    NodeKind.HOST: "cyberrange/host:latest",
    NodeKind.ROUTER: "cyberrange/router:latest",
    NodeKind.SERVER: "cyberrange/server:latest",
    NodeKind.IDS: "cyberrange/ids:latest",
    NodeKind.TRAFFIC: "cyberrange/traffic:latest",
    NodeKind.DESKTOP: "cyberrange/desktop:latest",
    NodeKind.VM: "cyberrange/vm:latest",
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


def _supports_check(check: CheckSpec, nodes: dict[str, Node]) -> bool:
    if check.kind in {CheckKind.PING, CheckKind.PING_BLOCKED}:
        return True
    if (
        check.kind not in {CheckKind.PORT_OPEN, CheckKind.PORT_CLOSED}
        or check.port != 80
        or check.protocol != "tcp"
        or check.expect_regex is not None
        or check.forbidden_regex is not None
    ):
        return False
    source = nodes.get(check.source) if check.source else None
    if source is None or source.kind != NodeKind.HOST or source.student_access:
        return False
    if source.console.type != ConsoleType.NONE or not check.target:
        return False
    try:
        target = IPv4Address(check.target)
    except ValueError:
        return False
    segments = {interface.network for interface in source.interfaces if interface.ip}
    return any(
        interface.network in segments
        and interface.ip is not None
        and interface.ip.partition("/")[0] == str(target)
        for node in nodes.values()
        if node.kind == NodeKind.SERVER
        for interface in node.interfaces
    )


def _supports_traffic(topo: Topology, nodes: dict[str, Node], network_driver: str) -> bool:
    if not topo.traffic:
        return True
    if network_driver != "linux-bridge":
        return False
    protocols = {profile.profile for profile in topo.traffic}
    if protocols - {"http", "dns", "icmp"} or len(protocols) != len(topo.traffic):
        return False
    if len({profile.name for profile in topo.traffic}) != len(topo.traffic):
        return False

    for profile in topo.traffic:
        source, target = nodes.get(profile.source), nodes.get(profile.target)
        if (
            source is None
            or source.kind != NodeKind.TRAFFIC
            or target is None
            or target.kind not in {NodeKind.HOST, NodeKind.SERVER}
            or len(target.interfaces) != 1
            or re.fullmatch(r"[1-9][0-9]{0,2}/[sm]", profile.rate) is None
        ):
            return False
        source_iface, target_iface = source.interfaces[0], target.interfaces[0]
        if source_iface.network != target_iface.network or not (
            source_iface.ip and target_iface.ip
        ):
            return False
        source_ip, target_ip = ip_interface(source_iface.ip), ip_interface(target_iface.ip)
        if (
            not isinstance(source_ip, IPv4Interface)
            or not isinstance(target_ip, IPv4Interface)
            or source_ip.network != target_ip.network
            or any(
                address.ip.is_multicast
                or address.ip.is_loopback
                or address.ip
                in (address.network.network_address, address.network.broadcast_address)
                for address in (source_ip, target_ip)
            )
        ):
            return False
        try:
            traffic_command(topo, profile.name, "start")
        except ValueError:
            return False
    return True


def supports_runtime(
    topo: Topology,
    *,
    network_driver: str,
    desktop_enabled: bool = False,
    vm_enabled: bool = False,
    vpn_endpoint: str | None = None,
) -> bool:
    if topo.attacks:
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
        if node.kind == NodeKind.VM and (
            not vm_enabled
            or network_driver != "linux-bridge"
            or node.console.type != ConsoleType.SHELL
            or node.console.shell != "vm-console"
            or node.console.user is not None
            or any(i.ip and ip_interface(i.ip).version != 4 for i in node.interfaces)
        ):
            return False
        if node.kind == NodeKind.TRAFFIC and (
            node.student_access
            or node.console.type != ConsoleType.NONE
            or node.routes
            or len(node.interfaces) != 1
        ):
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
    nodes = {node.name: node for node in topo.nodes}
    if not _supports_traffic(topo, nodes, network_driver):
        return False
    for challenge in topo.challenges:
        if challenge.type == "flag" and challenge.flag is not None:
            injection = challenge.flag.inject
            if injection is None:
                continue
            target = nodes.get(injection.node)
            artifact_path = rf"/home/student/\.?ctf-{challenge.key}\.[a-z0-9]{{1,8}}"
            if (
                target is None
                or target.kind != NodeKind.HOST
                or target.interfaces
                or not target.student_access
                or target.console.type != ConsoleType.SHELL
                or re.fullmatch(artifact_path, injection.path) is None
            ):
                return False
        elif (
            challenge.type != "check"
            or challenge.check is None
            or any(
                not _supports_check(check, nodes)
                for check in [challenge.check, *challenge.hidden_checks]
            )
        ):
            return False
    return True


def supports_configured_runtime(topo: Topology) -> bool:
    return supports_runtime(
        topo,
        network_driver=settings.network_driver,
        desktop_enabled=settings.desktop_enabled,
        vm_enabled=settings.vm_enabled,
        vpn_endpoint=settings.vpn_public_host if settings.vpn_enabled else None,
    )
