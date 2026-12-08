"""Capabilities permitted on the managed lab path."""

import re
from ipaddress import IPv4Address, IPv4Interface, IPv4Network, ip_interface, ip_network
from urllib.parse import urlsplit

from app.core.config import settings
from orchestrator.topology.schema import (
    DESKTOP_PORTS,
    AttackDef,
    CheckKind,
    CheckSpec,
    ConsoleType,
    DefenseConfig,
    Node,
    NodeKind,
    Topology,
)
from orchestrator.traffic import traffic_command
from orchestrator.wireguard import MANAGED_PEER_IPV4, MANAGED_SERVER_IPV4, validate_endpoint


def supports_guided_practice(topology: Topology) -> bool:
    return (
        bool(topology.challenges)
        and not topology.attacks
        and topology.defense is None
        and not any(node.kind == NodeKind.ATTACKER or node.exec for node in topology.nodes)
        and not any(
            check is not None
            and check.kind
            in {
                CheckKind.ATTACK_BLOCKED,
                CheckKind.COMMAND,
                CheckKind.HTTP_OK,
                CheckKind.HTTP_EXPLOIT,
            }
            for challenge in topology.challenges
            for check in [challenge.check, *challenge.hidden_checks]
        )
    )


IMAGES = {
    NodeKind.HOST: "cyberrange/host:latest",
    NodeKind.ROUTER: "cyberrange/router:latest",
    NodeKind.SERVER: "cyberrange/server:latest",
    NodeKind.ATTACKER: "cyberrange/attacker:latest",
    NodeKind.IDS: "cyberrange/ids:latest",
    NodeKind.TRAFFIC: "cyberrange/traffic:latest",
    NodeKind.DESKTOP: "cyberrange/desktop:latest",
    NodeKind.VM: "cyberrange/vm:latest",
    NodeKind.VPN: "cyberrange/vpn:latest",
}

# Optional Metasploit image (D16). ~3.6 GB on disk, so it is opt-in through
# CR_MSF_ENABLED instead of being part of the default image set.
MSF_IMAGE = "cyberrange/attacker-msf:latest"

# Attack scripts shipped inside each managed attacker image. Keep in sync with
# images/attacker*/scripts/; an unknown script would only fail at run time.
ATTACK_SCRIPTS: dict[str, frozenset[str]] = {
    "cyberrange/attacker:latest": frozenset(
        {"hydra_ssh.sh", "nmap_scan.sh", "sqlmap_sqli.sh", "sqli_probe.sh", "syn_flood.sh"}
    ),
    MSF_IMAGE: frozenset({"msf_ssh_login.sh"}),
}

ATTACK_ARG_NAME_RE = re.compile(r"^[a-z][a-z0-9-]{0,19}$")
# Values become one argv element (`--key value`) and msf_ssh_login.sh interpolates
# them into an msfconsole command, so forbid shell/console metacharacters.
ATTACK_ARG_VALUE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/?=&%+@~,-]{0,199}$")
ATTACK_KEYS_MAX = 16
ATTACK_DESTINATION_KEYS = frozenset({"target", "url", "rhost", "rhosts", "host"})
MITRE_RE = re.compile(r"^T\d{4}(\.\d{3})?$")
MANAGED_CHECK_PORTS = frozenset({22, 80, 5000})
WEBAPP_IMAGE = "cyberrange/webapp:latest"
HTTP_CHECK_PORTS = frozenset({80, 5000})
HTTP_OK_PATHS = frozenset({"/", "/about", "/health"})
HTTP_EXPLOIT_PATHS = frozenset({"/products"})
ATTACKER_SHELLS = frozenset({"/bin/sh", "/bin/bash"})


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


def _managed_attacker_images(msf_enabled: bool) -> frozenset[str]:
    images = {IMAGES[NodeKind.ATTACKER]}
    if msf_enabled:
        images.add(MSF_IMAGE)
    return frozenset(images)


