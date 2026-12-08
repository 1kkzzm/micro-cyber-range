"""Validate ngữ nghĩa (những gì pydantic không tự kiểm được).

Mỗi rule là một hàm nhỏ `_rule_xxx(topo) -> list[str]` để dễ test riêng lẻ.
Thêm rule mới: viết hàm + thêm vào RULES + viết test trong tests/test_validator.py.
"""

from __future__ import annotations

import ipaddress
from collections import Counter
from collections.abc import Callable
from pathlib import Path

from .resources import effective_memory
from .schema import CheckKind, NodeKind, Topology

Rule = Callable[[Topology], list[str]]


def _dupes(items: list[str]) -> list[str]:
    return [k for k, c in Counter(items).items() if c > 1]


def _rule_unique_names(t: Topology) -> list[str]:
    errs = [f"Trùng tên node: {d}" for d in _dupes([n.name for n in t.nodes])]
    errs += [f"Trùng tên network: {d}" for d in _dupes([n.name for n in t.networks])]
    errs += [f"Trùng key challenge: {d}" for d in _dupes([c.key for c in t.challenges])]
    errs += [f"Trùng key attack: {d}" for d in _dupes([a.key for a in t.attacks])]
    return errs


def _rule_interface_refs(t: Topology) -> list[str]:
    nets = {n.name for n in t.networks}
    errs: list[str] = []
    for node in t.nodes:
        for d in _dupes([i.name for i in node.interfaces]):
            errs.append(f"Node {node.name}: trùng interface {d}")
        for iface in node.interfaces:
            if iface.network not in nets:
                errs.append(
                    f"Node {node.name}.{iface.name}: network '{iface.network}' không tồn tại"
                )
    return errs


def _rule_ip_in_subnet_and_unique(t: Topology) -> list[str]:
    """IP phải nằm trong subnet (nếu khai báo) và không trùng trong cùng network."""
    errs: list[str] = []
    seen: dict[str, dict[str, str]] = {}
    subnets = {n.name: ipaddress.ip_network(n.subnet) for n in t.networks if n.subnet}
    for node in t.nodes:
        for iface in node.interfaces:
            if iface.ip is None:
                continue
            ipi = ipaddress.ip_interface(iface.ip)
            net = subnets.get(iface.network)
            if net is not None and ipi.ip not in net:
                errs.append(f"{node.name}.{iface.name}: {ipi.ip} không thuộc {net}")
            elif net is not None and not ipi.network.subnet_of(net):
                errs.append(f"{node.name}.{iface.name}: prefix {ipi.network} vượt phạm vi {net}")
            owner = seen.setdefault(iface.network, {}).get(str(ipi.ip))
            if owner:
                errs.append(
                    f"IP {ipi.ip} bị trùng giữa {owner} và {node.name} trên {iface.network}"
                )
            seen[iface.network][str(ipi.ip)] = node.name
    return errs


def _rule_subnets_do_not_overlap(topo: Topology) -> list[str]:
    errors: list[str] = []
    networks = sorted(
        ((net.name, ipaddress.ip_network(net.subnet)) for net in topo.networks if net.subnet),
        key=lambda item: (item[1].version, int(item[1].network_address), item[1].prefixlen),
    )
    name = ""
    covering = None
    for next_name, network in networks:
        if covering is not None and network.overlaps(covering):
            errors.append(f"Subnet {next_name} ({network}) chồng lấn {name} ({covering})")
        else:
            name, covering = next_name, network
    return errors


