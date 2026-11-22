#!/usr/bin/env bash
# Kiểm thử node VM nhẹ QEMU/KVM (issue #91 / A18). Chạy bằng root, cần image cyberrange/vm:
#     sudo ./scripts/test_vm_node.sh              # tự chọn KVM nếu có /dev/kvm
#     sudo ORCH_VM_KVM=0 ./scripts/test_vm_node.sh  # ép chế độ TCG (máy không có KVM)
#
#   1. Dựng topologies/examples/vm-node.yaml: h1 (container) ── r1 ── vm1 (VM QEMU, guest CirrOS).
#   2. Đo thời gian từ `crange up` tới khi h1 ping được IP của guest (qua r1) = "thời gian boot".
#   3. Từ BÊN TRONG guest (serial console) ping ngược h1 -> 2 chiều đều thông.
#   4. Kiểm tra cấu hình container: device /dev/kvm (nếu KVM), cap chỉ NET_ADMIN, RAM container.
#   5. Teardown: không sót container/veth/bridge.
# Kết quả (CSV 1 dòng) nối vào docs/report/data/vm_node.csv.
set -uo pipefail
cd "$(dirname "$0")/.."
[[ $EUID -eq 0 ]] || { echo "Cần chạy bằng root: sudo $0"; exit 2; }

TOPO=topologies/examples/vm-node.yaml
SID=dddd0091-0000-0000-0000-000000000000
S=dddd00
GUEST_IP=10.0.2.20
H1_IP=10.0.1.10
BOOT_TIMEOUT=${BOOT_TIMEOUT:-180}
CSV=docs/report/data/vm_node.csv

UV=$(command -v uv || true)
if [[ -z "$UV" && -n "${SUDO_USER:-}" ]]; then
  for p in "/home/$SUDO_USER/.local/bin/uv" "/home/$SUDO_USER/.cargo/bin/uv"; do
    [[ -x "$p" ]] && UV=$p && break
  done
fi
[[ -n "$UV" ]] || { echo "Không tìm thấy uv"; exit 2; }
CRANGE=("$UV" run -q --package cyberrange-orchestrator crange)

FAIL=0
fail() { echo "  ✘ FAIL: $*"; FAIL=1; }
ok() { echo "  ✔ $*"; }
trap '"${CRANGE[@]}" down "$SID" >/dev/null 2>&1 || true' EXIT

docker image inspect cyberrange/vm:latest >/dev/null 2>&1 \
  || { echo "Chưa có image cyberrange/vm (./images/build-all.sh vm)"; exit 2; }
echo "== Môi trường =="
echo "kernel: $(uname -r)  docker: $(docker version --format '{{.Server.Version}}')  /dev/kvm: $([[ -e /dev/kvm ]] && echo có || echo không)  ORCH_VM_KVM=${ORCH_VM_KVM:-<auto>}"

echo; echo "== 1-2. Dựng sandbox và chờ guest boot =="
"${CRANGE[@]}" down "$SID" >/dev/null 2>&1 || true
T0=$(date +%s.%N)
"${CRANGE[@]}" up "$TOPO" --id "$SID" >/dev/null || { echo "crange up thất bại"; exit 1; }
T_UP=$(date +%s.%N)
BOOT=""
while :; do
  if docker exec "cr-$S-h1" ping -c1 -W1 "$GUEST_IP" >/dev/null 2>&1; then
    BOOT=$(awk -v a="$T0" -v b="$(date +%s.%N)" 'BEGIN{printf "%.1f", b-a}')
    break
  fi
  [[ "$(docker inspect -f '{{.State.Running}}' "cr-$S-vm1" 2>/dev/null)" == true ]] \
    || { fail "container vm1 đã dừng (xem: docker logs cr-$S-vm1)"; break; }
  awk -v a="$T0" -v b="$(date +%s.%N)" -v t="$BOOT_TIMEOUT" 'BEGIN{exit !(b-a > t)}' \
    && { fail "quá ${BOOT_TIMEOUT}s guest chưa trả lời ping"; break; }
  sleep 0.5
