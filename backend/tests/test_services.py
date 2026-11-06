import pytest

from app.models import SandboxStatus as S
from app.services import checks, flag_service
from app.services.sandbox_service import can_transition
from app.workers.tasks.attacks import build_attack_command
from orchestrator.topology.schema import CheckSpec


def test_flag_is_deterministic_and_unique_per_sandbox():
    f1 = flag_service.generate_flag("sbx-1", "sqli-flag")
    assert f1 == flag_service.generate_flag("sbx-1", "sqli-flag")
    assert f1 != flag_service.generate_flag("sbx-2", "sqli-flag")
    assert f1.startswith("CR{") and f1.endswith("}")
    assert flag_service.verify_flag("sbx-1", "sqli-flag", f"  {f1}\n")
    assert not flag_service.verify_flag("sbx-2", "sqli-flag", f1)


def test_state_machine():
    assert can_transition(S.PENDING, S.PROVISIONING)
    assert can_transition(S.RUNNING, S.STOPPING)
    assert not can_transition(S.DESTROYED, S.RUNNING)
    assert not can_transition(S.PENDING, S.RUNNING)


def test_ping_check_plan_and_evaluate():
    plan = checks.plan_check(
        CheckSpec.model_validate({"kind": "ping", "from": "h1", "target": "10.0.2.10"})
    )
    assert plan.node == "h1"
    assert plan.command.startswith("ping")
    assert checks.evaluate(plan, 0, "2 received")
    assert not checks.evaluate(plan, 1, "")


def test_attack_command_rejects_path_traversal():
    assert build_attack_command("nmap_scan.sh", {"target": "10.0.0.0/24"}) == [
        "/opt/attacks/nmap_scan.sh",
        "--target",
        "10.0.0.0/24",
    ]
    with pytest.raises(ValueError):
        build_attack_command("../../bin/sh", {})