def _supports_attacker(node: Node, msf_enabled: bool) -> bool:
    """An attacker node is the only source of attack traffic, so keep it operator-only."""
    if node.image not in _managed_attacker_images(msf_enabled):
        return False
    if node.student_access or node.console.type not in {ConsoleType.NONE, ConsoleType.SHELL}:
        return False
    if node.console.type == ConsoleType.SHELL and (
        node.console.user is not None or node.console.shell not in ATTACKER_SHELLS
    ):
        return False
    if node.exec or node.env:
        return False
    if not node.interfaces or any(interface.ip is None for interface in node.interfaces):
        return False
    return all(
        ip_interface(interface.ip).version == 4
        for interface in node.interfaces
        if interface.ip is not None
    )


def _sandbox_subnets(topo: Topology) -> list[IPv4Network]:
    subnets: list[IPv4Network] = []
    for network in topo.networks:
        if not network.subnet:
            continue
        try:
            parsed = ip_network(network.subnet)
        except ValueError:
            continue
        if isinstance(parsed, IPv4Network):
            subnets.append(parsed)
    return subnets


def _destination_inside_sandbox(value: str | int, subnets: list[IPv4Network]) -> bool:
    """Attack destinations must be an address/URL inside a declared sandbox segment."""
    text = str(value)
    if "://" in text:
        host = urlsplit(text).hostname
        if host is None:
            return False
        try:
            address = IPv4Address(host)
        except ValueError:
            return False
        return any(address in subnet for subnet in subnets)
    try:
        network = IPv4Network(text, strict=False)
    except ValueError:
        return False
    return any(network.subnet_of(subnet) for subnet in subnets)


def _supports_attack(attack: AttackDef, nodes: dict[str, Node], subnets: list[IPv4Network]) -> bool:
    source = nodes.get(attack.source)
    if source is None or source.kind != NodeKind.ATTACKER:
        return False
    if attack.script not in ATTACK_SCRIPTS.get(source.image, frozenset()):
        return False
    if attack.mitre is not None and MITRE_RE.fullmatch(attack.mitre) is None:
        return False
    if len(attack.args) > ATTACK_KEYS_MAX:
        return False
    for key, value in attack.args.items():
        if ATTACK_ARG_NAME_RE.fullmatch(key) is None:
            return False
        if ATTACK_ARG_VALUE_RE.fullmatch(str(value)) is None:
            return False
        if isinstance(value, int) and not 0 <= value <= 86_400:
            return False
        if key in ATTACK_DESTINATION_KEYS and not _destination_inside_sandbox(value, subnets):
            return False
    return True


def _supports_defense(
    defense: DefenseConfig | None, nodes: dict[str, Node], attacker_images: frozenset[str]
) -> bool:
    if defense is None:
        return True
    return _supports_check(defense.sla, nodes, attacker_images) and _supports_check(
        defense.defense, nodes, attacker_images
    )


def _supports_http_check(
    check: CheckSpec, nodes: dict[str, Node], attacker_images: frozenset[str]
) -> bool:
    if (
        check.kind not in {CheckKind.HTTP_OK, CheckKind.HTTP_EXPLOIT}
        or check.port not in HTTP_CHECK_PORTS
        or check.protocol != "tcp"
        or check.command is not None
    ):
        return False
    if check.kind == CheckKind.HTTP_OK:
        if (
            check.path not in HTTP_OK_PATHS
            or check.query is not None
            or check.forbidden_regex is not None
            or (check.expect_regex is not None and len(check.expect_regex) > 128)
        ):
            return False
    elif (
        check.path not in HTTP_EXPLOIT_PATHS
        or not check.query
        or check.query.strip() != check.query
        or len(check.query) > 512
        or check.forbidden_regex != r"CR\{"
        or check.expect_regex is not None
    ):
        return False
    source = nodes.get(check.source) if check.source else None
    if source is None or source.student_access:
        return False
    if check.kind == CheckKind.HTTP_OK:
        if source.kind != NodeKind.HOST or source.console.type != ConsoleType.NONE:
            return False
    elif source.kind != NodeKind.ATTACKER or source.image not in attacker_images:
        return False
    elif source.console.type != ConsoleType.NONE:
        return False
    try:
        target = IPv4Address(check.target or "")
    except ValueError:
        return False
    segments = {interface.network for interface in source.interfaces if interface.ip}
    for node in nodes.values():
        if node.kind != NodeKind.SERVER or node.image != WEBAPP_IMAGE:
            continue
        for interface in node.interfaces:
            if (
                interface.network in segments
                and interface.ip is not None
                and interface.ip.partition("/")[0] == str(target)
            ):
                return True
    return False


