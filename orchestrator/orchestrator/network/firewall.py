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
Base chain được tạo bởi deploy/security/host-isolation.sh (setup.sh gọi).
"""

from __future__ import annotations

import subprocess

CHAIN = "CR-FORWARD"


def _ipt(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["iptables", "-w", *args],
        capture_output=True,
        text=True,  # noqa: S603,S607
        check=check,
    )


def ensure_base_chain() -> None:
    # TODO(INFRA) [Step 9]: idempotent — tạo CR-FORWARD + jump từ DOCKER-USER + 3 rule đuôi
    #   nếu chưa có (`iptables -C` để kiểm tra tồn tại). Logic giống host-isolation.sh.
    raise NotImplementedError


def allow_bridge(bridge: str) -> None:
    """Gọi ngay sau create_segment."""
    # TODO(INFRA): _ipt("-I", CHAIN, "1", "-i", bridge, "-o", bridge, "-j", "ACCEPT")
    #   (bỏ qua nếu `-C` báo đã tồn tại)
    raise NotImplementedError


def revoke_bridge(bridge: str) -> None:
    """Gọi trong teardown, trước/sau delete_segment. Idempotent."""
    # TODO(INFRA): _ipt("-D", CHAIN, "-i", bridge, "-o", bridge, "-j", "ACCEPT", check=False)
    raise NotImplementedError
