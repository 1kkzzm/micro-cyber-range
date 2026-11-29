"""CLI `crange` — dùng cho dev/test orchestrator độc lập với web.

Checkpoint giữa kỳ (v0.5-alpha) yêu cầu: "script parse YAML và spawn 3-node network
có ping". Demo bằng:

    sudo crange validate topologies/examples/3-node-ping.yaml
    sudo crange up topologies/examples/3-node-ping.yaml --id demo0001
    sudo crange exec demo0001 h1 -- ping -c3 10.0.2.10
    sudo crange down demo0001
"""

from __future__ import annotations

import os
import re
import uuid
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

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
    table = Table(title=f"Sandbox {sandbox_id}")
    for col in ("node", "container", "pid", "interfaces"):
        table.add_column(col)
    for n in state.nodes.values():
        ifs = ", ".join(f"{k}<->{v}" for k, v in n.interfaces.items())
        table.add_row(n.name, n.container_name, str(n.pid), ifs or "-")
    console.print(table)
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
    from .naming import LABEL_KIND, LABEL_NODE, LABEL_SANDBOX
    from .runtime import DockerRuntime

    containers = DockerRuntime().list_managed()
    if not containers:
        console.print("Không có sandbox nào.")
        return
    table = Table(title=f"{len(containers)} container cyberrange")
    for col in ("sandbox", "node", "kind", "status", "container"):
        table.add_column(col)
    rows = sorted(
        containers, key=lambda c: (c.labels.get(LABEL_SANDBOX, ""), c.labels.get(LABEL_NODE, ""))
    )
    for c in rows:
        table.add_row(
            c.labels.get(LABEL_SANDBOX, "?"),
            c.labels.get(LABEL_NODE, "?"),
            c.labels.get(LABEL_KIND, "?"),
            c.status,
            c.name,
        )
    console.print(table)


@app.command("exec", context_settings={"ignore_unknown_options": True})
def exec_cmd(sandbox_id: str, node: str, cmd: list[str]) -> None:
    """Chạy lệnh trong 1 node: crange exec <id> <node> -- ping -c3 10.0.0.1"""
    from .runtime import DockerRuntime

    rt = DockerRuntime()
    container = rt.get_node(sandbox_id, node)  # chấp nhận UUID đầy đủ hoặc >= 6 ký tự đầu
    res = rt.exec(container, cmd)
    console.print(res.output, end="", markup=False, highlight=False)
    raise typer.Exit(res.exit_code)


@app.command("vpn-config")
def vpn_config(
    output: Path,
    private_key_file: Path = typer.Option(..., help="File khóa riêng của peer"),
    server_key_file: Path = typer.Option(..., help="File khóa công khai của VPN node"),
    peer_ipv4: str = typer.Option(...),
    lab_subnet: str = typer.Option(...),
    endpoint_host: str = typer.Option(...),
    endpoint_port: int = typer.Option(...),
) -> None:
    """Tạo file cấu hình WireGuard để thử với peer đã được cấp trong lab."""
    from .wireguard import render_client_config

    if not re.fullmatch(r"[A-Za-z0-9_=+.-]{1,15}\.conf", output.name):
        raise typer.BadParameter(
            "Dùng tên interface tối đa 15 ký tự và đuôi .conf", param_hint="output"
        )
    try:
        private_key = private_key_file.read_text(encoding="ascii").removesuffix("\n")
        server_key = server_key_file.read_text(encoding="ascii").removesuffix("\n")
    except (OSError, UnicodeError):
        typer.echo("Không đọc được file khóa WireGuard.", err=True)
        raise typer.Exit(1) from None
    try:
        config = render_client_config(
            client_private_key=private_key,
            server_public_key=server_key,
            peer_ipv4=peer_ipv4,
            lab_subnet=lab_subnet,
            endpoint_host=endpoint_host,
            endpoint_port=endpoint_port,
        )
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from None

    try:
        with TemporaryDirectory(dir=output.parent) as directory:
            with NamedTemporaryFile("w", encoding="ascii", dir=directory, delete=False) as file:
                file.write(config)
            os.link(file.name, output)
    except FileExistsError:
        typer.echo("File cấu hình đã tồn tại.", err=True)
        raise typer.Exit(1) from None
    except OSError:
        typer.echo("Không ghi được file cấu hình WireGuard.", err=True)
        raise typer.Exit(1) from None


@app.command()
def cleanup(
    keep: list[str] = typer.Option([], "--keep", help="sandbox_id cần giữ lại (lặp được)"),
) -> None:
    """Dọn MỌI tài nguyên cyberrange mồ côi (container/veth/bridge/rule iptables)."""
    from .engine import Orchestrator

    removed = Orchestrator().cleanup_orphans(keep=keep)
    table = Table(title="Đã dọn")
    table.add_column("loại")
    table.add_column("số lượng", justify="right")
    table.add_column("tên")
    for kind, names in removed.items():
        table.add_row(kind, str(len(names)), ", ".join(names) or "-")
    console.print(table)


if __name__ == "__main__":
    app()
