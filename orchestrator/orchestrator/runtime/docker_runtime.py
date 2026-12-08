"""Quản lý vòng đời container qua Docker SDK.

Mọi container node đều:
  - network_mode="none"  -> Docker KHÔNG tạo eth0/NAT; mọi interface do driver tạo.
  - cap_drop=ALL + chỉ cap cần thiết theo kind (router cần NET_ADMIN cho FRR).
  - security_opt: no-new-privileges, seccomp profile (node.json), AppArmor profile (nếu host đã nạp).
  - mem_limit / nano_cpus / pids_limit từ Resources (cgroup v2).
  - labels cyberrange.* để cleanup.
"""

from __future__ import annotations

import codecs
import io
import json
import logging
import os
import tarfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path, PurePosixPath

from .. import naming
from ..exceptions import AppArmorUnavailable, ProvisionError
from ..topology.resources import effective_memory
from ..topology.resources import memory_to_bytes as memory_to_bytes
from ..topology.schema import DESKTOP_PORTS, ConsoleType, Node, NodeKind, Resources

log = logging.getLogger(__name__)

APPARMOR_PROFILE = "cyberrange-node"
# Nơi tìm seccomp profile theo thứ tự: biến môi trường -> mount trong worker (docker-compose)
# -> thư mục deploy/ của repo (chạy CLI trên host).
SECCOMP_CANDIDATES = (
    Path("/srv/seccomp/node.json"),
    Path(__file__).resolve().parents[3] / "deploy/security/seccomp/node.json",
)
_DISABLED = {"", "none", "off", "unconfined"}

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
    # WAF (owasp/modsecurity-crs:nginx-alpine): /etc/modsecurity.d thuoc ve user nginx
    # (755). Entrypoint chay root nhung `touch`/`cp` vao thu muc nay can
    # DAC_OVERRIDE (FOWNER cho chmod/chown file cua user khac). Thieu 2 cap nay
    # entrypoint chet o 90-copy-modsecurity-config.sh ("read-only file system?")
    # va container thoat ngay (exit 1) -> provision scenario 01 that bai o
    # _post_exec (da thu tren WSL 30/11/2026).
    NodeKind.SERVER: [
        "NET_ADMIN",
        "NET_RAW",
        "NET_BIND_SERVICE",
        "CHOWN",
        "DAC_OVERRIDE",
        "FOWNER",
        "SETUID",
        "SETGID",
    ],
    NodeKind.ATTACKER: ["NET_RAW", "NET_ADMIN"],  # nmap SYN scan, hping3
    NodeKind.IDS: ["NET_RAW", "NET_ADMIN", "SYS_NICE"],
    NodeKind.TRAFFIC: ["NET_RAW"],
    NodeKind.DESKTOP: ["NET_RAW", "SETUID", "SETGID", "CHOWN"],
    NodeKind.VPN: ["NET_ADMIN"],
    # QEMU wrapper: tạo tapN + tc mirred trong netns của chính nó. Guest không có cap gì trên host.
    NodeKind.VM: ["NET_ADMIN"],
}


# Docker luôn mount /proc/sys CHỈ ĐỌC trong container (không privileged) -> sysctl mạng của router
# phải đặt lúc tạo. rp_filter=2 (loose): netns mới thừa hưởng strict (1) làm rơi gói định tuyến
# bất đối xứng (vd mạng tam giác OSPF); loose vẫn chặn nguồn hoàn toàn không có route.
ROUTER_SYSCTLS = {
    "net.ipv4.ip_forward": "1",
    "net.ipv4.conf.all.rp_filter": "2",
    "net.ipv4.conf.default.rp_filter": "2",
}


# Node không cần sinh viên sửa file -> root filesystem CHỈ ĐỌC; chỗ cần ghi dùng tmpfs (RAM, tính
# vào memory.max của container nên đặt size nhỏ). Đã thử trên VM: Suricata và traffic gen chạy bình
# thường. Lưu ý: put_archive (copy file) vào rootfs chỉ đọc sẽ lỗi -> copy vào thư mục tmpfs.
READ_ONLY_TMPFS: dict[NodeKind, dict[str, str]] = {
    NodeKind.IDS: {
        "/var/log/suricata": "size=32m",  # eve.json, fast.log (backend đọc qua docker exec)
        "/var/lib/suricata": "size=16m",
        "/var/run/suricata": "size=1m",
        "/run": "size=1m",
        "/tmp": "size=16m",  # noqa: S108 - đường dẫn TRONG container, không phải host
    },
    NodeKind.TRAFFIC: {"/tmp": "size=16m", "/run": "size=1m"},  # noqa: S108
    NodeKind.VPN: {"/run": "size=1m,mode=0700,nosuid,nodev,noexec"},
}


