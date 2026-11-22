"""Interface chung cho network driver.

Engine chỉ gọi các method dưới đây, không biết chi tiết kernel. Nhờ vậy có thể
thay Linux bridge bằng Open vSwitch (OVS) mà không đụng engine.
"""

from __future__ import annotations

from abc import ABC, abstractmethod


class NetworkDriver(ABC):
    @abstractmethod
    def create_segment(self, bridge: str) -> None:
        """Tạo một L2 segment cô lập (bridge KHÔNG có IP trên host)."""

    @abstractmethod
    def attach(
        self,
        *,
        bridge: str | None,
        container_pid: int,
        host_ifname: str,
        container_ifname: str,
        ip_cidr: str | None,
    ) -> None:
        """Tạo veth pair, gắn đầu host vào bridge, đẩy đầu kia vào netns container,
        đổi tên thành `container_ifname`, gán IP (nếu có) và bật UP.

        `bridge=None`: KHÔNG gắn vào bridge nào (interface thụ động của IDS, chỉ nhận
        bản sao qua `mirror_to`)."""

    @abstractmethod
    def add_route(self, *, container_pid: int, dst: str, via: str) -> None:
        """Thêm route tĩnh trong netns của container (dst='default' hoặc CIDR)."""

    @abstractmethod
    def mirror_to(self, *, source_ifnames: list[str], target_ifname: str) -> None:
        """Mirror mọi frame đi vào các veth `source_ifnames` sang `target_ifname`
        (dùng cho IDS). Linux bridge: tc qdisc ingress + matchall + mirred."""

    @abstractmethod
    def delete_segment(self, bridge: str) -> None:
        """Xóa bridge. Idempotent: không lỗi nếu không tồn tại."""

    @abstractmethod
    def delete_link(self, host_ifname: str) -> None:
        """Xóa veth (xóa 1 đầu là kernel tự xóa đầu kia). Idempotent."""

    @abstractmethod
    def list_managed(self) -> dict[str, list[str]]:
        """Trả về {'bridges': [...], 'veths': [...]} có prefix cb/cv — dùng cho cleanup."""
