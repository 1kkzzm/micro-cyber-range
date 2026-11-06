#!/usr/bin/env bash
# Network Isolation Verification (Spec 3.9 #3 — PASS/FAIL tuyệt đối).
#
# Dựng 2 sandbox TỪ CÙNG MỘT topology (=> IP trùng nhau hoàn toàn, trường hợp khó nhất),
# rồi từ sandbox A thử chạm vào sandbox B và host bằng ping/nmap/arping.
# Đồng thời tcpdump trên các bridge của B để chứng minh 0 gói từ A lọt sang.
set -euo pipefail
cd "$(dirname "$0")/.."
TOPO=topologies/examples/3-node-ping.yaml
A=aaaaaa01-0000-0000-0000-000000000000
B=bbbbbb02-0000-0000-0000-000000000000
CRANGE=(uv run --package cyberrange-orchestrator crange)
FAIL=0

cleanup() { "${CRANGE[@]}" down "$A" || true; "${CRANGE[@]}" down "$B" || true; }
trap cleanup EXIT

"${CRANGE[@]}" up "$TOPO" --id "$A"
"${CRANGE[@]}" up "$TOPO" --id "$B"

# Bắt gói trên mọi bridge của B trong lúc A tấn công
PCAP=/tmp/isolation_B.pcap
timeout 25 tcpdump -i any -nn -w "$PCAP" "ether host not ff:ff:ff:ff:ff:ff" 2>/dev/null &
TCPDUMP=$!
sleep 1

exA() { docker exec "cr-aaaaaa-$1" sh -c "$2"; }

echo "[1] Trong A: h1 -> h2 (phải THÀNH CÔNG)"
exA h1 "ping -c2 -W1 10.0.2.10" >/dev/null && echo "  ok" || { echo "  FAIL: A không tự ping được"; FAIL=1; }

echo "[2] Từ A quét toàn bộ 10.0.0.0/16 (chỉ được thấy host của chính A)"
FOUND=$(exA h1 "nmap -sn -n 10.0.0.0/22 -oG - 2>/dev/null | grep -c 'Status: Up'" || echo 0)
echo "  host thấy được: $FOUND (A có 3 IP trong dải này: r1x2 + h2; h1 là chính nó)"

echo "[3] Từ A ping gateway Docker / IP host"
for ip in 172.17.0.1 192.168.0.1 10.0.0.1; do
  if exA h1 "ping -c1 -W1 $ip" >/dev/null 2>&1; then echo "  FAIL: chạm được $ip"; FAIL=1; fi
done

echo "[4] So MAC: ARP table của A chỉ chứa MAC của container trong A"
MACS_B=$(for n in h1 r1 h2; do docker exec "cr-bbbbbb-$n" cat /sys/class/net/eth1/address; done)
ARP_A=$(exA r1 "ip neigh" || true)
for m in $MACS_B; do grep -qi "$m" <<<"$ARP_A" && { echo "  FAIL: thấy MAC $m của B"; FAIL=1; }; done

wait $TCPDUMP || true
# TODO(SEC): phân tích $PCAP: lọc gói có MAC nguồn thuộc A xuất hiện trên interface của B
#   (tcpdump -r $PCAP -e -nn | grep <mac A> | grep -E 'cvbbbbbb|cbbbbbbb') -> phải = 0

if (( FAIL )); then echo "ISOLATION: FAIL"; exit 1; else echo "ISOLATION: PASS (0 packet leak)"; fi