@dataclass
class ExecResult:
    exit_code: int
    output: str


def resolve_seccomp(explicit: Path | None = None) -> Path | None:
    """Đường dẫn node.json sẽ dùng, hoặc None (= profile mặc định của Docker).

    ORCH_SECCOMP_PROFILE=<path> để chỉ định, =none để tắt (chỉ nên dùng khi debug).
    """
    if explicit is not None:
        return explicit
    env = os.environ.get("ORCH_SECCOMP_PROFILE")
    if env is not None:
        return None if env.strip().lower() in _DISABLED else Path(env)
    return next((c for c in SECCOMP_CANDIDATES if c.is_file()), None)


def apparmor_loaded(name: str) -> bool:
    """Profile AppArmor `name` đã được nạp vào kernel chưa (cần quyền root để đọc)."""
    try:
        text = Path("/sys/kernel/security/apparmor/profiles").read_text()
    except OSError:
        return False
    return any(line.split(" ", 1)[0] == name for line in text.splitlines())


def resolve_apparmor(explicit: str | None = None) -> str | None:
    """Tên AppArmor profile sẽ gán cho node, hoặc None (= docker-default).

    ORCH_APPARMOR_PROFILE=<tên> để chỉ định, =none để tắt. Mặc định: dùng `cyberrange-node` nếu
    setup.sh đã nạp (`apparmor_parser -r`), không thì để Docker dùng docker-default.
    """
    if explicit is not None:
        return explicit or None
    env = os.environ.get("ORCH_APPARMOR_PROFILE")
    if env is not None:
        return None if env.strip().lower() in _DISABLED else env.strip()
    return APPARMOR_PROFILE if apparmor_loaded(APPARMOR_PROFILE) else None


# Node VM (A18): container = QEMU + guest. Phần RAM ngoài guest (QEMU, page table, buffer) ~ 100 MB.
VM_SYSCTLS = {  # netns của container chỉ là "dây nối" ethN <-> tapN: không để nó phát IPv6 ra segment
    "net.ipv6.conf.all.disable_ipv6": "1",
    "net.ipv6.conf.default.disable_ipv6": "1",
}
_TRUE = {"1", "true", "yes", "on"}


def resolve_kvm(explicit: bool | None = None) -> bool:
    """Có gắn /dev/kvm cho node VM không (không có -> guest chạy TCG, chậm hơn nhiều).

    ORCH_VM_KVM=1/0 để chỉ định — worker chạy trong container KHÔNG thấy /dev/kvm của host nên
    setup.sh ghi biến này vào .env. Mặc định (CLI chạy trên host): kiểm tra /dev/kvm có tồn tại.
    """
    if explicit is not None:
        return explicit
    env = os.environ.get("ORCH_VM_KVM")
    if env is not None and env.strip():
        return env.strip().lower() in _TRUE
    return Path("/dev/kvm").exists()


def vm_environment(node: Node, kvm: bool) -> dict[str, str]:
    """Biến môi trường cho images/vm/entrypoint.sh: mạng (IP/route cấu hình TRONG guest), RAM, accel."""
    from ..topology.schema import VmSpec

    spec = node.vm or VmSpec()
    net = {
        "interfaces": [{"name": i.name, "ip": i.ip} for i in node.interfaces],
        "routes": [{"dst": r.dst, "via": r.via} for r in node.routes],
    }
    return {
        "CR_VM_NET": json.dumps(net, separators=(",", ":")),
        "CR_VM_MEMORY": spec.memory.upper(),
        "CR_VM_VCPUS": str(spec.vcpus),
        "CR_VM_ACCEL": "kvm" if kvm else "tcg",
    }


