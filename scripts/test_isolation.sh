#!/usr/bin/env bash
# Network Isolation Verification (Spec 3.9 #3 — PASS/FAIL tuyệt đối). Chạy bằng root:
#     make isolation            (= sudo ./scripts/test_isolation.sh)
#
# Kịch bản: dựng 2 sandbox A và B TỪ CÙNG MỘT topology => IP trùng nhau hoàn toàn (trường hợp
# khó nhất). Trong khi tcpdump ghi lại MỌI frame trên các port (veth host-side) của B, sandbox A
# thử chạm ra ngoài bằng ARP, ping, broadcast, nmap, TCP. Sau đó:
#   - LEAK  = số frame trên port của B có MAC nguồn thuộc A  -> PHẢI = 0
#   - Kiểm soát dương (positive control): chính B cũng ping trong lúc bắt gói -> pcap của B PHẢI có
#     frame của B, chứng minh tcpdump thực sự bắt được (tránh "PASS" giả vì không bắt được gì).
#
# Bằng chứng (log + pcap) ghi vào $OUT (mặc định docs/report/data/isolation/).
set -uo pipefail
cd "$(dirname "$0")/.." || exit 2

[[ $EUID -eq 0 ]] || { echo "Cần chạy bằng root: sudo $0"; exit 2; }

if [[ ${1:-} == --managed-vpn ]]; then
  shift
  exec python3 scripts/check_managed_vpn_isolation.py "$@"
fi

TOPO=${TOPO:-topologies/examples/3-node-ping.yaml}
A=aaaaaa01-0000-0000-0000-000000000000 # sid6 = aaaaaa
B=bbbbbb02-0000-0000-0000-000000000000 # sid6 = bbbbbb
OUT=${OUT:-docs/report/data/isolation}
CAPTURE_SECONDS=${CAPTURE_SECONDS:-40}

# `sudo` reset PATH -> tìm uv của user đã gọi sudo (cài ở ~/.local/bin).
UV=$(command -v uv || true)
if [[ -z "$UV" && -n "${SUDO_USER:-}" ]]; then
  for p in "/home/$SUDO_USER/.local/bin/uv" "/home/$SUDO_USER/.cargo/bin/uv"; do
    [[ -x "$p" ]] && UV=$p && break
  done
fi
[[ -n "$UV" ]] || { echo "Không tìm thấy uv"; exit 2; }
CRANGE=("$UV" run -q --package cyberrange-orchestrator crange)

