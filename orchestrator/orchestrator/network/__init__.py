import os

from .base import NetworkDriver
from .linux_bridge import LinuxBridgeDriver

__all__ = ["NetworkDriver", "LinuxBridgeDriver", "driver_name_from_env", "get_driver"]

DEFAULT_DRIVER = "linux-bridge"


def driver_name_from_env() -> str:
    """Tên driver từ env: `CR_NETWORK_DRIVER` (tên dùng trong .env/docker-compose), fallback
    `ORCH_NETWORK_DRIVER` (tên cũ, giữ để không vỡ script cũ), mặc định linux-bridge."""
    return (
        os.environ.get("CR_NETWORK_DRIVER")
        or os.environ.get("ORCH_NETWORK_DRIVER")
        or DEFAULT_DRIVER
    ).strip()


def get_driver(name: str = DEFAULT_DRIVER) -> NetworkDriver:
    """Factory chọn network driver theo config (CR_NETWORK_DRIVER).

    - linux-bridge (mặc định): pyroute2 tạo bridge + veth, đúng yêu cầu Step 2.
    - docker: fallback dùng Docker network nội bộ (dev trên WSL2/Docker Desktop, không có
      IDS mirror) — xem network/docker_net.py và docs/11-deployment.md.
    """
    if name == "linux-bridge":
        return LinuxBridgeDriver()
    if name == "docker":
        from .docker_net import DockerNetworkDriver

        return DockerNetworkDriver()
    raise ValueError(f"Network driver không hỗ trợ: {name}")
