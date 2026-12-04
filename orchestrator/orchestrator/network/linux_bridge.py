"""Network driver mặc định: Linux bridge + veth, thao tác qua netlink (pyroute2).

Yêu cầu chạy với CAP_NET_ADMIN trên host netns và thấy được PID container
(Celery worker chạy `network_mode: host`, `pid: host` — xem docker-compose.yml).

Tham khảo lệnh `ip` tương đương (dùng để debug tay):
    ip link add cb1a2b3c00 type bridge stp_state 0 forward_delay 0 mcast_snooping 0
    echo 1 > /proc/sys/net/ipv6/conf/cb1a2b3c00/disable_ipv6
    ip link set cb1a2b3c00 up
    ip link add cv1a2b3c001 type veth peer name tv1a2b3c001
    ip link set cv1a2b3c001 master cb1a2b3c00 up
    ip link set tv1a2b3c001 netns <PID>
    nsenter -t <PID> -n ip link set tv1a2b3c001 name eth1
    nsenter -t <PID> -n ip addr add 10.0.12.1/30 dev eth1
    nsenter -t <PID> -n ip link set eth1 up
    nsenter -t <PID> -n ip route replace default via 10.0.12.2
"""

from __future__ import annotations

import contextlib
import ctypes
import errno
import hashlib
import ipaddress
import logging
import os
import re
import subprocess
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

from .. import naming
from ..exceptions import NetworkError
from . import firewall
from .base import NetworkDriver

log = logging.getLogger(__name__)

# Thuộc tính bridge áp dụng khi tạo (xem docs/04 §9 "Các bẫy đã biết"):
#   - stp_state=0 + forward_delay=0: port chuyển sang forwarding NGAY, không chờ ~30s.
#   - mcast_snooping=0: bridge flood multicast -> OSPF hello (224.0.0.5/6) tới được neighbor.
BRIDGE_ATTRS = {"br_stp_state": 0, "br_forward_delay": 0, "br_mcast_snooping": 0}
_OWNER_PREFIX = "cyberrange.sandbox="
_LINK_NAMES = {
    "bridge": re.compile(r"cb[0-9a-f]{8}"),
    "veth": re.compile(r"cv[0-9a-f]{9}"),
}


def _owned_link(link, kind: str, sandbox_id: str | None) -> bool:
    name = link.get_attr("IFLA_IFNAME")
    info = link.get_attr("IFLA_LINKINFO")
    if not info or info.get_attr("IFLA_INFO_KIND") != kind:
        return False
    alias = link.get_attr("IFLA_IFALIAS")
    if alias:
        return (
            alias.startswith(_OWNER_PREFIX)
            and (sandbox_id is None or alias == _OWNER_PREFIX + sandbox_id)
            and name.startswith(
                naming.BRIDGE_PREFIX if kind == "bridge" else naming.VETH_HOST_PREFIX
            )
        )
    # A legacy name can be listed for administrative cleanup, but cannot identify a tenant.
    return sandbox_id is None and bool(_LINK_NAMES[kind].fullmatch(name))


# Cách đưa bản sao traffic sang IDS (ORCH_IDS_MIRROR, setup.sh ghi vào .env):
#   - tc:   tc ingress + classifier + mirred trên veth của từng node (cần sch_ingress, act_mirred và
#           cls_matchall; thiếu matchall thì dùng cls_u32 `match u32 0 0` — vd kernel WSL2 5.15 không
#           có matchall nhưng có u32). IDS không là port của bridge -> không gửi ngược vào segment.
#   - hub:  dự phòng cho kernel thiếu ingress/mirred: bridge ageing_time=0 -> không học MAC, flood
#           mọi frame ra mọi port; veth của IDS thành 1 port của bridge.
#   - auto: thử tc, kernel không hỗ trợ thì chuyển sang hub (ghi cảnh báo).
IDS_MIRROR_MODES = ("auto", "tc", "hub")

# Classifier "khớp mọi frame" cho tc, theo thứ tự ưu tiên.
_TC_CLASSIFIERS = {"matchall": ("matchall",), "u32": ("u32", "match", "u32", "0", "0")}

