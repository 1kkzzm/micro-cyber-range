"""CLI `crange` — dùng cho dev/test orchestrator độc lập với web.

Checkpoint tuần 4 (v0.5-alpha) yêu cầu: "script parse YAML và spawn 3-node network
có ping". Demo bằng:

    sudo crange validate topologies/examples/3-node-ping.yaml
    sudo crange up topologies/examples/3-node-ping.yaml --id demo0001
    sudo crange exec demo0001 h1 -- ping -c3 10.0.2.10
    sudo crange down demo0001
"""

from __future__ import annotations

import uuid
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from .exceptions import TopologyValidationError
from .topology import load_topology

app = typer.Typer(help="Cyber Range orchestrator CLI", no_args_is_help=True)
console = Console()


@app.command()
def validate(path: Path) -> None:
    """Validate file topology (không cần quyền root)."""
    try:
        topo = load_topology(path)
    except TopologyValidationError as exc:
        console.print("[red]Topology không hợp lệ:[/red]")
        for err in exc.errors:
            console.print(f"  • {err}")
        raise typer.Exit(1) from exc
    table = Table(title=f"{topo.metadata.title} ({len(topo.nodes)} nodes)")
    for col in ("node", "kind", "image", "interfaces"):
        table.add_column(col)
    for n in topo.nodes:
        ifs = ", ".join(f"{i.name}@{i.network}={i.ip or '-'}" for i in n.interfaces)
        table.add_row(n.name, n.kind.value, n.image, ifs)
    console.print(table)
    console.print("[green]OK[/green]")


@app.command()
def up(path: Path, id: str = typer.Option(None, help="sandbox id (mặc định: uuid4)")) -> None:
    """Provision sandbox từ file topology (cần root)."""
    from .engine import Orchestrator

    topo = load_topology(path)
    sandbox_id = id or str(uuid.uuid4())
    state = Orchestrator().provision(
        sandbox_id, topo, base_dir=path.parent, on_event=lambda e: console.print(e)
    )
    console.print(f"[green]Sandbox {sandbox_id} up trong {state.provision_seconds}s[/green]")


@app.command()
def down(sandbox_id: str) -> None:
    """Teardown sandbox (dọn container, veth, bridge)."""
    from .engine import Orchestrator

    Orchestrator().teardown(sandbox_id)
    console.print(f"[green]Đã xóa {sandbox_id}[/green]")


@app.command("ls")
def list_sandboxes() -> None:
    """Liệt kê sandbox đang có (theo label cyberrange.sandbox)."""
    # TODO(INFRA): docker ps --filter label=cyberrange.managed=true, group theo sandbox
    raise NotImplementedError


@app.command("exec")
def exec_cmd(sandbox_id: str, node: str, cmd: list[str]) -> None:
    """Chạy lệnh trong 1 node: crange exec <id> <node> -- ping -c3 10.0.0.1"""
    # TODO(INFRA): DockerRuntime().exec(container cr-<sid>-<node>, cmd) rồi in output
    raise NotImplementedError


@app.command()
def cleanup() -> None:
    """Dọn MỌI tài nguyên cyberrange mồ côi (container/veth/bridge)."""
    # TODO(INFRA): dùng naming prefix + label; in bảng những gì đã xóa
    raise NotImplementedError


if __name__ == "__main__":
    app()
