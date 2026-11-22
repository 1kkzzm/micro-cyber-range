#!/usr/bin/env bash
# Đo RAM idle (Spec 3.9 #2: < 2.5GB tổng cho 5 node = 100%).
# Đo 2 con số: (a) chỉ các node sandbox (cr-*), (b) sandbox + toàn bộ platform services (cyberrange-*).
# Chạy khi đã có đúng 1 sandbox 5-node RUNNING (vd: bench_provision.py --keep-last).
#
#   ./scripts/bench_resources.sh [--runs 3] [--idle 60] [--gap 0]
#     --idle : số giây chờ cho hệ thống "nguội" trước lần đo ĐẦU TIÊN
#     --gap  : số giây chờ giữa các lần đo (spec: đo 3 lần ở 3 thời điểm khác nhau)
set -euo pipefail
cd "$(dirname "$0")/.."

RUNS=1
IDLE=0
GAP=0
while (($#)); do
  case "$1" in
    --runs) RUNS=$2; shift 2 ;;
    --idle) IDLE=$2; shift 2 ;;
    --gap) GAP=$2; shift 2 ;;
    *) echo "tham số lạ: $1"; exit 2 ;;
  esac
done

OUT=docs/report/data/resources_$(date +%Y%m%d_%H%M%S).csv
mkdir -p "$(dirname "$OUT")"

to_mb() { # "123.4MiB" | "1.2GiB" | "512KiB" -> MB
  awk -v v="$1" 'BEGIN{n=v+0; if (v ~ /GiB/) n*=1024; else if (v ~ /KiB/) n/=1024; printf "%.1f", n}'
}

NODES=$(docker ps --filter label=cyberrange.managed=true -q | wc -l)
echo "Đang có $NODES container sandbox RUNNING"
((NODES > 0)) || echo "CẢNH BÁO: không có sandbox nào đang chạy"
((IDLE > 0)) && { echo "Chờ idle ${IDLE}s..."; sleep "$IDLE"; }

echo "run,container,mem_mb,cpu_pct" >"$OUT"
declare -a TOTALS=()
for run in $(seq 1 "$RUNS"); do
  sandbox=0
  platform=0
  while IFS='|' read -r name mem cpu; do
    used=$(to_mb "${mem%% /*}")
    echo "$run,$name,$used,${cpu%\%}" >>"$OUT"
    if [[ "$name" == cr-* ]]; then
      sandbox=$(awk -v a="$sandbox" -v b="$used" 'BEGIN{print a+b}')
    elif [[ "$name" == cyberrange-* ]]; then
      platform=$(awk -v a="$platform" -v b="$used" 'BEGIN{print a+b}')
    fi
  done < <(docker stats --no-stream --format '{{.Name}}|{{.MemUsage}}|{{.CPUPerc}}')
  total=$(awk -v a="$sandbox" -v b="$platform" 'BEGIN{print a+b}')
  TOTALS+=("$total")
  printf "[run %d] Sandbox nodes: %7.1f MB | Platform: %7.1f MB | TOTAL: %7.1f MB\n" \
    "$run" "$sandbox" "$platform" "$total"
  ((run < RUNS && GAP > 0)) && sleep "$GAP"
done

printf '%s\n' "${TOTALS[@]}" | awk '
  {s+=$1; ss+=$1*$1; if ($1>m) m=$1; n++}
  END {mean=s/n; v=(n>1)?(ss-n*mean*mean)/(n-1):0; sd=(v>0)?sqrt(v):0;
       printf "TOTAL mean=%.1f MB ± %.1f, max=%.1f MB (mục tiêu < 2560 MB) -> %s\n", mean, sd, m, (m<2560)?"ĐẠT":"KHÔNG ĐẠT"}'
echo "-> $OUT"
