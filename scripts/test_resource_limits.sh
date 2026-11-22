#!/usr/bin/env bash
# Kiểm chứng giới hạn tài nguyên cgroup v2 của node sandbox (Step 3/9, issue A10). Chạy bằng root:
#     sudo ./scripts/test_resource_limits.sh [topology]
#
#   1. Đối chiếu memory.max / memory.swap.max / cpu.max / pids.max trong /sys/fs/cgroup với DSL.
#   2. Fork bomb trong h1  -> h1 chạm pids.max; r1, h2 vẫn hoạt động.
#   3. Ăn RAM trong h1     -> OOM-kill bên trong h1 (memory.events oom_kill tăng); node khác không sao.
#   4. Vòng lặp ăn CPU     -> mức dùng thực tế ≈ cpus của DSL (cpu.max có hiệu lực).
# Bảng đối chiếu ghi vào docs/report/data/cgroup_limits_<thời gian>.csv.
set -uo pipefail
cd "$(dirname "$0")/.."
[[ $EUID -eq 0 ]] || { echo "Cần chạy bằng root: sudo $0"; exit 2; }

TOPO=${1:-topologies/examples/3-node-ping.yaml}
SID=cccccc03-0000-0000-0000-000000000000
S=cccccc
CSV=docs/report/data/cgroup_limits_$(date +%Y%m%d_%H%M%S).csv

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

cg() { # đường dẫn cgroup của container node $1
  local id
  id=$(docker inspect -f '{{.Id}}' "cr-$S-$1")
  for d in "/sys/fs/cgroup/system.slice/docker-$id.scope" "/sys/fs/cgroup/docker/$id"; do
    [[ -d "$d" ]] && { echo "$d"; return; }
  done
  echo "?"
}
ev() { awk -v k="$2" '$1==k{print $2}' "$(cg "$1")/$3"; } # ev <node> <key> <file>

[[ -f /sys/fs/cgroup/cgroup.controllers ]] && ok "host dùng cgroup v2" || fail "host không phải cgroup v2"

echo "== 0. Dựng sandbox =="
"${CRANGE[@]}" up "$TOPO" --id "$SID" >/dev/null || { echo "Không dựng được sandbox"; exit 1; }

echo; echo "== 1. Đối chiếu cgroup với DSL =="
# Giá trị mong đợi tính từ DSL bằng chính code của orchestrator (topology.resources_for)
EXPECTED=$("$UV" run -q --package cyberrange-orchestrator python - "$TOPO" <<'EOF'
import sys
from orchestrator.runtime.docker_runtime import memory_to_bytes
from orchestrator.topology import load_topology
t = load_topology(sys.argv[1])
for n in t.nodes:
    r = t.resources_for(n)
    print(n.name, memory_to_bytes(r.memory), int(r.cpus * 100000), r.pids)
EOF
)
echo "node,memory_max,expect_memory,swap_max,cpu_max,expect_cpu_quota,pids_max,expect_pids,result" >"$CSV"
while read -r node mem cpu pids; do
  d=$(cg "$node")
  got_mem=$(cat "$d/memory.max")
  got_swap=$(cat "$d/memory.swap.max" 2>/dev/null || echo n/a)
  got_cpu=$(cat "$d/cpu.max")
  got_pids=$(cat "$d/pids.max")
  res=PASS
  [[ "$got_mem" == "$mem" ]] || res=FAIL
  [[ "$got_swap" == "0" ]] || res=FAIL
  [[ "$got_cpu" == "$cpu 100000" ]] || res=FAIL
  [[ "$got_pids" == "$pids" ]] || res=FAIL
  echo "$node,$got_mem,$mem,$got_swap,$got_cpu,$cpu,$got_pids,$pids,$res" >>"$CSV"
  msg="$node: memory.max=$got_mem swap.max=$got_swap cpu.max='$got_cpu' pids.max=$got_pids"
  [[ $res == PASS ]] && ok "$msg" || fail "$msg (mong đợi mem=$mem swap=0 cpu='$cpu 100000' pids=$pids)"
