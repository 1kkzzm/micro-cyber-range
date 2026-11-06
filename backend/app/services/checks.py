"""Chuyển CheckSpec (DSL) -> lệnh shell chạy bên trong node nguồn + cách đánh giá.

Check luôn chạy TỪ BÊN TRONG sandbox (docker exec vào node `from`/`node`), nên
kiểm tra đúng góc nhìn mạng của học viên và không cần route từ host vào sandbox.
"""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass

from orchestrator.topology.schema import CheckKind, CheckSpec


@dataclass
class CheckPlan:
    node: str  # node sẽ exec
    command: str  # lệnh shell
    expect_exit: int | None
    expect_regex: str | None


def plan_check(spec: CheckSpec) -> CheckPlan:
    match spec.kind:
        case CheckKind.PING:
            return CheckPlan(
                node=_req(spec.source, "from"),
                command=f"ping -c 2 -W 1 {shlex.quote(_req(spec.target, 'target'))}",
                expect_exit=0,
                expect_regex=None,
            )
        case CheckKind.PING_BLOCKED:
            # TODO(SEC): như PING nhưng expect_exit=1 (không có reply)
            raise NotImplementedError
        case CheckKind.PORT_OPEN | CheckKind.PORT_CLOSED:
            # TODO(SEC): `nc -z -w 2 <target> <port>` (thêm -u nếu udp);
            #   PORT_OPEN expect 0, PORT_CLOSED expect != 0 -> dùng expect_exit=None + logic riêng
            raise NotImplementedError
        case CheckKind.COMMAND:
            # TODO(SEC): node=spec.node, command=spec.command, expect theo spec
            raise NotImplementedError
        case CheckKind.FILE_CONTAINS:
            # TODO(SEC): `cat <path>` + expect_regex
            raise NotImplementedError
    raise ValueError(f"CheckKind không hỗ trợ: {spec.kind}")


def evaluate(plan: CheckPlan, exit_code: int, output: str) -> bool:
    if plan.expect_exit is not None and exit_code != plan.expect_exit:
        return False
    if plan.expect_regex is not None and not re.search(plan.expect_regex, output.strip()):
        return False
    return True


def _req(v: str | None, field: str) -> str:
    if not v:
        raise ValueError(f"check thiếu trường '{field}'")
    return v
