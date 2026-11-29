"""Run a declared benign traffic profile on its sandbox node."""

import uuid

from app.db.session import sync_session
from app.models import Sandbox, SandboxStatus, Scenario
from orchestrator.runtime import DockerRuntime
from orchestrator.topology import parse_topology
from orchestrator.traffic import traffic_command


def control_traffic(sandbox_id: str, profile_name: str, action: str) -> None:
    with sync_session() as db:
        sandbox = db.get(Sandbox, uuid.UUID(sandbox_id))
        if sandbox is None or sandbox.status != SandboxStatus.RUNNING:
            raise ValueError("Sandbox chưa chạy")
        scenario = db.get(Scenario, sandbox.scenario_id)
        node, command = traffic_command(
            parse_topology(scenario.topology_yaml), profile_name, action
        )
    runtime = DockerRuntime()
    try:
        result = runtime.exec(runtime.get_node(sandbox_id, node), command, timeout=15)
        if result.exit_code:
            raise RuntimeError(f"Traffic {action} trên {node} thất bại (exit {result.exit_code})")
    finally:
        runtime.client.close()