done
ACCEL=$(docker exec "cr-$S-vm1" cat /run/vm/accel 2>/dev/null || echo "?")
PROV=$(awk -v a="$T0" -v b="$T_UP" 'BEGIN{printf "%.2f", b-a}')
[[ -n "$BOOT" ]] && ok "h1 -> vm1 ($GUEST_IP, qua r1): ping thông sau ${BOOT}s (accel=$ACCEL, crange up ${PROV}s)"
docker exec "cr-$S-vm1" grep -a "CR-VM: NET-OK" /run/vm/console.log | tail -1 | sed 's/^/  guest: /'

echo; echo "== 3. Từ trong guest ping ngược h1 (qua serial console) =="
# Guest trả lời ping trước khi getty hiện dấu nhắc đăng nhập -> chờ "login:" rồi mới gõ.
for _ in $(seq 1 120); do
  docker exec "cr-$S-vm1" grep -aq "login:" /run/vm/console.log && break
  sleep 0.5
done
docker exec -i "cr-$S-vm1" sh -c "(sleep 1; printf '\n'; sleep 1; printf 'cirros\n'; sleep 2;
  printf 'gocubsgo\n'; sleep 2; printf 'ping -c2 -W1 $H1_IP\n'; sleep 4; printf 'exit\n'; sleep 1) \
  | socat - UNIX-CONNECT:/run/vm/serial.sock >/dev/null"
# ping trong CirrOS in "2 packets transmitted, 2 received, 0% packet loss"
if docker exec "cr-$S-vm1" grep -a -A8 "ping -c2 -W1 $H1_IP" /run/vm/console.log \
  | grep -qE "2 (packets )?received"; then
  ok "vm1 -> h1 ($H1_IP): 2/2 gói"
else
  fail "guest không ping được h1"
fi

echo; echo "== 4. Cấu hình container vm1 =="
DEV=$(docker inspect -f '{{range .HostConfig.Devices}}{{.PathOnHost}} {{end}}' "cr-$S-vm1")
CAPS=$(docker inspect -f '{{.HostConfig.CapAdd}}' "cr-$S-vm1")
LIMIT=$(docker inspect -f '{{.HostConfig.Memory}}' "cr-$S-vm1")
echo "  devices: $DEV  cap_add: $CAPS  apparmor: $(docker inspect -f '{{.AppArmorProfile}}' "cr-$S-vm1")"
[[ "$CAPS" == "[NET_ADMIN]" ]] && ok "chỉ có cap NET_ADMIN" || fail "cap_add bất thường: $CAPS"
if [[ "$ACCEL" == kvm ]]; then
  [[ "$DEV" == *"/dev/kvm"* ]] && ok "/dev/kvm được gắn (KVM)" || fail "accel=kvm nhưng không có /dev/kvm"
fi
MEM=$(docker stats --no-stream --format '{{.MemUsage}}' "cr-$S-vm1" | awk '{print $1}')
echo "  RAM vm1: $MEM / $((LIMIT / 1024 / 1024))MiB (giới hạn = vm.memory + 128m overhead)"

echo; echo "== 5. Teardown =="
T1=$(date +%s.%N)
"${CRANGE[@]}" down "$SID" >/dev/null 2>&1
TD=$(awk -v a="$T1" -v b="$(date +%s.%N)" 'BEGIN{printf "%.2f", b-a}')
LEFT=$(( $(docker ps -aq --filter "name=cr-$S-" | wc -l) + $(ip -o link | grep -cE " c[bv]$S") ))
((LEFT == 0)) && ok "teardown ${TD}s, không sót tài nguyên" || fail "còn $LEFT tài nguyên sau teardown"

mkdir -p "$(dirname "$CSV")"
[[ -f "$CSV" ]] || echo "date,kernel,accel,crange_up_s,boot_to_ping_s,ram,teardown_s,result" >"$CSV"
echo "$(date -Is),$(uname -r),$ACCEL,$PROV,${BOOT:-NA},$MEM,$TD,$( ((FAIL)) && echo FAIL || echo PASS)" >>"$CSV"

echo
((FAIL)) && { echo "VM NODE: FAIL"; exit 1; }
echo "VM NODE: PASS  (ghi vào $CSV)"
