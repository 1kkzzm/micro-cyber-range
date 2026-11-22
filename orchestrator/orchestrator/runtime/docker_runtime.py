"""Quản lý vòng đời container qua Docker SDK.

Mọi container node đều:
  - network_mode="none"  -> Docker KHÔNG tạo eth0/NAT; mọi interface do driver tạo.
  - cap_drop=ALL + chỉ cap cần thiết theo kind (router cần NET_ADMIN cho FRR).
  - security_opt: no-new-privileges, seccomp profile, (AppArmor profile nếu host có).
  - mem_limit / nano_cpus / pids_limit từ Resources (cgroup v2).
  - labels cyberrange.* để cleanup.
"""

from __future__ import annotations

import io
import tarfile
import time
from dataclasses import dataclass
from pathlib import Path

from .. import naming
from ..exceptions import ProvisionError
from ..topology.schema import Node, NodeKind, Resources

# Capabilities tối thiểu theo loại node. Xem docs/08-security.md.
CAPS_BY_KIND: dict[NodeKind, list[str]] = {
    # FRR: zebra cần NET_ADMIN/SYS_ADMIN; entrypoint chạy root nhưng ghi /etc/frr, /var/run/frr
    # (owner frr) và hạ quyền xuống user frr -> cần CHOWN, DAC_OVERRIDE, FOWNER, SETUID, SETGID.
    # Thiếu các cap này watchfrr báo "Permission denied" và container thoát ngay (đã thử trên VM).
    NodeKind.ROUTER: [
        "NET_ADMIN",
        "NET_RAW",
        "NET_BIND_SERVICE",
        "SYS_ADMIN",
        "CHOWN",
        "DAC_OVERRIDE",
        "FOWNER",
        "SETUID",
        "SETGID",
    ],
    NodeKind.HOST: ["NET_ADMIN", "NET_RAW"],  # student tự cấu hình iptables/ip route
    NodeKind.SERVER: ["NET_ADMIN", "NET_RAW", "NET_BIND_SERVICE", "CHOWN", "SETUID", "SETGID"],
    NodeKind.ATTACKER: ["NET_RAW", "NET_ADMIN"],  # nmap SYN scan, hping3
    NodeKind.IDS: ["NET_RAW", "NET_ADMIN", "SYS_NICE"],
    NodeKind.TRAFFIC: ["NET_RAW"],
    NodeKind.DESKTOP: ["NET_RAW", "SETUID", "SETGID", "CHOWN"],
}


@dataclass
class ExecResult:
    exit_code: int
    output: str


def memory_to_bytes(mem: str) -> int:
    unit = mem[-1].lower()
    return int(float(mem[:-1]) * {"k": 1024, "m": 1024**2, "g": 1024**3}[unit])


