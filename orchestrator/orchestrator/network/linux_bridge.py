"""Network driver mặc định: Linux bridge + veth, thao tác qua netlink (pyroute2).

Yêu cầu chạy với CAP_NET_ADMIN trên host netns và thấy được PID container
(Celery worker chạy `network_mode: host`, `pid: host` — xem docker-compose.yml).

Tham khảo lệnh `ip` tương đương (dùng để debug tay):
    ip link add cb1a2b3c00 type bridge && ip link set cb1a2b3c00 up
    ip link add cv1a2b3c001 type veth peer name tmp1a2b3c001
    ip link set cv1a2b3c001 master cb1a2b3c00 up
    ip link set tmp1a2b3c001 netns <PID>
    nsenter -t <PID> -n ip link set tmp1a2b3c001 name eth1
    nsenter -t <PID> -n ip addr add 10.0.12.1/30 dev eth1
    nsenter -t <PID> -n ip link set eth1 up
"""

from __future__ import annotations

import logging

from .. import naming
from .base import NetworkDriver

log = logging.getLogger(__name__)


class LinuxBridgeDriver(NetworkDriver):
    def __init__(self) -> None:
        # Import trễ để unit test (không có quyền netlink) vẫn import được module.
        from pyroute2 import IPRoute

        self._ipr_cls = IPRoute

    # ------------------------------------------------------------------ #
    def create_segment(self, bridge: str) -> None:
        # TODO(INFRA) [Step 2]:
        #   1. with IPRoute() as ipr: ipr.link("add", ifname=bridge, kind="bridge")
        #      - bỏ qua nếu đã tồn tại (idempotent, check ipr.link_lookup)
        #   2. Tắt STP + forward_delay=0 để link UP ngay (giảm provisioning time):
        #      ipr.link("set", ifname=bridge, br_stp_state=0, br_forward_delay=0)
        #   3. Tắt multicast_snooping (OSPF dùng multicast 224.0.0.5/6!)
        #   4. KHÔNG gán IP cho bridge -> host không tham gia L3 -> không leak.
        #   5. ipr.link("set", index=idx, state="up")
        raise NotImplementedError

    def attach(
        self,
        *,
        bridge: str,
        container_pid: int,
        host_ifname: str,
        container_ifname: str,
        ip_cidr: str | None,
    ) -> None:
        # TODO(INFRA) [Step 2]:
        #   1. Tên tạm cho đầu peer (unique, <=15 ký tự): "t" + host_ifname[1:]
        #   2. ipr.link("add", ifname=host_ifname, kind="veth", peer=tmp_name)
        #   3. Gắn đầu host vào bridge: ipr.link("set", index=h, master=br_idx, state="up")
        #   4. Đẩy peer vào netns container: ipr.link("set", index=p, net_ns_pid=container_pid)
        #   5. Vào netns: `from pyroute2 import NetNS` không nhận PID trực tiếp ->
        #      dùng NetNS(f"/proc/{container_pid}/ns/net") rồi:
        #        - đổi tên tmp -> container_ifname
        #        - addr add ip_cidr (nếu có)
        #        - set state up
        #   6. Nếu bất kỳ bước nào lỗi: xóa host_ifname rồi re-raise (không để rác).
        raise NotImplementedError

    def add_route(self, *, container_pid: int, dst: str, via: str) -> None:
        # TODO(INFRA): NetNS(...).route("add", dst="0.0.0.0/0" if dst=="default" else dst, gateway=via)
        raise NotImplementedError

    def mirror_to(self, *, source_ifnames: list[str], target_ifname: str) -> None:
        # TODO(INFRA) [Step 7 - IDS]:
        #   Với mỗi src trong source_ifnames:
        #     tc qdisc add dev <src> ingress
        #     tc filter add dev <src> parent ffff: matchall action mirred egress mirror dev <target>
        #   pyroute2: ipr.tc("add", "ingress", idx) ; ipr.tc("add-filter", "matchall", idx,
        #             parent=0xffff0000, action={"kind": "mirred", "direction": "egress",
        #             "action": "mirror", "ifindex": target_idx})
        #   `target_ifname` là veth host-side của interface IDS (KHÔNG gắn vào bridge nào,
        #   chỉ nhận bản sao -> IDS thụ động, không gửi ngược được vào segment).
        raise NotImplementedError

    def delete_segment(self, bridge: str) -> None:
        # TODO(INFRA): lookup -> nếu có thì ipr.link("del", index=idx); idempotent.
        raise NotImplementedError

    def delete_link(self, host_ifname: str) -> None:
        # TODO(INFRA): giống delete_segment; veth peer tự biến mất theo.
        raise NotImplementedError

    def list_managed(self) -> dict[str, list[str]]:
        with self._ipr_cls() as ipr:
            names = [link.get_attr("IFLA_IFNAME") for link in ipr.get_links()]
        return {
            "bridges": [n for n in names if n.startswith(naming.BRIDGE_PREFIX)],
            "veths": [n for n in names if n.startswith(naming.VETH_HOST_PREFIX)],
        }