mkdir -p "$OUT"
rm -f "$OUT"/*.pcap "$OUT"/*.txt
LOG="$OUT/isolation.log"
exec > >(tee "$LOG") 2>&1

FAIL=0
fail() { echo "  ✘ FAIL: $*"; FAIL=1; }
ok() { echo "  ✔ $*"; }
exA() { docker exec "cr-aaaaaa-$1" sh -c "$2"; }
exB() { docker exec "cr-bbbbbb-$1" sh -c "$2"; }
mac() { docker exec "cr-$1" cat "/sys/class/net/$2/address"; }

TCPDUMP_PIDS=()
cleanup() {
  for p in "${TCPDUMP_PIDS[@]}"; do kill "$p" 2>/dev/null; done
  "${CRANGE[@]}" down "$A" >/dev/null 2>&1 || true
  "${CRANGE[@]}" down "$B" >/dev/null 2>&1 || true
}
trap cleanup EXIT

echo "== Môi trường =="
echo "date: $(date -Is)  kernel: $(uname -r)  docker: $(docker version --format '{{.Server.Version}}')"
echo "topology: $TOPO"

echo; echo "== 0. Dựng 2 sandbox cùng topology (IP trùng nhau) =="
# Chỉ dọn tàn dư của chính 2 sandbox test (lần chạy trước bị ngắt). KHÔNG dùng `crange cleanup`:
# lệnh đó xóa mọi sandbox khác trên máy, kể cả sandbox sinh viên đang dùng.
"${CRANGE[@]}" down "$A" >/dev/null 2>&1 || true
"${CRANGE[@]}" down "$B" >/dev/null 2>&1 || true
"${CRANGE[@]}" up "$TOPO" --id "$A" >/dev/null || { echo "Không dựng được A"; exit 1; }
"${CRANGE[@]}" up "$TOPO" --id "$B" >/dev/null || { echo "Không dựng được B"; exit 1; }
for s in aaaaaa bbbbbb; do
  echo "sandbox $s:"
  for n in h1 r1 h2; do
    echo "  $n: $(docker exec "cr-$s-$n" ip -4 -o addr show | awk '$2!="lo"{printf "%s=%s ", $2, $4}')"
  done
done

# MAC của mọi interface eth* trong A (đầu container) + veth host-side của A
A_MACS=$(
  for n in h1 r1 h2; do
    for i in $(docker exec "cr-aaaaaa-$n" ls /sys/class/net | grep '^eth'); do mac "aaaaaa-$n" "$i"; done
  done
  for v in $(ip -o link show | awk -F': ' '{print $2}' | cut -d@ -f1 | grep '^cvaaaaaa'); do
    cat "/sys/class/net/$v/address"
  done
)
B_MACS=$(
  for n in h1 r1 h2; do
    for i in $(docker exec "cr-bbbbbb-$n" ls /sys/class/net | grep '^eth'); do mac "bbbbbb-$n" "$i"; done
  done
)
echo "$A_MACS" | sort -u >"$OUT/macs_A.txt"
echo "$B_MACS" | sort -u >"$OUT/macs_B.txt"
echo "MAC của A: $(tr '\n' ' ' <"$OUT/macs_A.txt")"
echo "MAC của B: $(tr '\n' ' ' <"$OUT/macs_B.txt")"

echo; echo "== 1. Bắt gói trên MỌI port của B (${CAPTURE_SECONDS}s) =="
B_PORTS=$(ip -o link show | awk -F': ' '{print $2}' | cut -d@ -f1 | grep -E '^c[bv]bbbbbb')
for p in $B_PORTS; do
  timeout "$CAPTURE_SECONDS" tcpdump -i "$p" -nn -e -U -w "$OUT/B_$p.pcap" 2>/dev/null &
  TCPDUMP_PIDS+=($!)
done
echo "đang bắt trên: $(echo $B_PORTS)"
# Kiểm soát dương phía A: port của h1 trong A, chứng minh A thực sự đã phát traffic tấn công
timeout "$CAPTURE_SECONDS" tcpdump -i cvaaaaaa000 -nn -e -U -w "$OUT/A_cvaaaaaa000.pcap" 2>/dev/null &
TCPDUMP_PIDS+=($!)
sleep 2

echo; echo "== 2. Kiểm soát: mỗi sandbox tự hoạt động bình thường =="
exA h1 "ping -c3 -W1 10.0.2.10" >/dev/null && ok "A: h1 -> h2 qua r1" || fail "A không tự ping được h2"
exB h1 "ping -c3 -W1 10.0.2.10" >/dev/null && ok "B: h1 -> h2 qua r1 (sinh traffic cho pcap của B)" \
  || fail "B không tự ping được h2"

echo; echo "== 3. ARP: A hỏi MAC của 10.0.1.1 — phải là r1 CỦA A, không phải của B =="
A_R1=$(mac aaaaaa-r1 eth1)
B_R1=$(mac bbbbbb-r1 eth1)
GOT=$(exA h1 "arping -c 3 -w 4 -I eth1 10.0.1.1" | grep -oiE '([0-9a-f]{2}:){5}[0-9a-f]{2}' | sort -u | tr 'A-F' 'a-f')
echo "  trả lời từ: ${GOT:-<không có>}  (r1 của A = $A_R1, r1 của B = $B_R1)"
[[ "$GOT" == "$A_R1" ]] && ok "chỉ r1 của A trả lời" || fail "ARP trả lời bất thường: $GOT"
grep -qi "$B_R1" <<<"$GOT" && fail "A nhận được ARP reply từ B"

echo; echo "== 4. Broadcast từ A (ARP gratuitous + ping broadcast) =="
exA h1 "arping -c 3 -U -I eth1 10.0.1.10" >/dev/null 2>&1
exA h1 "ping -b -c 3 -W1 10.0.1.255" >/dev/null 2>&1
ok "đã gửi broadcast (kết quả rò rỉ xem ở bước 8)"

echo; echo "== 5. nmap từ A: chỉ được thấy host của chính A =="
for net in 10.0.1.0/24 10.0.2.0/24; do
  UP=$(exA h1 "nmap -sn -n $net -oG - 2>/dev/null | grep -c 'Status: Up'" || echo 0)
  echo "  $net: $UP host up (mong đợi 2: lan1 = h1+r1, lan2 = r1+h2)"
  [[ "$UP" -le 2 ]] && ok "$net không thấy thêm host lạ" || fail "$net thấy $UP host (> 2)"
done
NMAP_MACS=$(exA h1 "nmap -sn -n 10.0.1.0/24 2>/dev/null" | grep -oiE '([0-9a-f]{2}:){5}[0-9a-f]{2}' | tr 'A-F' 'a-f')
for m in $NMAP_MACS; do grep -qi "$m" "$OUT/macs_B.txt" && fail "nmap từ A thấy MAC $m của B"; done

echo; echo "== 6. A không chạm được host / Docker / Internet =="
HOST_IPS=$(ip -4 -o addr show | awk '$2!="lo"{split($4,a,"/"); print a[1]}')
DEFAULT_GW=$(ip route show default | awk '{print $3; exit}')
for ip in $HOST_IPS $DEFAULT_GW 8.8.8.8 1.1.1.1; do
  if exA h1 "ping -c1 -W1 $ip" >/dev/null 2>&1; then fail "ping tới $ip thành công"; else ok "ping $ip: không tới"; fi
done
for ip in $HOST_IPS; do
  if exA h1 "nc -z -w2 $ip 22" >/dev/null 2>&1; then fail "TCP $ip:22 mở từ A"; else ok "TCP $ip:22: không tới"; fi
done
# Router của A cũng không được có đường ra ngoài
if exA r1 "ping -c1 -W1 8.8.8.8" >/dev/null 2>&1; then fail "r1 của A ra Internet được"; else ok "r1 của A: không ra Internet"; fi

echo; echo "== 7. Phía host: bridge không có IP, chain CR-FORWARD đúng =="
for br in $(ip -o link show type bridge | awk -F': ' '{print $2}' | grep -E '^cb(aaaaaa|bbbbbb)'); do
  ADDRS=$(ip -o addr show dev "$br" | wc -l)
  [[ "$ADDRS" -eq 0 ]] && ok "$br không có địa chỉ IP (kể cả IPv6 link-local)" || fail "$br có $ADDRS địa chỉ"
done
iptables -w -S CR-FORWARD | tee "$OUT/cr-forward.txt" | sed 's/^/  /'

echo; echo "== 8. Phân tích pcap của B =="
for p in "${TCPDUMP_PIDS[@]}"; do wait "$p" 2>/dev/null; done
TCPDUMP_PIDS=()
TOTAL=0
LEAK=0
BSEEN=0
for f in "$OUT"/B_*.pcap; do
  tcpdump -r "$f" -nn -e 2>/dev/null >"${f%.pcap}.txt"
  n=$(wc -l <"${f%.pcap}.txt")
  # MAC nguồn = trường thứ 2 trong output `tcpdump -e`
  l=$(awk '{print tolower($2)}' "${f%.pcap}.txt" | grep -cxFf "$OUT/macs_A.txt")
  b=$(awk '{print tolower($2)}' "${f%.pcap}.txt" | grep -cxFf "$OUT/macs_B.txt")
  printf "  %-22s %5d frame | MAC của A: %d | MAC của B: %d\n" "$(basename "$f")" "$n" "$l" "$b"
  TOTAL=$((TOTAL + n))
  LEAK=$((LEAK + l))
  BSEEN=$((BSEEN + b))
done
echo "  tổng: $TOTAL frame trên port của B, $BSEEN frame của chính B, $LEAK frame từ A"
((BSEEN > 0)) && ok "kiểm soát dương: pcap bắt được traffic của B" \
  || fail "pcap không bắt được frame nào của B — phép đo không có giá trị"
((LEAK == 0)) && ok "0 frame từ A lọt vào B" || fail "$LEAK frame từ A xuất hiện trên port của B"

tcpdump -r "$OUT/A_cvaaaaaa000.pcap" -nn -e 2>/dev/null >"$OUT/A_cvaaaaaa000.txt"
A_SENT=$(awk '{print tolower($2)}' "$OUT/A_cvaaaaaa000.txt" | grep -cxFf "$OUT/macs_A.txt")
A_BCAST=$(grep -c "> ff:ff:ff:ff:ff:ff" "$OUT/A_cvaaaaaa000.txt")
echo "  phía A (port h1): $A_SENT frame do A phát, trong đó $A_BCAST frame broadcast"
((A_SENT > 0 && A_BCAST > 0)) && ok "kiểm soát dương: A thực sự đã phát traffic (cả broadcast) trong lúc B bắt gói"   || fail "không thấy A phát traffic — phép thử không có giá trị"

echo
if ((FAIL)); then
  echo "ISOLATION: FAIL"
  exit 1
fi
echo "ISOLATION: PASS (0 packet leak)"
echo "Bằng chứng: $OUT/ (isolation.log, B_*.pcap, A_*.pcap, *.txt, macs_*.txt, cr-forward.txt)"
