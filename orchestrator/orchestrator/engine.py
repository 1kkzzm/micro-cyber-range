"""Orchestrator engine: Topology -> sandbox đang chạy (và ngược lại).

Luồng provision (mục tiêu < 15s cho 5 node, xem docs/09-testing-benchmarks.md):

    validate ─► tạo bridges ─► tạo containers (song song) ─► attach veth (song song
    theo node) ─► routes ─► copy files + inject flags ─► exec post-start ─► IDS mirror

Nguyên tắc:
  * Idempotent & rollback: lỗi ở bất kỳ bước nào -> teardown phần đã tạo rồi raise.
  * Không phụ thuộc DB: input là Topology + sandbox_id, output là SandboxState.
  * Callback `on_event(event: dict)` để backend đẩy tiến độ qua WebSocket.
  * Tên mọi tài nguyên suy ra được từ (sandbox_id, vị trí node/network trong YAML)
    -> teardown/cleanup không cần state cũ vẫn tìm lại được.
"""

from __future__ import annotations

import base64
import codecs
import gzip
import logging
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath

from . import naming
from .exceptions import ProvisionError, TeardownError
from .network import NetworkDriver, driver_name_from_env, firewall, get_driver
from .network.docker_net import DockerNetworkDriver
from .runtime import DockerRuntime
from .state import NetworkState, NodeState, SandboxState
from .topology.schema import Node, NodeKind, Topology
from .traffic import traffic_command

log = logging.getLogger(__name__)

EventCallback = Callable[[dict], None]

POST_EXEC_TIMEOUT = 60  # giây cho mỗi lệnh `exec` sau khi start (vd: frrinit.sh restart)


def _noop(_: dict) -> None:
    return None


