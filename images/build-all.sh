#!/usr/bin/env bash
# Build toàn bộ image node của sandbox. setup.sh gọi script này.
#   ./images/build-all.sh            # build tất cả
#   ./images/build-all.sh router ids # build một số
set -euo pipefail
cd "$(dirname "$0")"
ALL=(router host server attacker attacker-msf traffic ids webapp waf vm)
TARGETS=("${@:-${ALL[@]}}")
for img in "${TARGETS[@]}"; do
  echo "==> cyberrange/${img}:latest"
  context="./${img}"
  if [[ "$img" == host ]]; then
    context=.  # host dùng chung traffic/traffic_gen.py với image traffic
  fi
  docker build -q -f "./${img}/Dockerfile" -t "cyberrange/${img}:latest" "$context"
done
docker images "cyberrange/*" --format 'table {{.Repository}}\t{{.Size}}'