# stderr của `tc` khi kernel thiếu qdisc/filter/action (khác với lỗi thao tác bình thường).
_TC_UNSUPPORTED = (
    "unknown",
    "not found",
    "no such file or directory",
    "operation not supported",
)


class TcUnsupportedError(NetworkError):
    """Kernel không có sch_ingress / classifier / act_mirred (hoặc thiếu lệnh `tc`)."""


# netns của CHÍNH thread đang chạy (/proc/self/ns/net là của main thread, có thể khác).
_THREAD_NETNS = "/proc/thread-self/ns/net"
_CLONE_NEWNET = 0x40000000  # <sched.h>; os.CLONE_NEWNET chỉ có từ Python 3.12


def _netns_path(container_pid: int) -> str:
    """Đường dẫn file netns của container (thấy được nhờ worker chạy `pid: host`)."""
    return f"/proc/{container_pid}/ns/net"


def _setns_net(fd: int) -> None:
    """setns(fd, CLONE_NEWNET) cho THREAD hiện tại (cần CAP_SYS_ADMIN)."""
    if hasattr(os, "setns"):  # Python >= 3.12
        os.setns(fd, _CLONE_NEWNET)
        return
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.setns(fd, _CLONE_NEWNET) != 0:
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err))


@contextlib.contextmanager
def _enter_netns(container_pid: int) -> Iterator[None]:
    """Đưa thread hiện tại vào netns của container; LUÔN trả về netns cũ khi ra.

    Vì sao không dùng `IPRoute(netns=...)`: pyroute2 0.9 fork() 1 process con để
    setns + mở socket rồi gửi fd về. Engine gọi driver từ ThreadPoolExecutor (và
    bên trong Celery worker) -> fork trong process đa luồng có thể deadlock ở con
    (DeprecationWarning của Python 3.12 cảnh báo đúng điều này).

    setns(CLONE_NEWNET) chỉ đổi netns của thread gọi, các thread khác vẫn ở host
    netns. Socket netlink gắn với netns tại thời điểm tạo, nên `IPRoute()` mở bên
    trong block này thao tác trên netns container.
    """
    try:
        target = os.open(_netns_path(container_pid), os.O_RDONLY)
    except (FileNotFoundError, ProcessLookupError) as exc:
        raise NetworkError(
            f"PID {container_pid} không thấy trong /proc: hoặc container đã thoát, "
            "hoặc Docker daemon chạy trong VM khác (vd: Docker Desktop trong WSL) "
            "nên PID của container không thuộc namespace này. Driver linux-bridge "
            "chỉ dùng được khi Docker chạy native trên cùng máy."
        ) from exc
    try:
        origin = os.open(_THREAD_NETNS, os.O_RDONLY)
        try:
            _setns_net(target)
            try:
                yield
            finally:
                try:
                    _setns_net(origin)
                except OSError as exc:
                    # Thread kẹt trong netns container: mọi IPRoute() sau đó trên thread
                    # này sẽ thao tác nhầm vào container -> không được nuốt lỗi.
                    log.critical("Không trả thread về netns gốc sau PID %s", container_pid)
                    raise NetworkError(
                        f"Không trả thread về netns gốc sau khi vào netns PID {container_pid}"
                    ) from exc
        finally:
            os.close(origin)
    finally:
        os.close(target)


def _disable_ipv6(ifname: str) -> None:
    """Tắt IPv6 trên interface phía host.

    Kernel tự gán địa chỉ link-local fe80::/64 cho mọi interface UP (kể cả bridge
    "không có IP"). Khi đó host CÓ hiện diện L3 trên segment (trả lời NDP...) -> trái
    nguyên tắc "bridge không có IP trên host". Tắt đi để host thuần L2.
    """
    p = Path(f"/proc/sys/net/ipv6/conf/{ifname}/disable_ipv6")
    try:
        p.write_text("1")
    except OSError:  # kernel không bật IPv6 -> không có gì để tắt
        log.debug("Không tắt được IPv6 trên %s (bỏ qua)", ifname)


