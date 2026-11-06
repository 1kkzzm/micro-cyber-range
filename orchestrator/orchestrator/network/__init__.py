from .base import NetworkDriver
from .linux_bridge import LinuxBridgeDriver

__all__ = ["NetworkDriver", "LinuxBridgeDriver", "get_driver"]


def get_driver(name: str = "linux-bridge") -> NetworkDriver:
    """Factory chọn network driver theo config (ORCH_NETWORK_DRIVER).

    - linux-bridge (mặc định): pyroute2 tạo bridge + veth, đúng yêu cầu Step 2.
    - docker: fallback dùng Docker network nội bộ (khi debug trên WSL2/Docker Desktop).
    """
    if name == "linux-bridge":
        return LinuxBridgeDriver()
    if name == "docker":
        from .docker_net import DockerNetworkDriver

        return DockerNetworkDriver()
    raise ValueError(f"Network driver không hỗ trợ: {name}")
