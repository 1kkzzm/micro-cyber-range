#!/usr/bin/env bash
# PoC (issue #27 / A1): nối 2 container `--network none` bằng veth + Linux bridge,
# chỉ dùng lệnh `ip`, `nsenter`, `iptables` — đúng những gì LinuxBridgeDriver làm qua netlink.
# Giải thích từng bước: docs/04-network-design.md §3.1.
#
#   poc-a (eth1 10.99.0.1/24) ── pocv0a ─┐
#                                        ├── pocbr0 (bridge, KHÔNG có IP, STP tắt)
#   poc-b (eth1 10.99.0.2/24) ── pocv0b ─┘
#
# Cách chạy (cần root + Docker):  sudo scripts/poc_veth_bridge.sh
# Biến môi trường: IMAGE (mặc định alpine:3.21), POC_KEEP=1 để giữ lại tài nguyên mà soi tay
# (khi đó tự dọn bằng cách chạy lại script, hoặc `sudo POC_CLEAN_ONLY=1 scripts/poc_veth_bridge.sh`).
#
# Tên tài nguyên cố ý nằm NGOÀI namespace của orchestrator (cb*/cv*/cr-*) để không đụng sandbox
# thật và không bị `crange cleanup` xóa nhầm. Idempotent: chạy lại sẽ dọn phần sót của lần trước.
set -euo pipefail

IMAGE=${IMAGE:-alpine:3.21}
BR=pocbr0
CA=poc-a
CB=poc-b
VA=pocv0a       # đầu veth phía host của poc-a (gắn vào bridge)
VB=pocv0b
TA=poct0a       # tên tạm của đầu peer trước khi vào netns (không đặt thẳng eth1: host có thể có eth1)
TB=poct0b
IP_A=10.99.0.1
IP_B=10.99.0.2
PREFIX=24
FW_RULE=(DOCKER-USER -i "$BR" -o "$BR" -j ACCEPT)

say() { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
run() { printf '\033[2m$ %s\033[0m\n' "$*"; "$@"; }
runsh() { printf '\033[2m$ %s\033[0m\n' "$1"; sh -c "$1"; }  # lệnh có pipe

cleanup() {
  set +e
  # Gỡ rule tạm (lặp phòng khi bị chèn trùng ở lần chạy trước bị ngắt giữa chừng).
  while iptables -w -C "${FW_RULE[@]}" 2>/dev/null; do iptables -w -D "${FW_RULE[@]}"; done
  # Xóa đầu host là đủ: kernel tự xóa đầu peer. Container bị xóa thì peer cũng mất theo netns.
  for l in "$VA" "$VB" "$TA" "$TB" "$BR"; do ip link del "$l" 2>/dev/null; done
  docker rm -f "$CA" "$CB" >/dev/null 2>&1
  set -e
}

on_exit() {
  local rc=$?
  if [[ "${POC_KEEP:-0}" == 1 ]]; then
    say "POC_KEEP=1: giữ nguyên $CA, $CB, $BR (chạy lại script để dọn)"
  else
    say "Dọn dẹp: rule iptables tạm, veth, bridge, container"
    cleanup
    echo "Đã dọn. Còn sót: $(ip -br link | grep -c '^poc' || true) link poc*, $(docker ps -aq -f name='^poc-' | wc -l) container poc-*"
  fi
  exit "$rc"
}

disable_ipv6() { # không để host có fe80:: trên bridge/veth (docs/04 §9 "IPv6 link-local")
  echo 1 > "/proc/sys/net/ipv6/conf/$1/disable_ipv6" 2>/dev/null || true
}

ping_test() { # $1 = nhãn; trả 0 nếu ping thông
  printf '\033[2m$ docker exec %s ping -c2 -W1 %s\033[0m\n' "$CA" "$IP_B"
  if docker exec "$CA" ping -c2 -W1 "$IP_B"; then
    echo ">>> [$1] PING THÀNH CÔNG"; return 0
  else
    echo ">>> [$1] PING THẤT BẠI"; return 1
  fi
}

[[ $EUID -eq 0 ]] || { echo "Cần chạy bằng root: sudo $0" >&2; exit 1; }
for bin in docker ip nsenter iptables; do
  command -v "$bin" >/dev/null || { echo "Thiếu lệnh: $bin" >&2; exit 1; }
done

say "0. Dọn phần sót của lần chạy trước (idempotent)"
cleanup
[[ "${POC_CLEAN_ONLY:-0}" == 1 ]] && { echo "POC_CLEAN_ONLY=1 -> chỉ dọn."; exit 0; }
trap on_exit EXIT

say "1. Chạy 2 container --network none (chỉ có lo, không eth0) và lấy PID"
run docker run -d --rm --name "$CA" --network none "$IMAGE" sleep infinity >/dev/null
run docker run -d --rm --name "$CB" --network none "$IMAGE" sleep infinity >/dev/null
PID_A=$(docker inspect -f '{{.State.Pid}}' "$CA")
PID_B=$(docker inspect -f '{{.State.Pid}}' "$CB")
echo "PID $CA=$PID_A  PID $CB=$PID_B   (netns: /proc/<PID>/ns/net)"
run nsenter -t "$PID_A" -n ip -br link

say "2. Tạo bridge: STP tắt, forward_delay 0, mcast_snooping 0; tắt IPv6 TRƯỚC khi up; KHÔNG gán IP"
run ip link add "$BR" type bridge stp_state 0 forward_delay 0 mcast_snooping 0
disable_ipv6 "$BR"
run ip link set "$BR" up

say "3. Tạo 2 veth pair, gắn đầu host vào bridge"
for pair in "$VA:$TA" "$VB:$TB"; do
  host=${pair%%:*}; peer=${pair##*:}
  run ip link add "$host" type veth peer name "$peer"
  disable_ipv6 "$host"
  run ip link set "$host" master "$BR" up
done

say "4. Đẩy đầu peer vào netns container, rename eth1, gán IP, up (nsenter -t <PID> -n)"
for spec in "$TA:$PID_A:$IP_A" "$TB:$PID_B:$IP_B"; do
  IFS=: read -r peer pid ip <<<"$spec"
  run ip link set "$peer" netns "$pid"
  # rename chỉ làm được khi link DOWN — peer vừa chuyển netns luôn DOWN.
  run nsenter -t "$pid" -n ip link set "$peer" name eth1
  run nsenter -t "$pid" -n ip addr add "$ip/$PREFIX" dev eth1
  run nsenter -t "$pid" -n ip link set eth1 up
done
run bridge link show master "$BR"
run nsenter -t "$PID_A" -n ip -br addr
echo "IPv6 trên $BR (phải rỗng):"; ip -6 addr show dev "$BR"

say "5. Ping $CA -> $CB khi CHƯA có rule firewall"
FWD_BEFORE=$(iptables -w -L FORWARD -n -v -x | head -1)
if ping_test "chưa có rule"; then
  echo "(Không tái hiện được lỗi: máy này không bật br_netfilter hoặc FORWARD policy là ACCEPT.)"
fi
FWD_AFTER=$(iptables -w -L FORWARD -n -v -x | head -1)

say "6. Vì sao fail: Docker bật br_netfilter -> frame đi QUA bridge cũng vào chain FORWARD"
runsh 'lsmod | grep -E "^br_netfilter" || echo "br_netfilter: chưa nạp"'
run sysctl net.bridge.bridge-nf-call-iptables || true
runsh "iptables -w -S FORWARD | head -3"
echo "Bộ đếm policy FORWARD trước ping: $FWD_BEFORE"
echo "Bộ đếm policy FORWARD sau ping  : $FWD_AFTER"
echo "-> bridge-nf-call-iptables=1: gói IPv4 đi giữa 2 port của $BR bị đưa qua chain FORWARD của"
echo "   iptables (với -i $BR -o $BR). Không rule nào ACCEPT nên rơi xuống policy DROP (bộ đếm tăng)."
echo "   ARP không phải IPv4 nên vẫn qua được (ip neigh của $CA có MAC của $CB) — chỉ ICMP bị chặn."
echo "   Bridge không có IP nên đây KHÔNG phải routing — chỉ là hook netfilter trên đường forward L2."
run nsenter -t "$PID_A" -n ip neigh show dev eth1

say "7. Sửa: chèn rule TẠM vào DOCKER-USER cho phép traffic vào-ra CÙNG bridge"
echo "(Orchestrator làm việc này bằng chain CR-FORWARD — xem docs/04 §5 và network/firewall.py.)"
run iptables -w -I DOCKER-USER 1 -i "$BR" -o "$BR" -j ACCEPT
runsh "iptables -w -L DOCKER-USER -n -v --line-numbers | head -4"
ping_test "đã có rule"