class DockerRuntime:
    def __init__(
        self,
        client=None,
        seccomp_profile: Path | None = None,
        apparmor_profile: str | None = None,
        vm_kvm: bool | None = None,
        desktop_password: Callable[[str, str, str, ConsoleType], str] | None = None,
    ) -> None:
        import docker

        self.client = client or docker.from_env()
        self.seccomp_profile = resolve_seccomp(seccomp_profile)
        self.apparmor_profile = resolve_apparmor(apparmor_profile)
        self.vm_kvm = resolve_kvm(vm_kvm)
        self.desktop_password = desktop_password
        # Đọc 1 lần: Docker API nhận NỘI DUNG JSON của profile (giống `docker run` CLI đọc file).
        self._seccomp_json = self.seccomp_profile.read_text() if self.seccomp_profile else None
        log.info(
            "Node hardening: seccomp=%s apparmor=%s | VM node: %s",
            self.seccomp_profile or "docker-default",
            self.apparmor_profile or "docker-default",
            "kvm" if self.vm_kvm else "tcg (không có /dev/kvm)",
        )

    @cached_property
    def _apparmor_supported(self) -> bool:
        options = self.client.info().get("SecurityOptions") or []
        return any(option.partition(",")[0] == "name=apparmor" for option in options)

    def require_apparmor(self) -> None:
        if not self.apparmor_profile:
            return
        try:
            supported = self._apparmor_supported
        except Exception as exc:
            raise AppArmorUnavailable(
                "Không thể kiểm tra AppArmor trên daemon Docker của lab"
            ) from exc
        if not supported:
            raise AppArmorUnavailable(
                f"Daemon Docker của lab không hỗ trợ AppArmor: cần profile {self.apparmor_profile}"
            )

    # ------------------------------------------------------------------ #
    def build_create_kwargs(
        self, sandbox_id: str, node: Node, resources: Resources, extra_env: dict[str, str]
    ) -> dict:
        """Tách riêng để unit-test được mà không cần Docker daemon."""
        security_opt = ["no-new-privileges:true"]
        if self._seccomp_json:
            security_opt.append(f"seccomp={self._seccomp_json}")
        if self.apparmor_profile:
            security_opt.append(f"apparmor={self.apparmor_profile}")
        env = {**node.env, **extra_env}
        mem = effective_memory(node, resources)
        devices: list[str] = []
        sysctls = ROUTER_SYSCTLS if node.kind == NodeKind.ROUTER else {}
        if node.kind == NodeKind.VPN:
            sysctls = {"net.ipv4.ip_forward": "1"}
        if node.kind == NodeKind.VM:
            env.update(vm_environment(node, self.vm_kvm))
            devices = ["/dev/net/tun:/dev/net/tun:rwm"]
            if self.vm_kvm:
                devices.append("/dev/kvm:/dev/kvm:rwm")
            sysctls = VM_SYSCTLS
        kwargs = {
            "image": node.image,
            "name": naming.container_name(sandbox_id, node.name),
            "hostname": node.name,
            "detach": True,
            "network_mode": "none",
            "labels": naming.labels(sandbox_id, node.name, node.kind.value),
            "environment": env,
            "cap_drop": ["ALL"],
            "cap_add": CAPS_BY_KIND[node.kind],
            "security_opt": security_opt,
            "mem_limit": mem,
            "memswap_limit": mem,  # cấm swap
            "devices": devices,
            "nano_cpus": int(resources.cpus * 1e9),
            "pids_limit": resources.pids,
            # Node sinh viên dùng (router/host/server...) cần sửa config -> rootfs ghi được.
            "read_only": node.kind in READ_ONLY_TMPFS,
            "tmpfs": READ_ONLY_TMPFS.get(node.kind, {}),
            "init": True,  # tini làm PID 1 -> dọn zombie, stop nhanh
            "sysctls": sysctls,
            "tty": True,
            "stdin_open": True,
        }
        # ponytail: restrict this to the stock offline workstation. Broader defaults
        # need an explicit privilege policy for author-defined images and network labs.
        if (
            node.kind == NodeKind.HOST
            and node.image == "cyberrange/host:latest"
            and node.console.type == ConsoleType.SHELL
            and node.console.user == "student"
            and not (node.interfaces or node.routes or node.files or node.exec or env)
        ):
            kwargs.update(user="student", cap_add=[])
        return kwargs

    def create_and_start(
        self, sandbox_id: str, node: Node, resources: Resources, extra_env: dict[str, str]
    ):
        """Tạo + chạy container cho 1 node. Trả về (container, pid).

        PID (trên host) là "chìa khóa" vào network namespace của container:
        /proc/<pid>/ns/net -> network driver đẩy veth vào đó.

        Lưu ý: image phải được build/pull sẵn (setup.sh) — `containers.run` sẽ tự pull
        nếu thiếu, làm provision chậm hàng chục giây.
        """
        self.require_apparmor()
        kwargs = self.build_create_kwargs(sandbox_id, node, resources, extra_env)
        if node.kind == NodeKind.DESKTOP and self.desktop_password is not None:
            protocol = node.console.type
            kwargs["user"] = "0:0"
            kwargs["cap_add"] = [*kwargs["cap_add"], "KILL"]
            kwargs["environment"]["CR_DESKTOP_PROTOCOL"] = protocol.value
            ssh = protocol == ConsoleType.SSH
            container = self.client.containers.create(**kwargs)
            password = self.desktop_password(sandbox_id, node.name, container.id, protocol)
            self.put_file(
                container,
                f"/run/secrets/desktop_{'ssh' if ssh else 'vnc'}_password",
                f"{password}\n".encode(),
                mode=0o400,
                uid=0 if ssh else 1001,
            )
            container.start()
            return container, self.wait_pid(container)
        container = self.client.containers.run(**kwargs)
        return container, self.wait_pid(container)

    def wait_pid(self, container, retries: int = 20, delay: float = 0.1) -> int:
        """Đọc State.Pid; chờ ngắn nếu container chưa kịp chuyển sang running."""
        for _ in range(retries):
            container.reload()
            state = container.attrs["State"]
            pid = int(state.get("Pid") or 0)
            if pid > 0:
                if self.desktop_password and container.labels.get(naming.LABEL_KIND) == "desktop":
                    self._wait_desktop(container)
                return pid
            if state.get("Status") in ("exited", "dead"):
                break
            time.sleep(delay)
        logs = container.logs(tail=20).decode(errors="replace")
        raise ProvisionError(
            f"Container {container.name} không chạy (status={container.status}). Log:\n{logs}"
        )

    def _wait_desktop(self, container) -> None:
        prefix = "CR_DESKTOP_PROTOCOL="
        protocol = next(
            (
                value.removeprefix(prefix)
                for value in container.attrs["Config"]["Env"]
                if value.startswith(prefix)
            ),
            ConsoleType.VNC,
        )
        port = DESKTOP_PORTS[ConsoleType(protocol)]
        for _ in range(60):
            status, output = container.exec_run(
                ["ss", "-H", "-ltn", f"sport = :{port}"], user="1000:1000"
            )
            if status == 0 and f"127.0.0.1:{port}".encode() in output:
                return
            time.sleep(0.25)
        raise ProvisionError("Managed console did not become ready")

    def get(self, container_id_or_name: str):
        return self.client.containers.get(container_id_or_name)

    def get_node(self, sandbox_id: str, node: str):
        return self.get(naming.container_name(sandbox_id, node))

    def put_file(
        self, container, dst_path: str, content: bytes, mode: int = 0o644, *, uid: int = 0
    ) -> None:
        """Copy 1 file vào container bằng put_archive (dùng cho config FRR, flag...)."""
        path = PurePosixPath(dst_path)
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as tar:
            info = tarfile.TarInfo(name=path.name)
            info.size = len(content)
            info.mode = mode
            info.uid = uid
            tar.addfile(info, io.BytesIO(content))
        buf.seek(0)
        container.put_archive(str(path.parent), buf.getvalue())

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

    def exec_stream(
        self,
        container,
        cmd: list[str],
        *,
        timeout: int,
        on_output: Callable[[str], None],
        max_output_chars: int = 65536,
    ) -> ExecResult:
        """Stream decoded output as it arrives, retaining only a bounded transcript.

        Docker's high-level streaming exec does not return an exit code. Inspect
        the exec after the stream closes; never infer success from output.
        """
        api = self.client.api
        exec_id = api.exec_create(container.id, ["timeout", str(timeout), *cmd])["Id"]
        stream = api.exec_start(exec_id, stream=True)
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        retained: list[str] = []
        remaining = max_output_chars

        def emit(text: str) -> None:
            nonlocal remaining
            if text and remaining > 0:
                part = text[:remaining]
                retained.append(part)
                remaining -= len(part)
                on_output(part)

        try:
            for chunk in stream:
                emit(decoder.decode(chunk))
            emit(decoder.decode(b"", final=True))
        finally:
            stream.close()
        code = api.exec_inspect(exec_id).get("ExitCode")
        return ExecResult(exit_code=code if code is not None else -1, output="".join(retained))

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
