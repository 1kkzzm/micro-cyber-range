"""Interface chung cho network driver.

Engine chỉ gọi các method dưới đây, không biết chi tiết kernel. Nhờ vậy có thể
thay Linux bridge bằng Open vSwitch (OVS) mà không đụng engine.

Engine luôn truyền thêm vài tham số keyword "gợi ý" (`subnet`, `sandbox_id`, `container`):
driver nào không cần thì bỏ qua (LinuxBridgeDriver làm việc qua PID/netns nên không dùng),
driver không có quyền netns (DockerNetworkDriver) thì dựa vào chúng.
"""

from __future__ import annotations

from abc import ABC, abstractmethod


class NetworkDriver(ABC):
    @abstractmethod
    def create_segment(
        self, bridge: str, *, subnet: str | None = None, sandbox_id: str | None = None
    ) -> None:
        """Tạo một L2 segment cô lập (bridge KHÔNG có IP trên host).

        `subnet` (CIDR của network trong YAML, có thể None) và `sandbox_id` (UUID đầy đủ)
        chỉ là gợi ý cho driver cần chúng (Docker: IPAM subnet + label)."""

    @abstractmethod
    def attach(
        self,
        *,
        bridge: str | None,
        container_pid: int,
        host_ifname: str,
        container_ifname: str,
        ip_cidr: str | None,
        container: str | None = None,
    ) -> None:
        """Tạo veth pair, gắn đầu host vào bridge, đẩy đầu kia vào netns container,
        đổi tên thành `container_ifname`, gán IP (nếu có) và bật UP.

        `bridge=None`: KHÔNG gắn vào bridge nào (interface thụ động của IDS, chỉ nhận
        bản sao qua `mirror_to`).
        `container`: id/tên container Docker — engine luôn truyền; driver làm việc qua
        PID (linux-bridge) bỏ qua, driver Docker bắt buộc cần."""

    @abstractmethod
    def add_route(
        self, *, container_pid: int, dst: str, via: str, container: str | None = None
    ) -> None:
        """Thêm route tĩnh trong netns của container (dst='default' hoặc CIDR).

        `container`: như ở `attach` (driver Docker dùng `docker exec` thay cho netns)."""

    @abstractmethod
    def mirror_to(self, *, source_ifnames: list[str], target_ifname: str) -> None:
        """Mirror mọi frame đi vào các veth `source_ifnames` sang `target_ifname`
        (dùng cho IDS). Linux bridge: tc qdisc ingress + matchall + mirred; kernel thiếu các
        module đó thì dùng chế độ hub (xem `linux_bridge.IDS_MIRROR_MODES`)."""

    @abstractmethod
    def delete_segment(self, bridge: str) -> None:
        """Xóa bridge. Idempotent: không lỗi nếu không tồn tại."""

    @abstractmethod
    def delete_link(self, host_ifname: str) -> None:
        """Xóa veth (xóa 1 đầu là kernel tự xóa đầu kia). Idempotent."""

    @abstractmethod
    def list_managed(self) -> dict[str, list[str]]:
        """Trả về {'bridges': [...], 'veths': [...]} có prefix cb/cv — dùng cho cleanup.

        Driver Docker: 'bridges' là tên Docker network cb*, 'veths' luôn rỗng."""
