"""Orchestrator engine: Topology -> sandbox đang chạy (và ngược lại).

Luồng provision (mục tiêu < 15s cho 5 node, xem docs/09-testing-benchmarks.md):

    validate ─► tạo bridges ─► tạo containers (song song) ─► attach veth (song song
    theo node) ─► routes ─► copy files + inject flags ─► exec post-start ─► IDS mirror

Nguyên tắc:
  * Idempotent & rollback: lỗi ở bất kỳ bước nào -> teardown phần đã tạo rồi raise.
  * Không phụ thuộc DB: input là Topology + sandbox_id, output là SandboxState.
  * Callback `on_event(event: dict)` để backend đẩy tiến độ qua WebSocket.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import naming
from .network import NetworkDriver, get_driver
from .runtime import DockerRuntime
from .state import NetworkState, SandboxState
from .topology.schema import Topology

log = logging.getLogger(__name__)

EventCallback = Callable[[dict], None]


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
        self.net = network or get_driver()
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
        state = SandboxState(sandbox_id=sandbox_id)
        try:
            self._create_networks(sandbox_id, topo, state, on_event)
            self._create_nodes(sandbox_id, topo, state, on_event)
            self._wire_interfaces(sandbox_id, topo, state, on_event)
            self._apply_routes(topo, state)
            self._copy_files_and_flags(topo, state, base_dir, flags or {})
            self._post_exec(topo, state)
            self._setup_ids_mirror(topo, state)
        except Exception:
            log.exception("Provision %s thất bại -> rollback", sandbox_id)
            on_event({"type": "provision.failed", "sandbox_id": sandbox_id})
            self.teardown(sandbox_id, state)
            raise
        state.provision_seconds = round(time.perf_counter() - t0, 2)
        on_event({"type": "provision.done", "seconds": state.provision_seconds})
        return state

    def teardown(self, sandbox_id: str, state: SandboxState | None = None) -> None:
        """Xóa container -> veth -> bridge. Không được để lại tài nguyên mồ côi.

        Dựa vào label + prefix tên (không chỉ dựa vào `state`) để vẫn dọn được
        khi worker chết giữa chừng và state bị mất.
        """
        # TODO(INFRA) [Step 3]:
        #   1. self.runtime.remove_sandbox_containers(sandbox_id)
        #      (xóa container -> netns biến mất -> veth peer bị kernel xóa theo)
        #   2. sid = naming.short_id(sandbox_id)
        #      managed = self.net.list_managed()
        #      xóa mọi veth bắt đầu bằng f"cv{sid}" còn sót, rồi mọi bridge f"cb{sid}"
        #   3. Bọc từng bước try/except, gom lỗi -> raise TeardownError cuối cùng.
        raise NotImplementedError

    def node_action(self, sandbox_id: str, node: str, action: str) -> None:
        """start | stop | restart một node.

        LƯU Ý: restart container -> netns MỚI -> mất hết veth! Phải re-attach
        interface sau khi start lại (gọi lại _wire_interfaces cho riêng node đó).
        """
        # TODO(INFRA) [Step 5 - Node Control Panel]
        raise NotImplementedError

    # ------------------------------------------------------------------ #
    # Các bước nội bộ
    # ------------------------------------------------------------------ #
    def _create_networks(
        self, sid: str, topo: Topology, state: SandboxState, on_event: EventCallback
    ) -> None:
        for idx, net in enumerate(topo.networks):
            br = naming.bridge_name(sid, idx)
            self.net.create_segment(br)
            state.networks[net.name] = NetworkState(name=net.name, bridge=br)
        on_event({"type": "provision.step", "step": "networks", "count": len(topo.networks)})

    def _create_nodes(
        self, sid: str, topo: Topology, state: SandboxState, on_event: EventCallback
    ) -> None:
        # TODO(INFRA) [Step 3]: chạy song song bằng ThreadPoolExecutor(self.max_workers):
        #   for node in topo.nodes: runtime.create_and_start(sid, node, topo.resources_for(node), env)
        #   -> state.nodes[node.name] = NodeState(..., pid=pid, status="running")
        #   on_event({"type": "node.status", "node": name, "status": "running"}) mỗi node
        _ = ThreadPoolExecutor  # dùng ở đây
        raise NotImplementedError

    def _wire_interfaces(
        self, sid: str, topo: Topology, state: SandboxState, on_event: EventCallback
    ) -> None:
        # TODO(INFRA) [Step 2/3]: với node index i, interface index j:
        #   host_if = naming.veth_host_name(sid, i, j)
        #   self.net.attach(bridge=state.networks[iface.network].bridge,
        #                   container_pid=state.nodes[node.name].pid,
        #                   host_ifname=host_if, container_ifname=iface.name, ip_cidr=iface.ip)
        #   cập nhật state.nodes[...].interfaces và state.networks[...].members
        #   (Node IDS: interface của IDS KHÔNG attach vào bridge — xem _setup_ids_mirror)
        raise NotImplementedError

    def _apply_routes(self, topo: Topology, state: SandboxState) -> None:
        # TODO(INFRA): for node in topo.nodes: for r in node.routes: self.net.add_route(...)
        raise NotImplementedError

    def _copy_files_and_flags(
        self, topo: Topology, state: SandboxState, base_dir: Path, flags: dict[str, str]
    ) -> None:
        # TODO(INFRA+SEC):
        #   - FileMount: đọc (base_dir / f.src), chặn path traversal (resolve() phải nằm
        #     trong base_dir), runtime.put_file(container, f.dst, bytes, int(f.mode, 8))
        #   - Challenge type=flag: put_file(node, inject.path, flags[key].encode(), 0o640)
        raise NotImplementedError

    def _post_exec(self, topo: Topology, state: SandboxState) -> None:
        # TODO(INFRA): chạy node.exec theo thứ tự (vd: khởi động FRR sau khi có interface)
        raise NotImplementedError

    def _setup_ids_mirror(self, topo: Topology, state: SandboxState) -> None:
        # TODO(INFRA) [Step 7]: nếu topo.monitoring.ids:
        #   sources = veth host của mọi member trong các network được monitor
        #   target  = veth host của interface IDS
        #   self.net.mirror_to(source_ifnames=sources, target_ifname=target)
        if topo.monitoring.ids is None:
            return
        raise NotImplementedError