class DockerRuntime:
    def __init__(self, client=None, seccomp_profile: Path | None = None) -> None:
        import docker

        self.client = client or docker.from_env()
        self.seccomp_profile = seccomp_profile

    # ------------------------------------------------------------------ #
    def build_create_kwargs(
        self, sandbox_id: str, node: Node, resources: Resources, extra_env: dict[str, str]
    ) -> dict:
        """Tách riêng để unit-test được mà không cần Docker daemon."""
        security_opt = ["no-new-privileges:true"]
        if self.seccomp_profile:
            security_opt.append(f"seccomp={self.seccomp_profile.read_text()}")
        return {
            "image": node.image,
            "name": naming.container_name(sandbox_id, node.name),
            "hostname": node.name,
            "detach": True,
            "network_mode": "none",
            "labels": naming.labels(sandbox_id, node.name, node.kind.value),
            "environment": {**node.env, **extra_env},
            "cap_drop": ["ALL"],
            "cap_add": CAPS_BY_KIND[node.kind],
            "security_opt": security_opt,
            "mem_limit": memory_to_bytes(resources.memory),
            "memswap_limit": memory_to_bytes(resources.memory),  # cấm swap
            "nano_cpus": int(resources.cpus * 1e9),
            "pids_limit": resources.pids,
            "read_only": False,  # student cần sửa config; bật True cho IDS/traffic nếu được
            "init": True,  # tini làm PID 1 -> dọn zombie, stop nhanh
            "sysctls": {"net.ipv4.ip_forward": "1"} if node.kind == NodeKind.ROUTER else {},
            "tty": True,
            "stdin_open": True,
        }

    def create_and_start(
        self, sandbox_id: str, node: Node, resources: Resources, extra_env: dict[str, str]
    ):
        """Tạo + chạy container cho 1 node. Trả về (container, pid).

        PID (trên host) là "chìa khóa" vào network namespace của container:
        /proc/<pid>/ns/net -> network driver đẩy veth vào đó.

        Lưu ý: image phải được build/pull sẵn (setup.sh) — `containers.run` sẽ tự pull
        nếu thiếu, làm provision chậm hàng chục giây.
        """
        kwargs = self.build_create_kwargs(sandbox_id, node, resources, extra_env)
        container = self.client.containers.run(**kwargs)
        return container, self.wait_pid(container)

    def wait_pid(self, container, retries: int = 20, delay: float = 0.1) -> int:
        """Đọc State.Pid; chờ ngắn nếu container chưa kịp chuyển sang running."""
        for _ in range(retries):
            container.reload()
            state = container.attrs["State"]
            pid = int(state.get("Pid") or 0)
            if pid > 0:
                return pid
            if state.get("Status") in ("exited", "dead"):
                break
            time.sleep(delay)
        logs = container.logs(tail=20).decode(errors="replace")
        raise ProvisionError(
            f"Container {container.name} không chạy (status={container.status}). Log:\n{logs}"
        )

    def get(self, container_id_or_name: str):
        return self.client.containers.get(container_id_or_name)

    def get_node(self, sandbox_id: str, node: str):
        return self.get(naming.container_name(sandbox_id, node))

    def put_file(self, container, dst_path: str, content: bytes, mode: int = 0o644) -> None:
        """Copy 1 file vào container bằng put_archive (dùng cho config FRR, flag...)."""
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as tar:
            info = tarfile.TarInfo(name=Path(dst_path).name)
            info.size = len(content)
            info.mode = mode
            tar.addfile(info, io.BytesIO(content))
        buf.seek(0)
        container.put_archive(str(Path(dst_path).parent), buf.getvalue())

    def exec(
        self, container, cmd: str | list[str], user: str | None = None, timeout: int | None = None
    ) -> ExecResult:
        """Chạy lệnh trong container, trả exit code + output (stdout+stderr gộp).

        - cmd dạng str: chạy qua `sh -c` để dùng được pipe, &&, biến môi trường...
        - cmd dạng list: chạy trực tiếp (không qua shell).
        - timeout: Docker exec API không có timeout -> bọc bằng coreutils/busybox `timeout`.
          Hết giờ thì `timeout` trả exit code 124.
        """
        argv = ["sh", "-c", cmd] if isinstance(cmd, str) else list(cmd)
        if timeout:
            argv = ["timeout", str(int(timeout)), *argv]
        res = container.exec_run(argv, user=user or "", demux=False)
        out = res.output or b""
        exit_code = res.exit_code if res.exit_code is not None else -1
        return ExecResult(exit_code=exit_code, output=out.decode(errors="replace"))

    def list_managed(self, sandbox_id: str | None = None) -> list:
        """Mọi container có label cyberrange.managed=true (lọc theo sandbox nếu có)."""
        labels = [f"{naming.LABEL_MANAGED}=true"]
        if sandbox_id:
            labels.append(f"{naming.LABEL_SANDBOX}={sandbox_id}")
        return self.client.containers.list(all=True, filters={"label": labels})

    def remove_sandbox_containers(self, sandbox_id: str) -> list[str]:
        """Xóa mọi container có label sandbox=<id>. Trả về tên đã xóa."""
        removed = []
        flt = {"label": [f"{naming.LABEL_SANDBOX}={sandbox_id}"]}
        for c in self.client.containers.list(all=True, filters=flt):
            c.remove(force=True, v=True)
            removed.append(c.name)
        return removed
