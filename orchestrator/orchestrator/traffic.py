"""Build commands for benign background traffic declared in a topology."""

import ipaddress
import math
from urllib.parse import urlsplit

from .topology.schema import Topology


def traffic_command(topo: Topology, profile_name: str, action: str) -> tuple[str, list[str]]:
    profile = next((p for p in topo.traffic if p.name == profile_name), None)
    if profile is None or action not in {"start", "stop"}:
        raise ValueError("Profile hoặc thao tác traffic không hợp lệ")
    command = ["python3", "/opt/traffic/traffic_gen.py", "--action", action, "--name", profile.name]
    if action == "stop":
        return profile.source, command
    if profile.profile not in {"http", "icmp", "dns", "ssh", "mixed"}:
        raise ValueError("Profile chưa được generator hỗ trợ")
    target = profile.target
    if profile.profile in {"http", "mixed"}:
        url = urlsplit(target if "://" in target else f"http://{target}")
        if url.scheme not in {"http", "https"} or url.username is not None:
            raise ValueError("URL traffic không hợp lệ")
        host = url.hostname
        target = url.geturl()
    else:
        host = target
    addresses = {
        str(ipaddress.ip_interface(i.ip).ip) for n in topo.nodes for i in n.interfaces if i.ip
    }
    if host not in addresses:
        node = next((n for n in topo.nodes if n.name == host), None)
        choices = [ipaddress.ip_interface(i.ip).ip for i in node.interfaces if i.ip] if node else []
        if len(choices) != 1:
            raise ValueError("Dùng IP cụ thể hoặc tên node có đúng một địa chỉ trong topology")
        address = str(choices[0])
        if profile.profile in {"http", "mixed"}:
            netloc = f"[{address}]" if choices[0].version == 6 else address
            if url.port is not None:
                netloc += f":{url.port}"
            target = url._replace(netloc=netloc).geturl()
        else:
            target = address
    count, unit = profile.rate.split("/")
    per_second = float(count) / {"s": 1, "m": 60}[unit]
    if not math.isfinite(per_second) or not 0 < per_second <= 2:
        raise ValueError("Tốc độ traffic nền phải lớn hơn 0 và tối đa 2 lượt/giây")
    command.extend(["--profile", profile.profile, "--target", target, "--rate", profile.rate])
    return profile.source, command
