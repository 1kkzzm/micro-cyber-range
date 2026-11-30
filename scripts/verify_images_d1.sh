#!/bin/bash
# D1 — kiểm tra toàn bộ image node của Role D (host, server, attacker, traffic,
# Lưu ý: host chỉ có openssh-client (không có sshd) nên probe là ssh -V, không phải sshd -t.
# webapp, waf, ids, router). Chỉ kiểm tra, không build: image thiếu thì báo
# FAIL và in lệnh build tương ứng. Chạy từ thư mục gốc của repo.
#   ./scripts/verify_images_d1.sh
# Mỗi image chạy 1 lệnh probe trong container --network none, không cần quyền
# quản trị mạng. Thoát 0 khi tất cả PASS, 1 khi có FAIL.
# --entrypoint "" để lệnh probe không bị entrypoint của image (ids, server)
# nuốt mất hoặc chạy service nền rồi treo.
set -u
cd "$(dirname "$0")/.."
fail=0
check() {
  local image="$1"; shift
  local label="$1"; shift
  if ! docker image inspect "$image" >/dev/null 2>&1; then
    echo "FAIL $label ($image): image chua co — chay ./images/build-all.sh ${label}"
    fail=1; return
  fi
  if out=$(docker run --rm --network none --entrypoint "" "$image" "$@" 2>&1); then
    echo "PASS $label ($image): $*"
  else
    echo "FAIL $label ($image): $* -> $(echo "$out" | head -n 2)"
    fail=1
  fi
}
check cyberrange/host:latest     host     ssh -V
check cyberrange/server:latest   server   nginx -t
check cyberrange/attacker:latest attacker nmap --version
check cyberrange/attacker:latest attacker sqlmap --version
check cyberrange/attacker:latest attacker sh -c 'hydra -h 2>&1 | grep -q "Hydra v"'
check cyberrange/traffic:latest  traffic  python3 --version
check cyberrange/webapp:latest   webapp   python3 --version
check cyberrange/waf:latest      waf      nginx -t
check cyberrange/ids:latest      ids      suricata -V
check cyberrange/router:latest   router   vtysh --help
exit "$fail"