def _supports_check(
    check: CheckSpec, nodes: dict[str, Node], attacker_images: frozenset[str]
) -> bool:
    if check.kind in {CheckKind.PING, CheckKind.PING_BLOCKED}:
        return True
    if check.kind in {CheckKind.HTTP_OK, CheckKind.HTTP_EXPLOIT}:
        return _supports_http_check(check, nodes, attacker_images)
    if (
        check.kind not in {CheckKind.PORT_OPEN, CheckKind.PORT_CLOSED}
        or check.port not in MANAGED_CHECK_PORTS
        or check.protocol != "tcp"
        or check.expect_regex is not None
        or check.forbidden_regex is not None
    ):
        return False
    source = nodes.get(check.source) if check.source else None
    if source is None or source.student_access:
        return False
    if source.kind == NodeKind.HOST:
        if source.console.type != ConsoleType.NONE:
            return False
    elif source.kind == NodeKind.ATTACKER:
        if source.image not in attacker_images or source.console.type != ConsoleType.NONE:
            return False
    else:
        return False
    if not check.target:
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
    msf_enabled: bool = False,
) -> bool:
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
    attacker_images = _managed_attacker_images(msf_enabled)
    for node in topo.nodes:
        if node.kind == NodeKind.ATTACKER:
            if not _supports_attacker(node, msf_enabled):
                return False
        elif node.kind == NodeKind.SERVER and node.image == WEBAPP_IMAGE:
            # A managed web-service A/D lab: only valid together with a defense block.
            if topo.defense is None or node.exec or node.env or node.files:
                return False
        elif IMAGES.get(node.kind) != node.image or node.exec or node.env:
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
    subnets = _sandbox_subnets(topo)
    if any(not _supports_attack(attack, nodes, subnets) for attack in topo.attacks):
        return False
    if not _supports_defense(topo.defense, nodes, attacker_images):
        return False
    for challenge in topo.challenges:
        injection = challenge.flag.inject if challenge.flag is not None else None
        if injection is not None:
            target = nodes.get(injection.node)
            artifact_path = rf"/home/student/\.?ctf-{challenge.key}\.[a-z0-9]{{1,8}}"
            host_ok = (
                target is not None
                and target.kind == NodeKind.HOST
                and not target.interfaces
                and target.student_access
                and target.console.type == ConsoleType.SHELL
                and re.fullmatch(artifact_path, injection.path) is not None
            )
            webapp_ok = (
                target is not None
                and target.kind == NodeKind.SERVER
                and target.image == WEBAPP_IMAGE
                and target.student_access
                and target.console.type == ConsoleType.SHELL
                and injection.path == "/app/data/flag.txt"
            )
            if not (host_ok or webapp_ok):
                return False
        if challenge.type == "check":
            if challenge.check is None or any(
                not _supports_check(check, nodes, attacker_images)
                for check in [challenge.check, *challenge.hidden_checks]
            ):
                return False
        elif challenge.type != "flag":
            return False
    return True


def supports_configured_runtime(topo: Topology) -> bool:
    return supports_runtime(
        topo,
        network_driver=settings.network_driver,
        desktop_enabled=settings.desktop_enabled,
        vm_enabled=settings.vm_enabled,
        vpn_endpoint=settings.vpn_public_host if settings.vpn_enabled else None,
        msf_enabled=settings.msf_enabled,
    )
