"""Fallback driver: mỗi segment = 1 Docker network `internal: true`, thao tác qua Docker SDK.

Dùng khi worker KHÔNG có quyền netlink/netns trên host thật (Docker Desktop trên
Windows/macOS, WSL2 dùng Docker Desktop). Bật bằng `CR_NETWORK_DRIVER=docker`.
Chỉ để dev UI/API — KHÔNG dùng cho demo chấm điểm (xem docs/11-deployment.md §4).

Ánh xạ sang interface NetworkDriver:
  create_segment -> `docker network create --internal -d macvlan --subnet <subnet>`
                    tên network = tên bridge (cb<sid6><idx>), label cyberrange.*
  attach         -> `docker network disconnect none <ctr>` (lần đầu) rồi
                    `docker network connect --ip <ip> --driver-opt
                     com.docker.network.endpoint.ifname=<ethN> <net> <ctr>`
  add_route      -> `docker exec --privileged -u 0 <ctr> ip route replace <dst> via <gw>`
  delete_segment -> `docker network rm`;  delete_link: no-op (Docker tự dọn endpoint)
  mirror_to      -> NetworkError (không có veth host-side để gắn tc mirred)

Các quyết định thiết kế (đã kiểm chứng trên Docker 29.1, kernel 6.8):
  * Docker driver mặc định là **macvlan** (parent = dummy interface Docker tự tạo khi
    `--internal`), KHÔNG phải bridge: với bridge + internal, Docker thêm chain
    DOCKER-INTERNAL (`-i br ! -d <subnet> -j DROP`), và vì host bật br_netfilter nên
    gói định tuyến h1 -> r1 (dst thuộc subnet khác) đi qua bridge bị DROP -> topology
    nhiều subnet không ping xuyên router được. macvlan chuyển frame giữa các endpoint
    ngay trong driver (không qua bridge/netfilter), host cũng không nói chuyện được với
    endpoint macvlan. `CR_DOCKER_NET_DRIVER=bridge` để dùng bridge nếu môi trường không
    có macvlan (chỉ chạy được topology 1 subnet khi br_netfilter bật).
  * KHÔNG chỉ định gateway cho IPAM: network internal trên Docker >= 28 không giữ chỗ
    gateway -> mọi IP trong YAML (kể cả .1 của router, cả /30) đều gán được. Docker cũ
    hơn có thể tự giữ .1 -> báo lỗi rõ ở `attach`.
  * Interface tên `ethN` theo YAML nhờ driver-opt `com.docker.network.endpoint.ifname`
    (Docker >= 28). Docker cũ bỏ qua option này và tự đặt eth0, eth1... theo thứ tự connect.
  * Route: không có netns -> dùng `docker exec --privileged` (chỉ process `ip` ngắn hạn đó
    có full capability; container vẫn cap_drop ALL + no-new-privileges). Cần lệnh `ip`
    (busybox hoặc iproute2) trong image.
  * Docker không cho 2 network có subnet chồng lấn -> 2 sandbox cùng topology KHÔNG chạy
    song song được với driver này (báo lỗi rõ, nói network nào đang chiếm subnet).
  * Không đụng iptables/CR-FORWARD (logic đó riêng cho linux-bridge): cô lập dựa vào
    `internal: true` + macvlan.
"""

from __future__ import annotations

import ipaddress
import logging
import os
import threading

from .. import naming
from ..exceptions import NetworkError
from .base import NetworkDriver

log = logging.getLogger(__name__)

IFNAME_OPT = "com.docker.network.endpoint.ifname"
LABEL_SEGMENT = "cyberrange.segment"
SUPPORTED_DOCKER_DRIVERS = ("macvlan", "bridge")
# bridge: KHÔNG đặt com.docker.network.bridge.name=cb... — trùng prefix với linux-bridge
# driver -> rule `CR-FORWARD -i cb+ -j DROP` chặn mất, và `crange cleanup` (linux-bridge)
# có thể `ip link del` nhầm bridge của Docker. inhibit_ipv4: host không có IP trên bridge.
BRIDGE_OPTIONS = {"com.docker.network.bridge.inhibit_ipv4": "true"}


