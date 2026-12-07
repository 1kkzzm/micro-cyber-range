"""Manage one WireGuard link over the worker's host-network socket."""

from __future__ import annotations

import json
import subprocess
from contextlib import contextmanager
from ipaddress import IPv4Interface
from uuid import uuid4

from docker.errors import NotFound

from app.services import vpn_keys
from orchestrator import naming
from orchestrator.state import NodeState, SandboxState, WireGuardState
from orchestrator.topology.schema import Node, NodeKind
from orchestrator.wireguard import MANAGED_PEER_IPV4, MANAGED_SERVER_IPV4


def _run(*args: str, fd: int | None = None, stdin: str | None = None) -> str:
    try:
        result = subprocess.run(  # noqa: S603 - argv is fixed tools and validated runtime data
            args,
            input=stdin,
            capture_output=True,
            text=True,
            timeout=12,
            pass_fds=() if fd is None else (fd,),
        )
    except (OSError, subprocess.TimeoutExpired):
        raise RuntimeError("WireGuard command could not run") from None
    if result.returncode:
        raise RuntimeError(f"WireGuard command failed ({args[0]})")
    return result.stdout.strip()


def _netns(fd: int) -> str:
    return f"/proc/self/fd/{fd}"


def _inside(fd: int, *args: str, stdin: str | None = None) -> str:
    return _run("nsenter", f"--net={_netns(fd)}", *args, fd=fd, stdin=stdin)


def _owned_node(runtime, sandbox_id: str, node: NodeState):
    container = runtime.get(node.container_id)
    labels = container.labels
    if (
        labels.get(naming.LABEL_SANDBOX) != sandbox_id
        or labels.get(naming.LABEL_NODE) != node.name
        or labels.get(naming.LABEL_KIND) != NodeKind.VPN
    ):
        raise RuntimeError("WireGuard container ownership does not match sandbox")
    return container


def _pid(container) -> int:
    container.reload()
    return int(container.attrs["State"].get("Pid") or 0)


@contextmanager
def _pin_netns(container, pid: int):
    with open(f"/proc/{pid}/ns/net", "rb") as namespace:
        if _pid(container) != pid:
            raise RuntimeError("WireGuard container changed during namespace lookup")
        yield namespace.fileno()


def _remove_tunnel(fd: int) -> None:
    devices = json.loads(_inside(fd, "ip", "-j", "link", "show", "type", "wireguard"))
    if any(device.get("ifname") == "wg0" for device in devices):
        _inside(fd, "ip", "link", "del", "dev", "wg0")


def deactivate(runtime, state: SandboxState) -> None:
    vpn = state.vpn
    if vpn is None:
        return
    node = state.nodes[vpn.node]
    if vpn.container_id != node.container_id:
        raise RuntimeError("WireGuard runtime metadata is stale")
    try:
        container = _owned_node(runtime, state.sandbox_id, node)
        pid = _pid(container)
        if pid:
            with _pin_netns(container, pid) as fd:
                _remove_tunnel(fd)
    except NotFound:
        pass
    state.vpn = None


def activate(runtime, state: SandboxState, spec: Node) -> None:
    node = state.nodes[spec.name]
    container = _owned_node(runtime, state.sandbox_id, node)
    if not node.pid or _pid(container) != node.pid:
        raise RuntimeError("WireGuard container is not the running generation")

    interface = spec.interfaces[0]
    subnet = str(IPv4Interface(interface.ip).network)
    generation = uuid4().hex
    server_key = vpn_keys.private_key(state.sandbox_id, generation, "server")
    client_key = vpn_keys.private_key(state.sandbox_id, generation, "client")
    client_public = _run("wg", "pubkey", stdin=client_key + "\n")

    with _pin_netns(container, node.pid) as fd:
        # The RTNL socket is opened in the host namespace. The link itself is
        # born inside the pinned container namespace and leaves no host link.
        _remove_tunnel(fd)
        _run("ip", "link", "add", "name", "wg0", "netns", _netns(fd), "type", "wireguard", fd=fd)
        try:
            _inside(
                fd,
                "wg",
                "set",
                "wg0",
                "private-key",
                "/dev/stdin",
                "listen-port",
                "0",
                "peer",
                client_public,
                "allowed-ips",
                f"{MANAGED_PEER_IPV4}/32",
                stdin=server_key + "\n",
            )
            _inside(fd, "ip", "address", "add", f"{MANAGED_SERVER_IPV4}/32", "dev", "wg0")
            result = runtime.exec(
                container, ["configure-vpn-firewall", interface.name, MANAGED_PEER_IPV4], timeout=10
            )
            if result.exit_code != 0:
                raise RuntimeError("WireGuard firewall did not apply")
            _inside(fd, "ip", "link", "set", "dev", "wg0", "up")
            _inside(fd, "ip", "route", "replace", f"{MANAGED_PEER_IPV4}/32", "dev", "wg0")
            port = int(_inside(fd, "wg", "show", "wg0", "listen-port"))
            public_key = _inside(fd, "wg", "show", "wg0", "public-key")
            if _pid(container) != node.pid:
                raise RuntimeError("WireGuard container restarted before ready")
            vpn = WireGuardState(
                node=spec.name,
                container_id=node.container_id,
                generation=generation,
                port=port,
                lab_subnet=subnet,
                server_public_key=public_key,
                client_key_tag=vpn_keys.key_tag(client_key),
            )
            vpn_keys.client_config(state.sandbox_id, vpn)
        except BaseException:
            _remove_tunnel(fd)
            raise
        state.vpn = vpn