done <<<"$EXPECTED"

alive() { # r1 và h2 vẫn hoạt động bình thường?
  docker exec "cr-$S-h2" ping -c2 -W1 10.0.2.1 >/dev/null 2>&1 &&
    docker exec "cr-$S-r1" sh -c 'echo ok' >/dev/null 2>&1
}

echo; echo "== 2. Fork bomb trong h1 =="
PIDS_MAX=$(cat "$(cg h1)/pids.max")
B0=$(ev h1 max pids.events)
docker exec "cr-$S-h1" timeout 10 bash -c ':(){ :|:& };:' >/dev/null 2>&1 &
sleep 6
PEAK=$(cat "$(cg h1)/pids.current")
B1=$(ev h1 max pids.events)
echo "  h1: pids.current=$PEAK / pids.max=$PIDS_MAX, số lần bị chặn fork (pids.events max): $B0 -> $B1"
((B1 > B0)) && ok "fork bị chặn ở pids.max" || fail "pids.events không tăng"
((PEAK <= PIDS_MAX)) && ok "số tiến trình không vượt pids.max" || fail "vượt pids.max"
alive && ok "r1, h2 vẫn hoạt động trong lúc h1 bị fork bomb" || fail "node khác bị ảnh hưởng"
echo "  host load: $(cut -d' ' -f1-3 /proc/loadavg)"
docker restart -t 1 "cr-$S-h1" >/dev/null # dọn tiến trình còn sót (h1 mất veth, không sao — chỉ test)

echo; echo "== 3. Ăn RAM trong h1 (tail /dev/zero giữ toàn bộ input trong RAM) =="
O0=$(ev h1 oom_kill memory.events)
docker exec "cr-$S-h1" timeout 20 tail /dev/zero >/dev/null 2>&1
O1=$(ev h1 oom_kill memory.events)
PEAKMEM=$(cat "$(cg h1)/memory.peak" 2>/dev/null || echo n/a)
echo "  h1: oom_kill $O0 -> $O1, memory.peak=$PEAKMEM, memory.max=$(cat "$(cg h1)/memory.max")"
((O1 > O0)) && ok "tiến trình ăn RAM bị OOM-kill BÊN TRONG h1" || fail "không thấy OOM-kill"
docker inspect -f '{{.State.Running}}' "cr-$S-h1" | grep -q true && ok "container h1 vẫn chạy (chỉ tiến trình bị kill)" \
  || echo "  (container h1 đã dừng)"
alive && ok "r1, h2 không bị ảnh hưởng" || fail "node khác bị ảnh hưởng"

echo; echo "== 4. Ăn CPU trong h2 (đo usage_usec trong 5 s) =="
CPUQ=$(awk '{print $1}' "$(cg h2)/cpu.max")
docker exec -d "cr-$S-h2" timeout 12 sh -c 'while :; do :; done'
sleep 2
U0=$(ev h2 usage_usec cpu.stat)
sleep 5
U1=$(ev h2 usage_usec cpu.stat)
USED=$(awk -v a="$U0" -v b="$U1" 'BEGIN{printf "%.2f", (b-a)/5/1000000}')
LIMIT=$(awk -v q="$CPUQ" 'BEGIN{printf "%.2f", q/100000}')
echo "  h2 dùng $USED CPU (giới hạn $LIMIT CPU)"
awk -v u="$USED" -v l="$LIMIT" 'BEGIN{exit !(u <= l*1.15)}' && ok "CPU bị giới hạn đúng cpu.max" \
  || fail "CPU vượt giới hạn"

echo
echo "Bảng đối chiếu: $CSV"
if ((FAIL)); then echo "RESOURCE LIMITS: FAIL"; exit 1; fi
echo "RESOURCE LIMITS: PASS"