class DockerNetworkDriver(NetworkDriver):
    manage_firewall = False  # engine.cleanup_orphans: không dọn rule CR-FORWARD

    def __init__(self, client=None, docker_driver: str | None = None) -> None:
        if client is None:
            import docker

            client = docker.from_env()
        self.client = client
        self.docker_driver = (
            docker_driver or os.environ.get("CR_DOCKER_NET_DRIVER") or "macvlan"
        ).strip()
        if self.docker_driver not in SUPPORTED_DOCKER_DRIVERS:
            raise ValueError(
                f"CR_DOCKER_NET_DRIVER={self.docker_driver!r} không hỗ trợ "
                f"(chọn {' | '.join(SUPPORTED_DOCKER_DRIVERS)})"
            )
        self._lock = threading.Lock()
        # Segment chưa tạo được vì YAML không khai báo subnet: tạo ở lần attach đầu tiên
        # có IP (subnet suy ra từ IP/prefix). {bridge: sandbox_id}
        self._pending: dict[str, str | None] = {}
        self._warn_old_docker()

    # ------------------------------------------------------------------ #
    # Helpers
    # ------------------------------------------------------------------ #
    def _warn_old_docker(self) -> None:
        try:
            major = int(str(self.client.version().get("Version", "0")).split(".")[0])
        except Exception:  # noqa: BLE001 - chỉ để cảnh báo, không chặn
            return
        if major < 28:
            log.warning(
                "Docker %s < 28: không hỗ trợ %s -> tên interface trong container do Docker "
                "tự đặt (eth0, eth1... theo thứ tự connect), có thể lệch với YAML",
                major,
                IFNAME_OPT,
            )

    def _get_network(self, name: str):
        from docker.errors import NotFound

        try:
            return self.client.networks.get(name)
        except NotFound:
            return None

    @staticmethod
    def _subnet_of(network) -> str | None:
        cfg = (network.attrs.get("IPAM") or {}).get("Config") or []
        return cfg[0].get("Subnet") if cfg else None

    def _overlapping(self, subnet: str) -> list[str]:
        """Tên các Docker network đang dùng subnet chồng lấn (để báo lỗi dễ hiểu)."""
        want = ipaddress.ip_network(subnet, strict=False)
        out = []
        for n in self.client.networks.list():
            for cfg in (n.attrs.get("IPAM") or {}).get("Config") or []:
                try:
                    if want.overlaps(ipaddress.ip_network(cfg.get("Subnet", ""), strict=False)):
                        sb = (n.attrs.get("Labels") or {}).get(naming.LABEL_SANDBOX)
                        out.append(f"{n.name} (sandbox {sb})" if sb else n.name)
                except ValueError:
                    continue
        return out

    def _create_network(self, name: str, subnet: str, sandbox_id: str | None):
        """Tạo Docker network internal. Idempotent nếu đã có network cùng tên + subnet."""
        from docker.errors import APIError
        from docker.types import IPAMConfig, IPAMPool

        subnet = str(ipaddress.ip_network(subnet, strict=False))
        existing = self._get_network(name)
        if existing is not None:
            labels = existing.attrs.get("Labels") or {}
            owner = labels.get(naming.LABEL_SANDBOX)
            if labels.get(naming.LABEL_MANAGED) != "true" or owner != sandbox_id:
                # Trùng sid6 giữa 2 sandbox (docs/04 §2): KHÔNG dùng chung network của người khác.
                raise NetworkError(
                    f"Docker network {name} đang thuộc sandbox {owner}, không phải {sandbox_id} "
                    "(trùng 6 ký tự đầu sandbox id)"
                )
            if self._subnet_of(existing) == subnet:
                return existing
            raise NetworkError(
                f"Docker network {name} đã tồn tại với subnet {self._subnet_of(existing)} "
                f"(cần {subnet}) — sandbox cũ chưa dọn? Chạy `crange down <id>`."
            )
        labels = naming.labels(sandbox_id) if sandbox_id else {naming.LABEL_MANAGED: "true"}
        labels[LABEL_SEGMENT] = name
        try:
            return self.client.networks.create(
                name,
                driver=self.docker_driver,
                internal=True,  # không NAT, không default route, không ra Internet/host
                # Không truyền gateway: network internal (Docker >= 28) không giữ chỗ gateway
                # -> .1 của router trong YAML vẫn gán được.
                ipam=IPAMConfig(pool_configs=[IPAMPool(subnet=subnet)]),
                options=dict(BRIDGE_OPTIONS) if self.docker_driver == "bridge" else {},
                labels=labels,
            )
        except APIError as exc:
            if "overlap" in str(exc).lower():
                users = ", ".join(self._overlapping(subnet)) or "network Docker khác"
                raise NetworkError(
                    f"Docker từ chối subnet {subnet} cho segment {name}: chồng lấn với {users}. "
                    "Driver docker không cho 2 network trùng subnet -> 2 sandbox dựng từ cùng "
                    "topology KHÔNG chạy song song được. `crange down` sandbox kia, hoặc dùng "
                    "CR_NETWORK_DRIVER=linux-bridge."
                ) from exc
            raise NetworkError(f"Tạo Docker network {name} ({subnet}) lỗi: {exc}") from exc

    def _ensure_network(self, bridge: str, ip_cidr: str | None):
        with self._lock:
            if bridge in self._pending:
                if not ip_cidr:
                    raise NetworkError(
                        f"Segment {bridge} không khai báo subnet và interface đầu tiên không có "
                        "IP -> driver docker không biết subnet để tạo network. Thêm `subnet` "
                        "cho network trong YAML."
                    )
                subnet = str(ipaddress.ip_interface(ip_cidr).network)
                net = self._create_network(bridge, subnet, self._pending[bridge])
                del self._pending[bridge]
                return net
            net = self._get_network(bridge)
            if net is None:
                raise NetworkError(f"Docker network {bridge} chưa được tạo (create_segment?)")
            return net

    def _container(self, container: str | None):
        if not container:
            raise NetworkError(
                "Driver docker cần id/tên container (tham số `container`) — engine cũ?"
            )
        return self.client.containers.get(container)

    def _detach_from_none(self, ctr) -> None:
        """Container tạo với network_mode=none phải rời network `none` trước, nếu không
        Docker báo: 'container cannot be connected to multiple networks with one of the
        networks in private (none) mode'."""
        nets = (ctr.attrs.get("NetworkSettings") or {}).get("Networks") or {}
        if "none" in nets:
            self.client.api.disconnect_container_from_network(ctr.id, "none")

    @staticmethod
    def _exec_privileged(ctr, argv: list[str]) -> None:
        # privileged chỉ áp cho process exec này (container vẫn cap_drop ALL); user 0 vì image
        # có thể đặt USER không phải root -> không giữ được capability.
        res = ctr.exec_run(argv, privileged=True, user="0")
        if res.exit_code != 0:
            out = (res.output or b"").decode(errors="replace").strip()
            raise NetworkError(
                f"{ctr.name}: `{' '.join(argv)}` lỗi (exit {res.exit_code}): {out[-300:]}"
            )

    # ------------------------------------------------------------------ #
    # Segment
    # ------------------------------------------------------------------ #
    def create_segment(
        self, bridge: str, *, subnet: str | None = None, sandbox_id: str | None = None
    ) -> None:
        with self._lock:
            if bridge in self._pending and self._pending[bridge] != sandbox_id:
                raise NetworkError(f"Segment {bridge} đang thuộc sandbox khác")
            if subnet is None:
                self._pending[bridge] = sandbox_id
                return
            self._create_network(bridge, subnet, sandbox_id)
        log.debug("Docker network %s (%s, %s) ready", bridge, self.docker_driver, subnet)

    def delete_segment(self, bridge: str, *, sandbox_id: str | None = None) -> None:
        from docker.errors import NotFound

        with self._lock:
            if sandbox_id is None or self._pending.get(bridge) == sandbox_id:
                self._pending.pop(bridge, None)
        net = self._get_network(bridge)
        if net is None:
            return
        try:
            net.reload()
            labels = net.attrs.get("Labels") or {}
            if labels.get(naming.LABEL_MANAGED) != "true" or (
                sandbox_id is not None and labels.get(naming.LABEL_SANDBOX) != sandbox_id
            ):
                return
            # Thường đã rỗng (engine xóa container trước); còn endpoint thì gỡ cưỡng bức.
            for cid in (net.attrs.get("Containers") or {}).keys():
                try:
                    self.client.api.disconnect_container_from_network(cid, net.id, force=True)
                except NotFound:
                    pass
            net.remove()
        except NotFound:
            return

    # ------------------------------------------------------------------ #
    # Interface
    # ------------------------------------------------------------------ #
    def attach(
        self,
        *,
        bridge: str | None,
        container_pid: int,
        host_ifname: str,
        container_ifname: str,
        ip_cidr: str | None,
        container: str | None = None,
        sandbox_id: str | None = None,
    ) -> None:
        from docker.errors import APIError

        if bridge is None:
            raise NetworkError(
                f"Driver docker không hỗ trợ interface thụ động không gắn segment ({host_ifname}, "
                "dùng cho IDS) — IDS cần CR_NETWORK_DRIVER=linux-bridge"
            )
        ctr = self._container(container)
        net = self._ensure_network(bridge, ip_cidr)
        ip = None
        if ip_cidr:
            iface = ipaddress.ip_interface(ip_cidr)
            subnet = self._subnet_of(net)
            if subnet and iface.network != ipaddress.ip_network(subnet):
                raise NetworkError(
                    f"{container_ifname}={ip_cidr} không khớp subnet {subnet} của segment {bridge}"
                    " (Docker luôn gán prefix theo subnet của network)"
                )
            ip = str(iface.ip)
        self._detach_from_none(ctr)
        try:
            net.connect(ctr.id, ipv4_address=ip, driver_opt={IFNAME_OPT: container_ifname})
        except APIError as exc:
            hint = ""
            if "already in use" in str(exc).lower():
                hint = (
                    f" — IP {ip} đã bị chiếm trong {bridge}: trùng IP trong YAML, hoặc Docker "
                    "(< 28) đã giữ địa chỉ này làm gateway của IPAM"
                )
            raise NetworkError(
                f"Gắn {ctr.name}:{container_ifname} vào {bridge} lỗi: {exc}{hint}"
            ) from exc
        if not ip:
            # IPAM của Docker luôn cấp 1 IP; YAML không có IP -> gỡ đi cho đúng ý instructor.
            self._exec_privileged(ctr, ["ip", "-4", "addr", "flush", "dev", container_ifname])

    def delete_link(self, host_ifname: str, *, sandbox_id: str | None = None) -> None:
        return None  # không có veth host-side do ta quản lý; Docker tự dọn endpoint

    # ------------------------------------------------------------------ #
    # Routing
    # ------------------------------------------------------------------ #
    def add_route(
        self, *, container_pid: int, dst: str, via: str, container: str | None = None
    ) -> None:
        target = "default" if dst == "default" else str(ipaddress.ip_network(dst, strict=False))
        ctr = self._container(container)
        # "replace": chạy lại không lỗi EEXIST (giống linux-bridge driver).
        self._exec_privileged(ctr, ["ip", "route", "replace", target, "via", via])

    # ------------------------------------------------------------------ #
    def mirror_to(self, *, source_ifnames: list[str], target_ifname: str) -> None:
        raise NetworkError(
            "Driver docker không hỗ trợ mirror traffic sang IDS (cần tc mirred trên veth "
            "host-side, Docker không lộ ra) — topology có monitoring.ids phải dùng "
            "CR_NETWORK_DRIVER=linux-bridge"
        )

    def list_managed(self, sandbox_id: str | None = None) -> dict[str, list[str]]:
        flt = {"label": [f"{naming.LABEL_MANAGED}=true"]}
        if sandbox_id is not None:
            flt["label"].append(f"{naming.LABEL_SANDBOX}={sandbox_id}")
        names = {n.name for n in self.client.networks.list(filters=flt)}
        with self._lock:
            names.update(
                name
                for name, owner in self._pending.items()
                if sandbox_id is None or owner == sandbox_id
            )
        return {
            "bridges": sorted(n for n in names if n.startswith(naming.BRIDGE_PREFIX)),
            "veths": [],
        }
