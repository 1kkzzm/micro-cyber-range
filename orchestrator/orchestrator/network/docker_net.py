"""Fallback driver: mỗi segment = 1 Docker network `internal: true`.

Chỉ dùng khi không có quyền netlink (vd: Docker Desktop trên Windows/macOS).
Hạn chế: không mirror được sang IDS, Docker tự gán eth0... nên KHÔNG dùng cho
demo chấm điểm. Giữ lại để team dev frontend/backend chạy được trên mọi máy.
"""

from __future__ import annotations

from .base import NetworkDriver


class DockerNetworkDriver(NetworkDriver):
    # TODO(INFRA) [ưu tiên thấp, tuần 3]: hiện thực bằng docker SDK:
    #   create_segment -> client.networks.create(bridge, driver="bridge", internal=True,
    #                       options={"com.docker.network.bridge.name": bridge}, labels=...)
    #   attach         -> network.connect(container, ipv4_address=...)
    #   mirror_to      -> raise NotImplementedError("docker driver không hỗ trợ IDS mirror")
    def create_segment(self, bridge: str) -> None:
        raise NotImplementedError

    def attach(self, *, bridge, container_pid, host_ifname, container_ifname, ip_cidr) -> None:
        raise NotImplementedError

    def add_route(self, *, container_pid: int, dst: str, via: str) -> None:
        raise NotImplementedError

    def mirror_to(self, *, source_ifnames: list[str], target_ifname: str) -> None:
        raise NotImplementedError("Docker driver không hỗ trợ mirror traffic sang IDS")

    def delete_segment(self, bridge: str) -> None:
        raise NotImplementedError

    def delete_link(self, host_ifname: str) -> None:
        return None  # Docker tự dọn veth khi disconnect/remove container

    def list_managed(self) -> dict[str, list[str]]:
        raise NotImplementedError
