"""Chuyển CheckSpec (DSL) -> lệnh shell chạy bên trong node nguồn + cách đánh giá.

Check luôn chạy TỪ BÊN TRONG sandbox (docker exec vào node `from`/`node`), nên
kiểm tra đúng góc nhìn mạng của học viên và không cần route từ host vào sandbox.

D15: kind `attack_blocked` chạy 1 lệnh probe tấn công trên node attacker và chỉ
đạt khi (a) exit code / regex chặn khớp (vd: HTTP 403) VÀ (b) output KHÔNG chứa
`forbidden_regex` (vd: flag `CR{...}` bị rò). `forbidden_regex` cũng áp dụng
cho mọi kind khác nếu được khai báo.
"""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass, replace

from orchestrator.topology.schema import CheckKind, CheckSpec


@dataclass
class CheckPlan:
    node: str  # node sẽ exec
    command: str  # lệnh shell
    expect_exit: int | None
    expect_regex: str | None
    forbidden_regex: str | None = None


def plan_check(spec: CheckSpec) -> CheckPlan:
    match spec.kind:
        case CheckKind.PING | CheckKind.PING_BLOCKED:
            target = _target(spec.target)
            plan = CheckPlan(
                _req(spec.source, "from"),
                f"ping -c 2 -W 1 {target}",
                0 if spec.kind == CheckKind.PING else 1,
                None,
            )
        case CheckKind.PORT_OPEN | CheckKind.PORT_CLOSED:
            if spec.port is None:
                raise ValueError("check thiếu port")
            udp = "-u " if spec.protocol == "udp" else ""
            plan = CheckPlan(
                _req(spec.source, "from"),
                f"nc {udp}-z -w 2 {_target(spec.target)} {spec.port}",
                0 if spec.kind == CheckKind.PORT_OPEN else 1,
                None,
            )
        case CheckKind.COMMAND:
            plan = CheckPlan(
                _req(spec.node, "node"),
                _req(spec.command, "command"),
                spec.expect_exit_code,
                spec.expect_regex,
            )
        case CheckKind.ATTACK_BLOCKED:
            # Probe tấn công chạy trên node attacker; đạt khi bị chặn và không rò flag.
            plan = CheckPlan(
                spec.node or _req(spec.source, "from"),
                _req(spec.command, "command"),
                spec.expect_exit_code,
                spec.expect_regex,
            )
        case CheckKind.HTTP_OK:
            plan = CheckPlan(
                _req(spec.source, "from"),
                f"curl -fsS --max-time 3 {shlex.quote(_http_url(spec))}",
                0,
                spec.expect_regex,
            )
        case CheckKind.HTTP_EXPLOIT:
            # --data-urlencode giữ payload SQLi nguyên vẹn; `|| true` biến việc
            # bị firewall chặn (curl exit 7/28) thành output rỗng, không phải lỗi check.
            # max-time 3 < timeout 5 của run_checks để curl kịp thoát trước wrapper.
            plan = CheckPlan(
                _req(spec.source, "from"),
                (
                    f"curl -sS --max-time 3 --get --data-urlencode {shlex.quote(_req(spec.query, 'query'))} "
                    f"{shlex.quote(_http_url(spec))} || true"
                ),
                0,
                None,
            )
        case CheckKind.FILE_CONTAINS:
            plan = CheckPlan(
                _req(spec.node, "node"),
                f"cat -- {shlex.quote(_req(spec.path, 'path'))}",
                0,
                _req(spec.expect_regex, "expect_regex"),
            )
        case _:
            raise ValueError(f"CheckKind không hỗ trợ: {spec.kind}")
    if spec.forbidden_regex:
        plan = replace(plan, forbidden_regex=spec.forbidden_regex)
    return plan


def plan_challenge_checks(spec: object) -> list[CheckPlan]:
    """Validate the entire stored check configuration before running any probe."""
    if not isinstance(spec, dict) or not isinstance(spec.get("check"), dict):
        raise ValueError("Cấu hình check không hợp lệ")
    hidden = spec.get("hidden_checks", [])
    if not isinstance(hidden, list):
        raise ValueError("hidden_checks phải là danh sách")
    plans = [plan_check(CheckSpec.model_validate(item)) for item in [spec["check"], *hidden]]
    for plan in plans:
        for pattern in (plan.expect_regex, plan.forbidden_regex):
            if pattern is not None:
                re.compile(pattern)
        if plan.expect_exit is None and plan.expect_regex is None:
            raise ValueError("Check cần ít nhất một điều kiện thành công")
    return plans


def evaluate(plan: CheckPlan, exit_code: int, output: str) -> bool:
    # Lenh loi/timeout/bi kill khong duoc tinh la dat. Chu y: `timeout` cua
    # BusyBox (image host/router) tra 143 (SIGTERM) khi het gio, khac voi GNU
    # timeout (image attacker) tra 124. Moi exit code >= 128 deu la chet vi
    # signal (128 + so signal: 137 SIGKILL, 143 SIGTERM...).
    if exit_code < 0 or exit_code >= 128 or exit_code in {124, 125, 126, 127}:
        return False
    if plan.expect_exit is not None and exit_code != plan.expect_exit:
        return False
    if plan.expect_regex is not None and not re.search(plan.expect_regex, output.strip()):
        return False
    if plan.forbidden_regex is not None and re.search(plan.forbidden_regex, output):
        return False
    return True


def _req(v: str | None, field: str) -> str:
    if not v:
        raise ValueError(f"check thiếu trường '{field}'")
    return v


def _target(value: str | None) -> str:
    target = _req(value, "target")
    if target.startswith("-"):
        raise ValueError("target không hợp lệ")
    return shlex.quote(target)


def _http_url(spec: CheckSpec) -> str:
    target = _req(spec.target, "target")
    if target.startswith("-") or any(char in target for char in " \t\r\n"):
        raise ValueError("HTTP target không hợp lệ")
    port = spec.port
    if port is None:
        raise ValueError("check thiếu port")
    path = _req(spec.path, "path")
    if not path.startswith("/"):
        raise ValueError("HTTP path phải bắt đầu bằng /")
    return f"http://{target}:{port}{path}"
