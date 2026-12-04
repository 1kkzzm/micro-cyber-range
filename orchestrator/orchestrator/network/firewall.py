"""Quy tắc iptables cho isolation giữa các sandbox (Step 9).

VẤN ĐỀ QUAN TRỌNG (team hay vấp): Docker bật `br_netfilter` và đặt
`iptables -P FORWARD DROP`. Khi đó frame đi QUA Linux bridge của ta cũng bị đưa
vào chain FORWARD -> bị DROP -> ping giữa 2 container cùng segment thất bại.
(Thuộc tính per-bridge nf_call_iptables=0 KHÔNG tắt được vì sysctl global = 1.)

Giải pháp: chain riêng CR-FORWARD, được gọi từ DOCKER-USER:

    -N CR-FORWARD
    -I DOCKER-USER 1 -j CR-FORWARD
    # mỗi bridge khi tạo (orchestrator chèn lên đầu):
    -I CR-FORWARD 1 -i cbXXXXXXNN -o cbXXXXXXNN -j ACCEPT    # chỉ trong cùng segment
    # đuôi cố định (setup 1 lần):
    -A CR-FORWARD -i cb+ -j DROP                              # mọi thứ khác từ sandbox
    -A CR-FORWARD -o cb+ -j DROP                              # mọi thứ khác vào sandbox
    -A CR-FORWARD -j RETURN

=> Traffic chỉ đi được giữa các port của CÙNG một bridge (L2). Không có đường
L3 nào vì bridge không có IP trên host. Đây là cơ sở cho "0% packet leak".
Base chain được tạo bởi deploy/security/host-isolation.sh (setup.sh gọi); hàm
`ensure_base_chain` ở đây làm đúng việc đó để orchestrator tự chạy được độc lập.
"""

from __future__ import annotations

import re
import subprocess

from .. import naming

CHAIN = "CR-FORWARD"
DOCKER_USER = "DOCKER-USER"
BRIDGE_WILDCARD = f"{naming.BRIDGE_PREFIX}+"  # iptables: "cb+" = mọi interface bắt đầu bằng cb

# Đuôi cố định của CR-FORWARD (thứ tự quan trọng: DROP trước, RETURN cuối).
TAIL_RULES: list[tuple[str, ...]] = [
    ("-i", BRIDGE_WILDCARD, "-j", "DROP"),
    ("-o", BRIDGE_WILDCARD, "-j", "DROP"),
    ("-j", "RETURN"),
]

_ACCEPT_RE = re.compile(rf"^-A {CHAIN} -i (\S+) -o (\S+) -j ACCEPT$")


def _ipt(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    # -w: chờ xtables lock thay vì fail ngay khi Docker cũng đang sửa iptables.
    return subprocess.run(  # noqa: S603
        ["iptables", "-w", *args],  # noqa: S607
        capture_output=True,
        text=True,
        check=check,
    )


def _chain_exists(chain: str) -> bool:
    return _ipt("-n", "-L", chain, check=False).returncode == 0


def _rule_exists(chain: str, *rule: str) -> bool:
    """`iptables -C` trả exit 0 nếu rule đã có -> dùng để làm mọi thao tác idempotent."""
    return _ipt("-C", chain, *rule, check=False).returncode == 0


def _accept_rule(bridge: str) -> tuple[str, ...]:
    return ("-i", bridge, "-o", bridge, "-j", "ACCEPT")


def ensure_base_chain() -> None:
    """Tạo CR-FORWARD + jump từ DOCKER-USER + 3 rule đuôi nếu chưa có. Idempotent."""
    # DOCKER-USER do Docker tạo; nếu Docker chưa chạy lần nào thì tự tạo.
    if not _chain_exists(DOCKER_USER):
        _ipt("-N", DOCKER_USER)
    if not _chain_exists(CHAIN):
        _ipt("-N", CHAIN)
    if not _rule_exists(DOCKER_USER, "-j", CHAIN):
        _ipt("-I", DOCKER_USER, "1", "-j", CHAIN)
    for rule in TAIL_RULES:
        if not _rule_exists(CHAIN, *rule):
            _ipt("-A", CHAIN, *rule)


def allow_bridge(bridge: str) -> None:
    """Cho phép traffic vào-ra CÙNG một bridge. Gọi ngay sau create_segment.

    Chèn lên ĐẦU chain (-I ... 1) để nằm trước các rule DROP ở đuôi.
    """
    rule = _accept_rule(bridge)
    if not _rule_exists(CHAIN, *rule):
        _ipt("-I", CHAIN, "1", *rule)


def revoke_bridge(bridge: str) -> None:
    """Gỡ rule ACCEPT của bridge. Gọi trong teardown. Idempotent.

    Lặp `-D` cho tới khi hết để xử lý cả trường hợp rule bị chèn trùng nhiều lần.
    """
    rule = _accept_rule(bridge)
    for _ in range(16):  # chặn vòng lặp vô hạn nếu iptables lỗi lạ
        if _ipt("-D", CHAIN, *rule, check=False).returncode != 0:
            break


def list_allowed_bridges() -> list[str]:
    """Các bridge đang có rule ACCEPT trong CR-FORWARD (dùng để dọn rule mồ côi)."""
    res = _ipt("-S", CHAIN, check=False)
    if res.returncode != 0:
        return []
    out: list[str] = []
    for line in res.stdout.splitlines():
        m = _ACCEPT_RE.match(line.strip())
        if m and m.group(1) == m.group(2) and re.fullmatch(r"cb[0-9a-f]{8}", m.group(1)):
            out.append(m.group(1))
    return out