def _rule_node_refs(t: Topology) -> list[str]:
    """Mọi tham chiếu tới node (traffic.from, attacks.from, checks...) phải tồn tại."""
    names = {n.name for n in t.nodes}
    errs: list[str] = []
    for tr in t.traffic:
        if tr.source not in names:
            errs.append(f"traffic {tr.name}: node nguồn '{tr.source}' không tồn tại")
    for atk in t.attacks:
        if atk.source not in names:
            errs.append(f"attack {atk.key}: node nguồn '{atk.source}' không tồn tại")
        elif t.node(atk.source).kind != NodeKind.ATTACKER:
            errs.append(f"attack {atk.key}: node '{atk.source}' phải có kind=attacker")
    for ch in t.challenges:
        if ch.flag and ch.flag.inject and ch.flag.inject.node not in names:
            errs.append(f"challenge {ch.key}: node inject '{ch.flag.inject.node}' không tồn tại")
        for check in [ch.check, *ch.hidden_checks]:
            if check is None:
                continue
            for ref in (check.source, check.node):
                if ref and ref not in names:
                    errs.append(f"challenge {ch.key}: node '{ref}' không tồn tại")
    return errs


def _rule_challenge_shape(t: Topology) -> list[str]:
    errs: list[str] = []
    for ch in t.challenges:
        if ch.hidden_checks and ch.type != "check":
            errs.append(f"challenge {ch.key}: hidden_checks cần type=check")
        if ch.type == "flag" and ch.flag is None:
            errs.append(f"challenge {ch.key}: type=flag cần khối 'flag'")
        if ch.type == "check" and ch.check is None:
            errs.append(f"challenge {ch.key}: type=check cần khối 'check'")
    return errs


def _rule_ids(t: Topology) -> list[str]:
    ids = t.monitoring.ids
    if ids is None:
        return []
    errs: list[str] = []
    names = {n.name for n in t.nodes}
    if ids.node not in names:
        return [f"monitoring.ids.node '{ids.node}' không tồn tại"]
    if t.node(ids.node).kind != NodeKind.IDS:
        errs.append(f"monitoring.ids.node '{ids.node}' phải có kind=ids")
    nets = {n.name for n in t.networks}
    errs += [f"monitoring.ids.networks: '{n}' không tồn tại" for n in ids.networks if n not in nets]
    return errs


def _rule_vm_nodes(t: Topology) -> list[str]:
    """Node `kind: vm` (A18): mọi thao tác kiểu `docker exec`/`put_archive` chạy trong container QEMU,
    KHÔNG chạy trong guest -> chặn các tính năng dựa vào chúng để instructor không bị lừa."""
    errs: list[str] = []
    vms = {n.name for n in t.nodes if n.kind == NodeKind.VM}
    for node in t.nodes:
        if node.vm is not None and node.kind != NodeKind.VM:
            errs.append(f"Node {node.name}: khối 'vm' chỉ dùng cho kind=vm")
        if node.kind == NodeKind.VM and (node.files or node.exec):
            errs.append(
                f"Node {node.name} (kind=vm): không hỗ trợ files/exec — chúng chạy trong container "
                "QEMU chứ không phải trong guest"
            )
    for tr in t.traffic:
        if tr.source in vms:
            errs.append(f"traffic {tr.name}: node nguồn '{tr.source}' là VM (chưa hỗ trợ)")
    for ch in t.challenges:
        refs = [ch.flag.inject.node] if ch.flag and ch.flag.inject else []
        for check in [ch.check, *ch.hidden_checks]:
            if check:
                refs += [r for r in (check.source, check.node) if r]
        for ref in refs:
            if ref in vms:
                errs.append(f"challenge {ch.key}: node '{ref}' là VM (flag/check chưa hỗ trợ VM)")
    return errs


MAX_MEMORY = 2560 * 1024**2