class Orchestrator:
    def __init__(
        self,
        runtime: DockerRuntime | None = None,
        network: NetworkDriver | None = None,
        max_workers: int = 8,
    ) -> None:
        self.runtime = runtime or DockerRuntime()
        self.net = network or get_driver(driver_name_from_env())
        self.max_workers = max_workers

    # ------------------------------------------------------------------ #
    # Public API (được Celery task gọi)
    # ------------------------------------------------------------------ #
    def provision(
        self,
        sandbox_id: str,
        topo: Topology,
        *,
        base_dir: Path,
        flags: dict[str, str] | None = None,
        on_event: EventCallback = _noop,
    ) -> SandboxState:
        """Dựng toàn bộ sandbox.

        Args:
            base_dir: thư mục chứa file topology (để resolve FileMount.src).
            flags: {challenge_key: flag_value} do backend sinh (HMAC per-sandbox).
        """
        t0 = time.perf_counter()
        self.runtime.require_apparmor()
        state = SandboxState(sandbox_id=sandbox_id)
        try:
            self._create_networks(sandbox_id, topo, state, on_event)
            self._create_nodes(sandbox_id, topo, state, on_event)
            self._wire_interfaces(sandbox_id, topo, state, on_event)
            self._apply_routes(topo, state)
            self._copy_files_and_flags(topo, state, base_dir, flags or {})
            self._post_exec(topo, state)
            self._setup_ids_mirror(topo, state)
            for profile in topo.traffic:
                if profile.autostart:
                    source, command = traffic_command(topo, profile.name, "start")
                    container = self.runtime.get(state.nodes[source].container_id)
                    result = self.runtime.exec(container, command, timeout=15)
                    if result.exit_code:
                        raise ProvisionError(
                            f"Không thể khởi động traffic {profile.name} trên {source}"
                        )

        except Exception:
            log.exception("Provision %s thất bại -> rollback", sandbox_id)
            on_event({"type": "provision.failed", "sandbox_id": sandbox_id})
            try:
                self.teardown(sandbox_id, state)
            except TeardownError:
                log.exception("Rollback %s chưa sạch -> để cleanup_orphans xử lý", sandbox_id)
            raise
        state.provision_seconds = round(time.perf_counter() - t0, 2)
        on_event({"type": "provision.done", "seconds": state.provision_seconds})
        return state

    def teardown(self, sandbox_id: str, state: SandboxState | None = None) -> None:
        """Xóa container -> veth -> bridge. Không được để lại tài nguyên mồ côi.

        Dựa vào label + prefix tên (không chỉ dựa vào `state`) để vẫn dọn được
        khi worker chết giữa chừng và state bị mất. Gọi nhiều lần không lỗi.
        """
        errors: list[str] = []

        # 1. Container trước: container chết -> netns biến mất -> kernel tự xóa veth peer
        #    (và đầu host của cặp veth đó).
        try:
            removed = self.runtime.remove_sandbox_containers(sandbox_id)
            log.debug("Đã xóa container: %s", removed)
        except Exception as exc:  # noqa: BLE001 - gom lỗi, vẫn dọn tiếp phần mạng
            errors.append(f"containers: {exc}")

        # 2. Mạng: theo prefix sid (cv<sid>*, cb<sid>*), không tin vào `state`.
        sid = naming.short_id(sandbox_id)
        try:
            managed = self.net.list_managed()
        except Exception as exc:  # noqa: BLE001
            errors.append(f"list_managed: {exc}")
            managed = {"veths": [], "bridges": []}

        # veth còn sót (vd: interface IDS không có bridge, hoặc container đã bị xóa tay)
        for veth in managed["veths"]:
            if veth.startswith(f"{naming.VETH_HOST_PREFIX}{sid}"):
                try:
                    self.net.delete_link(veth)
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"veth {veth}: {exc}")
        # bridge cuối cùng (delete_segment cũng gỡ rule firewall của bridge)
        for br in managed["bridges"]:
            if br.startswith(f"{naming.BRIDGE_PREFIX}{sid}"):
                try:
                    self.net.delete_segment(br)
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"bridge {br}: {exc}")

        if errors:
            raise TeardownError(f"Teardown {sandbox_id} chưa sạch: " + "; ".join(errors))

    def node_action(
        self,
        sandbox_id: str,
        node: str,
        action: str,
        *,
        topology: Topology,
        state: SandboxState,
    ) -> None:
        """Preserve the container filesystem and rewire its new network namespace."""
        if state.sandbox_id != sandbox_id or action not in {"start", "stop", "restart"}:
            raise ValueError("Invalid node operation")
        spec = topology.node(node)
        position = next(i for i, item in enumerate(topology.nodes) if item.name == node)
        current = state.nodes[node]
        container = self.runtime.get(current.container_id)
        if container.labels.get(naming.LABEL_SANDBOX) != sandbox_id:
            raise ProvisionError("Container ownership does not match sandbox")
        container.reload()
        running = bool(container.attrs["State"].get("Running"))
        if action == "start" and running and current.status == "running":
            return
        if action != "stop":
            self.runtime.require_apparmor()
        if action in {"stop", "restart"} and running:
            container.stop(timeout=5)
        if action == "stop":
            current.status, current.pid = "stopped", None
            return
        if not running or action == "restart":
            container.start()
        try:
            current.pid = self.runtime.wait_pid(container)
            if not isinstance(self.net, DockerNetworkDriver):
                for host_if in current.interfaces.values():
                    self.net.delete_link(host_if)
                current.interfaces = self._wire_node(sandbox_id, position, spec, state)
            self._apply_node_routes(spec, current)
            current.status = "running"
            ids = topology.monitoring.ids
            if ids and (
                ids.node == node or any(i.network in ids.networks for i in spec.interfaces)
            ):
                self._setup_ids_mirror(topology, state)
        except Exception:
            container.stop(timeout=5)
            current.status, current.pid = "error", None
            raise

    def cleanup_orphans(self, keep: Iterable[str] = ()) -> dict[str, list[str]]:
        """Dọn mọi tài nguyên cyberrange KHÔNG thuộc các sandbox trong `keep`.

        Args:
            keep: sandbox_id (UUID đầy đủ) còn active trong DB. Rỗng = dọn tất cả.
        Returns:
            {"containers": [...], "veths": [...], "bridges": [...], "rules": [...]}
        """
        keep_ids = set(keep)
        keep_sids = {naming.short_id(s) for s in keep_ids}
        out: dict[str, list[str]] = {"containers": [], "veths": [], "bridges": [], "rules": []}

        for c in self.runtime.list_managed():
            if c.labels.get(naming.LABEL_SANDBOX) in keep_ids:
                continue
            try:
                c.remove(force=True, v=True)
                out["containers"].append(c.name)
            except Exception:  # noqa: BLE001
                log.exception("Không xóa được container %s", c.name)

        def _sid_of(name: str, prefix: str) -> str:
            return name[len(prefix) : len(prefix) + 6]

        managed = self.net.list_managed()
        for veth in managed["veths"]:
            if _sid_of(veth, naming.VETH_HOST_PREFIX) not in keep_sids:
                self.net.delete_link(veth)
                out["veths"].append(veth)
        for br in managed["bridges"]:
            if _sid_of(br, naming.BRIDGE_PREFIX) not in keep_sids:
                self.net.delete_segment(br)
                out["bridges"].append(br)

        # Rule ACCEPT mồ côi (bridge đã mất nhưng rule còn, vd: ai đó `ip link del` tay)
        if getattr(self.net, "manage_firewall", False):
            for br in firewall.list_allowed_bridges():
                if _sid_of(br, naming.BRIDGE_PREFIX) not in keep_sids:
                    firewall.revoke_bridge(br)
                    out["rules"].append(br)
        return out

    # ------------------------------------------------------------------ #
    # Các bước nội bộ
    # ------------------------------------------------------------------ #
    def _create_networks(
        self, sid: str, topo: Topology, state: SandboxState, on_event: EventCallback
    ) -> None:
        for idx, net in enumerate(topo.networks):
            br = naming.bridge_name(sid, idx)
            self.net.create_segment(br, subnet=net.subnet, sandbox_id=sid)
            state.networks[net.name] = NetworkState(name=net.name, bridge=br)
        on_event({"type": "provision.step", "step": "networks", "count": len(topo.networks)})

    def _create_nodes(
        self, sid: str, topo: Topology, state: SandboxState, on_event: EventCallback
    ) -> None:
        """Tạo container cho mọi node SONG SONG (Docker API chủ yếu chờ I/O)."""

        def _start(node: Node):
            container, pid = self.runtime.create_and_start(sid, node, topo.resources_for(node), {})
            return node, container, pid

        errors: list[BaseException] = []
        workers = max(1, min(self.max_workers, len(topo.nodes)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(_start, n) for n in topo.nodes]
            # Duyệt theo thứ tự submit để state.nodes giữ đúng thứ tự YAML.
            for fut in futures:
                try:
                    node, container, pid = fut.result()
                except Exception as exc:  # noqa: BLE001 - chờ hết các future khác rồi mới raise
                    errors.append(exc)
                    continue
                state.nodes[node.name] = NodeState(
                    name=node.name,
                    kind=node.kind.value,
                    container_id=container.id,
                    container_name=container.name,
                    pid=pid,
                    status="running",
                )
                on_event({"type": "node.status", "node": node.name, "status": "running"})
        if errors:
            raise ProvisionError(f"Tạo {len(errors)} container thất bại: {errors[0]}") from errors[
                0
            ]

    @staticmethod
    def _bridge_for(node: Node, network: str, state: SandboxState) -> str | None:
        """Interface của node IDS KHÔNG gắn vào bridge (chỉ nhận mirror) -> None."""
        if node.kind == NodeKind.IDS:
            return None
        return state.networks[network].bridge

    def _wire_node(self, sid: str, i: int, node: Node, state: SandboxState) -> dict[str, str]:
        ns = state.nodes[node.name]
        pid = ns.pid
        if not pid:
            raise ProvisionError(f"Node {node.name} chưa có PID")
        wired: dict[str, str] = {}
        for j, iface in enumerate(node.interfaces):
            host_if = naming.veth_host_name(sid, i, j)
            self.net.attach(
                bridge=self._bridge_for(node, iface.network, state),
                container_pid=pid,
                host_ifname=host_if,
                container_ifname=iface.name,
                # Node VM: ethN của container chỉ là dây L2 nối sang tap của QEMU; IP được
                # cấu hình BÊN TRONG guest (images/vm/entrypoint.sh, qua CR_VM_NET).
                ip_cidr=None if node.kind == NodeKind.VM else iface.ip,
                container=ns.container_id,
            )
            wired[iface.name] = host_if
        return wired

    def _wire_interfaces(
        self, sid: str, topo: Topology, state: SandboxState, on_event: EventCallback
    ) -> None:
        """Mỗi interface = 1 veth pair. Song song theo node, tuần tự trong 1 node."""

        jobs = [(i, n) for i, n in enumerate(topo.nodes) if n.interfaces]
        if not jobs:
            return
        with ThreadPoolExecutor(max_workers=max(1, min(self.max_workers, len(jobs)))) as pool:
            futures = {n.name: pool.submit(self._wire_node, sid, i, n, state) for i, n in jobs}
            results = {name: fut.result() for name, fut in futures.items()}

        # Cập nhật state theo thứ tự YAML (deterministic).
        for _, node in jobs:
            state.nodes[node.name].interfaces.update(results[node.name])
            for iface in node.interfaces:
                if self._bridge_for(node, iface.network, state) is not None:
                    state.networks[iface.network].members.append(f"{node.name}:{iface.name}")
        on_event({"type": "provision.step", "step": "interfaces", "count": len(jobs)})

    def _apply_routes(self, topo: Topology, state: SandboxState) -> None:
        for node in topo.nodes:
            self._apply_node_routes(node, state.nodes[node.name])

    def _apply_node_routes(self, node: Node, runtime: NodeState) -> None:
        if node.kind == NodeKind.VM:
            return  # NoCloud sets routes inside the guest.
        for route in node.routes:
            self.net.add_route(
                container_pid=runtime.pid,
                dst=route.dst,
                via=route.via,
                container=runtime.container_id,
            )

    def _copy_files_and_flags(
        self, topo: Topology, state: SandboxState, base_dir: Path, flags: dict[str, str]
    ) -> None:
        root = base_dir.resolve()

        def write(node: str, dst: str, data: bytes, mode: int) -> None:
            path = PurePosixPath(dst)
            if not path.is_absolute() or ".." in path.parts or not path.name:
                raise ProvisionError(f"Đường dẫn đích không hợp lệ: {dst}")
            container = self.runtime.get(state.nodes[node].container_id)
            self.runtime.put_file(container, dst, data, mode)

        for node in topo.nodes:
            for mount in node.files:
                source = (root / mount.src).resolve()
                if (
                    Path(mount.src).is_absolute()
                    or not source.is_relative_to(root)
                    or not source.is_file()
                ):
                    raise ProvisionError(f"File nguồn không thuộc scenario: {mount.src}")
                mode = int(mount.mode, 8)
                if not 0 <= mode <= 0o777:
                    raise ProvisionError("Mode của file không hợp lệ")
                write(node.name, mount.dst, source.read_bytes(), mode)
        for challenge in topo.challenges:
            if challenge.type == "flag" and challenge.flag and challenge.flag.inject:
                if challenge.key not in flags:
                    raise ProvisionError(f"Thiếu flag cho challenge {challenge.key}")
                injection = challenge.flag.inject
                content = (injection.content or "{flag}").replace("{flag}", flags[challenge.key])
                data = content.encode()
                match injection.encoding:
                    case "base64":
                        data = base64.b64encode(data)
                    case "hex":
                        data = data.hex().encode()
                    case "rot13":
                        data = codecs.encode(content, "rot_13").encode()
                    case "gzip":
                        data = gzip.compress(data, mtime=0)
                write(injection.node, injection.path, data, 0o644)

    def _post_exec(self, topo: Topology, state: SandboxState) -> None:
        """Chạy node.exec SAU khi đã có interface (vd: FRR phải thấy eth1..N mới chạy OSPF).

        Tuần tự trong 1 node (đúng thứ tự YAML), song song giữa các node.
        """
        jobs = [n for n in topo.nodes if n.exec]
        if not jobs:
            return

        def _run(node: Node) -> None:
            container = self.runtime.get(state.nodes[node.name].container_id)
            for cmd in node.exec:
                res = self.runtime.exec(container, cmd, timeout=POST_EXEC_TIMEOUT)
                if res.exit_code != 0:
                    raise ProvisionError(
                        f"{node.name}: lệnh '{cmd}' lỗi (exit {res.exit_code}): "
                        f"{res.output.strip()[-500:]}"
                    )

        with ThreadPoolExecutor(max_workers=max(1, min(self.max_workers, len(jobs)))) as pool:
            for fut in [pool.submit(_run, n) for n in jobs]:
                fut.result()

    def _setup_ids_mirror(self, topo: Topology, state: SandboxState) -> None:
        ids = topo.monitoring.ids
        if ids is None:
            return
        sensor = state.nodes[ids.node]
        if sensor.status != "running":
            return
        if "eth1" not in sensor.interfaces:
            raise ProvisionError("IDS cần interface eth1 để nhận traffic mirror")
        sources = []
        for network in ids.networks:
            for member in state.networks[network].members:
                node, iface = member.split(":")
                if state.nodes[node].status == "running":
                    sources.append(state.nodes[node].interfaces[iface])
        self.net.mirror_to(source_ifnames=sources, target_ifname=sensor.interfaces["eth1"])