def _ids_mirror_mode(value: str | None) -> str:
    mode = (value or os.environ.get("ORCH_IDS_MIRROR") or "auto").strip().lower()
    if mode not in IDS_MIRROR_MODES:
        raise ValueError(
            f"ORCH_IDS_MIRROR={mode!r} không hợp lệ (chọn: {', '.join(IDS_MIRROR_MODES)})"
        )
    return mode


class LinuxBridgeDriver(NetworkDriver):
    def __init__(self, manage_firewall: bool = True, ids_mirror: str | None = None) -> None:
        # Import trễ để unit test (không có quyền netlink / chạy Windows) vẫn import được module.
        from pyroute2 import IPRoute
        from pyroute2.netlink.exceptions import NetlinkError

        self._ipr_cls = IPRoute
        self._nl_error = NetlinkError
        self.manage_firewall = manage_firewall
        self._fw_ready = False
        self.ids_mirror = _ids_mirror_mode(ids_mirror)
        self._tc_classifier: str | None = None  # matchall | u32, chọn ở lần mirror đầu tiên

    # ------------------------------------------------------------------ #
    # Helpers
    # ------------------------------------------------------------------ #
    @contextlib.contextmanager
    def _ns(self, container_pid: int) -> Iterator:
        """Socket netlink BÊN TRONG netns của container, không fork (xem _enter_netns).

        Chỉ mở netns đã có (os.open trên /proc/<pid>/ns/net), không bao giờ tạo mới.
        """
        with _enter_netns(container_pid), self._ipr_cls() as ns:
            yield ns

    @staticmethod
    def _lookup(ipr, ifname: str) -> int | None:
        idx = ipr.link_lookup(ifname=ifname)
        return idx[0] if idx else None

    def _require(self, ipr, ifname: str) -> int:
        idx = self._lookup(ipr, ifname)
        if idx is None:
            raise NetworkError(f"Không tìm thấy interface {ifname}")
        return idx

    def _add_link(self, ipr, ifname: str, kind: str, sandbox_id: str | None, **attrs) -> int:
        ipr.link("add", ifname=ifname, kind=kind, **attrs)
        idx = self._require(ipr, ifname)
        if sandbox_id:
            # RTM_NEWLINK creation does not apply IFLA_IFALIAS. Set it by index only
            # after the exclusive add succeeds, before the link is brought up or attached.
            try:
                ipr.link("set", index=idx, ifalias=_OWNER_PREFIX + sandbox_id)
            except Exception:
                self._rollback_new_link(ipr, idx)
                raise
        return idx

    def _rollback_new_link(self, ipr, idx: int) -> None:
        # The name may already refer to a replacement. Delete only the index we created.
        try:
            ipr.link("del", index=idx)
        except self._nl_error as exc:
            if exc.code != errno.ENODEV:
                log.warning("Không xóa được interface %d khi rollback", idx, exc_info=True)

    def _ensure_firewall(self) -> None:
        if self.manage_firewall and not self._fw_ready:
            firewall.ensure_base_chain()
            self._fw_ready = True

    def adopt_legacy_links(self, sandbox_id: str, owner_ids: Callable[[], Iterable[str]]) -> None:
        """Recover legacy ownership before removing or restarting the labelled containers."""
        short = naming.short_id(sandbox_id)
        with self._ipr_cls() as ipr:
            candidates = [
                link
                for link in ipr.get_links()
                if not link.get_attr("IFLA_IFALIAS")
                and any(
                    link.get_attr("IFLA_IFNAME").startswith(prefix + short)
                    and _owned_link(link, kind, None)
                    for kind, prefix in (
                        ("bridge", naming.BRIDGE_PREFIX),
                        ("veth", naming.VETH_HOST_PREFIX),
                    )
                )
            ]
            if not candidates:
                return
            # Include stopped containers. If zero or multiple UUIDs are present, leave
            # these legacy resources for the global collector with the DB keep-list.
            if {s for s in owner_ids() if naming.short_id(s) == short} != {sandbox_id}:
                return
            for link in candidates:
                ipr.link("set", index=link["index"], ifalias=_OWNER_PREFIX + sandbox_id)

    def _delete_if_exists(self, ifname: str, kind: str, sandbox_id: str | None) -> bool:
        """Xóa 1 link theo tên. Trả True nếu thực sự đã xóa. Idempotent."""
        with self._ipr_cls() as ipr:
            idx = self._lookup(ipr, ifname)
            if idx is None:
                return False
            links = ipr.get_links(idx)
            if not links:
                return False
            if not _owned_link(links[0], kind, sandbox_id):
                raise NetworkError(f"Interface {ifname} không thuộc sandbox này")
            try:
                ipr.link("del", index=idx)
            except self._nl_error as exc:
                # ENODEV: đã bị xóa giữa lookup và del (vd: veth peer chết theo container)
                if exc.code != errno.ENODEV:
                    raise
                return False
        return True

    # ------------------------------------------------------------------ #
    # Segment (bridge)
    # ------------------------------------------------------------------ #
    def create_segment(
        self, bridge: str, *, subnet: str | None = None, sandbox_id: str | None = None
    ) -> None:
        self._ensure_firewall()
        with self._ipr_cls() as ipr:
            idx = self._lookup(ipr, bridge)
            if idx is None:
                idx = self._add_link(ipr, bridge, "bridge", sandbox_id, **BRIDGE_ATTRS)
            else:
                if not _owned_link(ipr.get_links(idx)[0], "bridge", sandbox_id):
                    raise NetworkError(f"Bridge {bridge} không thuộc sandbox này")
                # Idempotent: bridge còn sót -> ép lại thuộc tính cho chắc.
                ipr.link("set", index=idx, kind="bridge", **BRIDGE_ATTRS)
            # KHÔNG gán IPv4 cho bridge, và tắt IPv6 TRƯỚC khi UP để không kịp sinh fe80.
            _disable_ipv6(bridge)
            ipr.link("set", index=idx, state="up")
        if self.manage_firewall:
            firewall.allow_bridge(bridge)
        log.debug("Bridge %s ready", bridge)

    def delete_segment(self, bridge: str, *, sandbox_id: str | None = None) -> None:
        self._delete_if_exists(bridge, "bridge", sandbox_id)
        if self.manage_firewall:
            firewall.revoke_bridge(bridge)

    # ------------------------------------------------------------------ #
    # veth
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
        # `container` bỏ qua: driver này làm việc qua PID (/proc/<pid>/ns/net).
        # PID phải nhìn thấy được trong /proc của host này. Docker Desktop chạy
        # container trong VM riêng nên PID mà Docker báo không thuộc namespace
        # này — kiểm tra sớm để khỏi tạo veth rồi mới lỗi với thông báo sai.
        if not Path(f"/proc/{container_pid}").exists():
            raise NetworkError(
                f"PID {container_pid} không thấy trong /proc của host này khi gắn "
                f"{host_ifname}: hoặc container đã thoát, hoặc Docker daemon chạy "
                "trong VM khác (vd: Docker Desktop trong WSL) nên PID của container "
                "không thuộc namespace này. Driver linux-bridge chỉ dùng được khi "
                "Docker chạy native trên cùng máy. Kiểm tra trạng thái thật bằng "
                "`docker inspect <tên container> --format '{{.State.Status}}'`."
            )
        # 1. Tên tạm cho đầu peer: phải unique trên host và <= 15 ký tự.
        #    Không đặt thẳng "eth1" vì host có thể đã có eth1 -> xung đột tên.
        tmp_name = "t" + host_ifname[1:]

        # Nếu còn veth cũ cùng tên (vd: re-attach sau restart mà kernel chưa kịp dọn)
        # thì xóa trước để thao tác idempotent.
        self._delete_if_exists(host_ifname, "veth", sandbox_id)
        # Removing a veth also removes its peer. A remaining temporary name belongs
        # to a different link: let the kernel reject the collision without deleting it.

        with self._ipr_cls() as ipr:
            br_idx = self._require(ipr, bridge) if bridge else None
            if (
                br_idx is not None
                and sandbox_id
                and not _owned_link(ipr.get_links(br_idx)[0], "bridge", sandbox_id)
            ):
                raise NetworkError(f"Bridge {bridge} không thuộc sandbox này")
            # 2. Tạo cặp veth trên host netns.
            h_idx = self._add_link(ipr, host_ifname, "veth", sandbox_id, peer=tmp_name)
            try:
                p_idx = self._require(ipr, tmp_name)
                _disable_ipv6(host_ifname)
                # 3. Đầu host: gắn vào bridge (nếu có) rồi UP.
                #    bridge=None dùng cho IDS: interface chỉ nhận bản sao qua tc mirred,
                #    không là port của bridge nào -> IDS không gửi ngược vào segment được.
                if br_idx is not None:
                    ipr.link("set", index=h_idx, master=br_idx)
                ipr.link("set", index=h_idx, state="up")
                # 4. Đẩy đầu peer vào netns của container (theo PID).
                try:
                    ipr.link("set", index=p_idx, net_ns_pid=container_pid)
                except self._nl_error as exc:
                    if exc.code == errno.ESRCH:  # PID không thấy trong namespace này
                        raise NetworkError(
                            f"PID {container_pid} không thấy trong /proc khi gắn {host_ifname}: "
                            "hoặc container đã thoát, hoặc Docker daemon chạy trong VM khác "
                            "(vd: Docker Desktop trong WSL). Driver linux-bridge chỉ dùng "
                            "được khi Docker chạy native trên cùng máy."
                        ) from exc
                    raise
                # 5. Cấu hình bên trong netns container.
                # Keep peer ARP entries valid after a node gets a new namespace.
                suffix = hashlib.blake2s(host_ifname.encode(), digest_size=5).digest()
                self._configure_in_netns(
                    container_pid, tmp_name, container_ifname, ip_cidr, "02:" + suffix.hex(":")
                )
            except Exception:
                # 6. Không để rác: xóa đầu host -> kernel tự xóa đầu peer (dù ở netns nào).
                log.exception("attach %s thất bại -> dọn veth", host_ifname)
                self._rollback_new_link(ipr, h_idx)
                raise

    def _configure_in_netns(
        self,
        container_pid: int,
        tmp_name: str,
        container_ifname: str,
        ip_cidr: str | None,
        mac: str,
    ) -> None:
        with self._ns(container_pid) as ns:
            idx = self._require(ns, tmp_name)
            # Đổi tên chỉ làm được khi link DOWN -> peer vừa chuyển netns luôn đang DOWN.
            ns.link("set", index=idx, ifname=container_ifname, address=mac)
            if ip_cidr:
                iface = ipaddress.ip_interface(ip_cidr)
                ns.addr("add", index=idx, address=str(iface.ip), prefixlen=iface.network.prefixlen)
            ns.link("set", index=idx, state="up")

    def delete_link(self, host_ifname: str, *, sandbox_id: str | None = None) -> None:
        # Xóa đầu host là đủ: veth luôn đi theo cặp, kernel xóa luôn đầu kia.
        self._delete_if_exists(host_ifname, "veth", sandbox_id)

    # ------------------------------------------------------------------ #
    # Routing
    # ------------------------------------------------------------------ #
    def add_route(
        self, *, container_pid: int, dst: str, via: str, container: str | None = None
    ) -> None:
        net = ipaddress.ip_network("0.0.0.0/0" if dst == "default" else dst, strict=False)
        with self._ns(container_pid) as ns:
            # "replace" thay vì "add": chạy lại (re-attach sau restart) không lỗi EEXIST.
            ns.route(
                "replace",
                dst=str(net.network_address),
                dst_len=net.prefixlen,
                gateway=via,
            )

    # ------------------------------------------------------------------ #
    # IDS mirror — tc mirred (role D); chế độ dự phòng hub cho WSL2 (A19, #92)
    # ------------------------------------------------------------------ #
    def mirror_to(self, *, source_ifnames: list[str], target_ifname: str) -> None:
        if not source_ifnames:
            return
        if self.ids_mirror != "hub":
            try:
                self._tc_mirror(source_ifnames, target_ifname)
                return
            except TcUnsupportedError as exc:
                if self.ids_mirror == "tc":
                    raise
                log.warning("IDS: kernel không hỗ trợ tc mirred (%s) -> dùng chế độ hub", exc)
                self.ids_mirror = "hub"  # nhớ cho các sandbox sau trong cùng tiến trình
        self._hub_mirror(source_ifnames, target_ifname)

    def _hub_mirror(self, source_ifnames: list[str], target_ifname: str) -> None:
        """Chế độ dự phòng: bridge thành hub, veth của IDS thành 1 port của bridge.

        Tương đương: ip link set <br> type bridge ageing_time 0; ip link set <ids-veth> master <br>
        Mỗi IDS chỉ có 1 interface nên chỉ theo dõi được 1 bridge: chọn bridge của interface nguồn
        đầu tiên (theo thứ tự `monitoring.ids.networks`), các bridge còn lại ghi cảnh báo.
        """
        with self._ipr_cls() as ipr:
            bridges: list[int] = []
            for source in source_ifnames:
                link = ipr.get_links(self._require(ipr, source))[0]
                master = link.get_attr("IFLA_MASTER")
                if master and master not in bridges:
                    bridges.append(master)
            if not bridges:
                raise NetworkError(f"IDS hub: {source_ifnames} không thuộc bridge nào")
            if len(bridges) > 1:
                log.warning(
                    "IDS hub chỉ theo dõi được 1 segment: bỏ qua %d bridge còn lại",
                    len(bridges) - 1,
                )
            ipr.link("set", index=bridges[0], kind="bridge", br_ageing_time=0)
            ipr.link("set", index=self._require(ipr, target_ifname), master=bridges[0])

    def _tc_mirror(self, source_ifnames: list[str], target_ifname: str) -> None:
        def tc(source: str, *args: str) -> str:
            try:
                result = subprocess.run(["tc", *args], capture_output=True, text=True)  # noqa: S603,S607
            except FileNotFoundError as exc:
                raise TcUnsupportedError("không có lệnh tc (cài iproute2)") from exc
            if result.returncode:
                err = result.stderr.strip()
                low = err.lower()
                if "cannot find device" not in low and any(s in low for s in _TC_UNSUPPORTED):
                    raise TcUnsupportedError(f"tc mirror {source}: {err}")
                raise NetworkError(f"tc mirror {source}: {err}")
            return result.stdout

        action = ("action", "mirred", "egress", "mirror", "dev", target_ifname)
        for source in source_ifnames:
            tc(source, "qdisc", "replace", "dev", source, "ingress")
            selector = ("dev", source, "parent", "ffff:", "pref", "1", "protocol", "all")
            # Linux matchall rejects replacing an existing filter, even with a fixed handle.
            shown = tc(source, "filter", "show", *selector)
            for kind in _TC_CLASSIFIERS:
                if kind in shown:
                    tc(source, "filter", "del", *selector, kind)
            if self._tc_classifier is None:
                try:
                    tc(source, "filter", "add", *selector, *_TC_CLASSIFIERS["matchall"], *action)
                    self._tc_classifier = "matchall"
                    continue
                except TcUnsupportedError as exc:
                    log.info("IDS: không có cls_matchall (%s) -> dùng cls_u32", exc)
                    self._tc_classifier = "u32"
            tc(source, "filter", "add", *selector, *_TC_CLASSIFIERS[self._tc_classifier], *action)

    # ------------------------------------------------------------------ #
    def list_managed(self, sandbox_id: str | None = None) -> dict[str, list[str]]:
        with self._ipr_cls() as ipr:
            links = tuple(ipr.get_links())
        return {
            key: [
                link.get_attr("IFLA_IFNAME")
                for link in links
                if _owned_link(link, kind, sandbox_id)
            ]
            for key, kind in (("bridges", "bridge"), ("veths", "veth"))
        }
