#!/usr/bin/env bash
# Thiết lập base firewall cho sandbox bridges (idempotent). Chạy bằng root.
# Xem giải thích ở orchestrator/orchestrator/network/firewall.py
set -euo pipefail

CHAIN=CR-FORWARD
ipt() { iptables -w "$@"; }

# DOCKER-USER do Docker tạo; nếu chưa có (Docker chưa chạy lần nào) thì tạo.
ipt -L DOCKER-USER -n >/dev/null 2>&1 || ipt -N DOCKER-USER

ipt -L "$CHAIN" -n >/dev/null 2>&1 || ipt -N "$CHAIN"
ipt -C DOCKER-USER -j "$CHAIN" 2>/dev/null || ipt -I DOCKER-USER 1 -j "$CHAIN"

# Đuôi chain: chặn mọi thứ ra/vào bridge sandbox không được ACCEPT trước đó
ipt -C "$CHAIN" -i cb+ -j DROP 2>/dev/null || ipt -A "$CHAIN" -i cb+ -j DROP
ipt -C "$CHAIN" -o cb+ -j DROP 2>/dev/null || ipt -A "$CHAIN" -o cb+ -j DROP
ipt -C "$CHAIN" -j RETURN 2>/dev/null || ipt -A "$CHAIN" -j RETURN

# Kernel modules cho mirror traffic sang IDS (tc ingress + matchall + mirred)
for m in br_netfilter sch_ingress cls_matchall act_mirred veth bridge; do
  modprobe "$m" 2>/dev/null || echo "WARN: không load được module $m"
done

# Host không được forward giữa các bridge sandbox ở L3 (bridge không có IP, nhưng chặn thêm)
sysctl -qw net.ipv4.conf.all.rp_filter=1 || true

echo "[host-isolation] OK: chain $CHAIN sẵn sàng"
ipt -S "$CHAIN"