def _rule_routes_reachable(topo: Topology) -> list[str]:
    errors: list[str] = []
    for node in topo.nodes:
        interfaces = [ipaddress.ip_interface(i.ip) for i in node.interfaces if i.ip]
        for index, route in enumerate(node.routes):
            where = f"{node.name}.routes[{index}]"
            try:
                destination = ipaddress.ip_network(
                    "0.0.0.0/0" if route.dst == "default" else route.dst, strict=False
                )
            except ValueError:
                errors.append(f"{where}.dst: CIDR không hợp lệ")
                continue
            hop = ipaddress.ip_address(route.via)
            if destination.version != 4 or hop.version != 4:
                errors.append(f"{where}: route tĩnh hiện chỉ hỗ trợ IPv4")
            elif any(hop == iface.ip for iface in interfaces) or not any(
                hop in iface.network for iface in interfaces
            ):
                errors.append(f"{where}.via: {hop} phải nằm trên mạng trực tiếp và khác IP node")
    return errors


def _rule_resource_budget(topo: Topology) -> list[str]:
    limits = [effective_memory(node, topo.resources_for(node)) for node in topo.nodes]
    errors = [] if sum(limits) <= MAX_MEMORY else ["Tổng giới hạn RAM vượt 2560 MiB"]
    if any(limit < 6 * 1024**2 for limit in limits):
        errors.append("Giới hạn RAM Docker phải từ 6 MiB mỗi node")
    return errors


def _rule_router_interfaces(topo: Topology) -> list[str]:
    return [
        f"{node.name}: router phải có ít nhất 2 interface"
        for node in topo.nodes
        if node.kind == NodeKind.ROUTER and len(node.interfaces) < 2
    ]


def _rule_defense(t: Topology) -> list[str]:
    """Round-based blue-team config must reference declared attacks and probes."""
    defense = t.defense
    if defense is None:
        return []
    errors: list[str] = []
    names = {node.name for node in t.nodes}
    attack_keys = [attack.key for attack in t.attacks]
    for key in defense.attack_keys:
        if key not in attack_keys:
            errors.append(f"defense.attack_keys: attack '{key}' không tồn tại")
    if len(set(defense.attack_keys)) != len(defense.attack_keys):
        errors.append("defense.attack_keys: không được trùng attack")
    for label, check in (("sla", defense.sla), ("defense", defense.defense)):
        if check.source and check.source not in names:
            errors.append(f"defense.{label}: node '{check.source}' không tồn tại")
    if defense.sla.source and defense.sla.source == defense.defense.source:
        errors.append("defense.sla và defense.defense phải dùng hai máy khác nhau")
    if defense.sla.kind not in {CheckKind.PING, CheckKind.PORT_OPEN, CheckKind.HTTP_OK}:
        errors.append(f"defense.sla: kind '{defense.sla.kind}' không dùng để kiểm SLA")
    if defense.defense.kind not in {
        CheckKind.PING_BLOCKED,
        CheckKind.PORT_CLOSED,
        CheckKind.ATTACK_BLOCKED,
        CheckKind.HTTP_EXPLOIT,
    }:
        errors.append(
            f"defense.defense: kind '{defense.defense.kind}' không dùng để kiểm phòng thủ"
        )
    return errors


def validate_assets(topo: Topology, base_dir: Path) -> list[str]:
    errors: list[str] = []
    root = base_dir.resolve()
    for node in topo.nodes:
        for mount in node.files:
            source = Path(mount.src)
            try:
                path = (root / source).resolve()
                valid = not source.is_absolute() and path.is_relative_to(root) and path.is_file()
            except (OSError, ValueError, RuntimeError):
                valid = False
            if not valid:
                errors.append(f"{node.name}.files: {mount.src} không có trong bundle")
    return errors


RULES: list[Rule] = [
    _rule_unique_names,
    _rule_interface_refs,
    _rule_subnets_do_not_overlap,
    _rule_ip_in_subnet_and_unique,
    _rule_node_refs,
    _rule_challenge_shape,
    _rule_ids,
    _rule_vm_nodes,
    _rule_routes_reachable,
    _rule_router_interfaces,
    _rule_resource_budget,
    _rule_defense,
]


def validate_semantics(topo: Topology) -> list[str]:
    errors: list[str] = []
    for rule in RULES:
        errors.extend(rule(topo))
    return errors
