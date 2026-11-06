#!/usr/bin/env bash
# Đo RAM idle (Spec 3.9 #2: < 2.5GB tổng cho 5 node = 100%).
# Đo 2 con số: (a) chỉ các node sandbox, (b) sandbox + toàn bộ platform services.
# Chạy khi đã có đúng 1 sandbox 5-node RUNNING và để idle >= 60s.
set -euo pipefail
OUT=docs/report/data/resources_$(date +%Y%m%d_%H%M%S).csv
mkdir -p "$(dirname "$OUT")"

to_mb() { # "123.4MiB" | "1.2GiB" | "512KiB" -> MB
  awk -v v="$1" 'BEGIN{n=v+0; if (v ~ /GiB/) n*=1024; else if (v ~ /KiB/) n/=1024; printf "%.1f", n}'
}

echo "container,mem_mb,cpu_pct" > "$OUT"
sandbox=0; platform=0
while IFS='|' read -r name mem cpu; do
  used=$(to_mb "${mem%% /*}")
  echo "$name,$used,${cpu%\%}" >> "$OUT"
  if [[ "$name" == cr-* ]]; then sandbox=$(awk -v a="$sandbox" -v b="$used" 'BEGIN{print a+b}')
  elif [[ "$name" == cyberrange-* ]]; then platform=$(awk -v a="$platform" -v b="$used" 'BEGIN{print a+b}'); fi
done < <(docker stats --no-stream --format '{{.Name}}|{{.MemUsage}}|{{.CPUPerc}}')

total=$(awk -v a="$sandbox" -v b="$platform" 'BEGIN{print a+b}')
printf "Sandbox nodes: %8.1f MB\nPlatform:      %8.1f MB\nTOTAL:         %8.1f MB  (mục tiêu < 2560 MB)\n" \
  "$sandbox" "$platform" "$total"
echo "-> $OUT"
