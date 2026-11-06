#!/usr/bin/env bash
# =============================================================================
#  Micro Cyber Range — one-command setup (Spec 3.8 / Step 10)
#
#    ./setup.sh            # kiểm tra host -> .env -> build images -> up -> migrate -> seed
#    ./setup.sh --no-build # bỏ qua build (đã build trước)
#    ./setup.sh --dev      # dùng thêm docker-compose.dev.yml
#
#  Yêu cầu: Ubuntu 22.04/24.04 (native, dual-boot, WSL2 hoặc VM), Docker >= 24,
#  Docker Compose >= 2.20, quyền sudo (để nạp kernel module & iptables).
# =============================================================================
set -euo pipefail
cd "$(dirname "$0")"

BUILD=1; DEV=0
for a in "$@"; do
  case "$a" in
    --no-build) BUILD=0 ;;
    --dev) DEV=1 ;;
    -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
  esac
done

c_ok()   { printf "\e[32m✔ %s\e[0m\n" "$*"; }
c_warn() { printf "\e[33m⚠ %s\e[0m\n" "$*"; }
c_err()  { printf "\e[31m✘ %s\e[0m\n" "$*"; exit 1; }
ver_ge() { [ "$(printf '%s\n%s' "$2" "$1" | sort -V | head -1)" = "$2" ]; }

COMPOSE=(docker compose -f docker-compose.yml)
(( DEV )) && COMPOSE+=(-f docker-compose.dev.yml)

echo "== 1/7 Kiểm tra môi trường =="
[[ "$(uname -s)" == "Linux" ]] || c_err "Cần Linux (Ubuntu 22.04/24.04 hoặc WSL2)"
if [[ -f /etc/os-release ]]; then . /etc/os-release; c_ok "OS: ${PRETTY_NAME}"; fi
grep -qi microsoft /proc/version 2>/dev/null && c_warn "Đang chạy trong WSL2 — xem docs/11-deployment.md mục WSL2"

command -v docker >/dev/null || c_err "Chưa cài Docker. Xem https://docs.docker.com/engine/install/ubuntu/"
DV=$(docker version --format '{{.Server.Version}}' 2>/dev/null) || c_err "Docker daemon không chạy / user chưa thuộc group docker"
ver_ge "$DV" "24.0" || c_err "Docker $DV < 24.0"
c_ok "Docker $DV"
CV=$(docker compose version --short 2>/dev/null | sed 's/^v//') || c_err "Chưa có Docker Compose v2"
ver_ge "$CV" "2.20" || c_err "Compose $CV < 2.20"
c_ok "Compose $CV"

[[ -f /sys/fs/cgroup/cgroup.controllers ]] && c_ok "cgroup v2" || c_warn "Không phải cgroup v2 — giới hạn CPU/RAM có thể sai"
[[ -e /dev/kvm ]] && c_ok "KVM khả dụng" || c_warn "Không thấy /dev/kvm (chỉ cần nếu dùng node VM QEMU)"
MEM_GB=$(awk '/MemTotal/ {printf "%d", $2/1024/1024}' /proc/meminfo)
(( MEM_GB >= 8 )) && c_ok "RAM ${MEM_GB}GB" || c_warn "RAM ${MEM_GB}GB (< 8GB, khuyến nghị 16GB)"

echo "== 2/7 Kernel modules & firewall isolation (sudo) =="
sudo bash deploy/security/host-isolation.sh
if command -v apparmor_parser >/dev/null && [[ -d /sys/kernel/security/apparmor ]]; then
  sudo apparmor_parser -r -W deploy/security/apparmor/cyberrange-node && c_ok "AppArmor profile cyberrange-node"
else
  c_warn "AppArmor không khả dụng — bỏ qua profile"
fi

echo "== 3/7 File .env =="
if [[ ! -f .env ]]; then
  cp .env.example .env
  rnd() { openssl rand -hex 32 2>/dev/null || head -c 32 /dev/urandom | xxd -p -c 64; }
  sed -i "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$(rnd)/" .env
  sed -i "s/^CR_JWT_SECRET=.*/CR_JWT_SECRET=$(rnd)/" .env
  sed -i "s/^CR_FLAG_SECRET=.*/CR_FLAG_SECRET=$(rnd)/" .env
  ADMIN_PW="Admin-$(openssl rand -hex 4)"
  sed -i "s/^CR_BOOTSTRAP_ADMIN_PASSWORD=.*/CR_BOOTSTRAP_ADMIN_PASSWORD=${ADMIN_PW}/" .env
  c_ok "Đã tạo .env với secret ngẫu nhiên"
else
  c_ok ".env đã tồn tại — giữ nguyên"
fi
ADMIN_PW=$(grep ^CR_BOOTSTRAP_ADMIN_PASSWORD= .env | cut -d= -f2-)
HTTP_PORT=$(grep ^CR_HTTP_PORT= .env | cut -d= -f2- || echo 8080)

if (( BUILD )); then
  echo "== 4/7 Build image node sandbox =="
  ./images/build-all.sh
  echo "== 5/7 Build & pull service images =="
  "${COMPOSE[@]}" pull --ignore-buildable postgres redis docker-proxy
  "${COMPOSE[@]}" build
else
  c_warn "Bỏ qua build (--no-build)"
fi

echo "== 6/7 Khởi động (migration chạy tự động trong container api) =="
"${COMPOSE[@]}" up -d
printf "Chờ API healthy"
for _ in $(seq 1 60); do
  if curl -fs "http://localhost:${HTTP_PORT}/api/v1/health" >/dev/null 2>&1; then echo; c_ok "API OK"; break; fi
  printf "."; sleep 2
done

echo "== 7/7 Seed dữ liệu mẫu =="
# TODO(BE) tuần 8: scripts/seed.py — tạo instructor/student demo + import 2 scenario mẫu
"${COMPOSE[@]}" exec -T api python /srv/scripts/seed.py 2>/dev/null \
  || c_warn "Chưa có seed.py (sẽ làm ở tuần 8) — import scenario thủ công trên UI"

cat <<EOF

=============================================================
  Micro Cyber Range đã chạy:  http://localhost:${HTTP_PORT}
  Swagger API:               http://localhost:${HTTP_PORT}/docs
  Admin:                     admin / ${ADMIN_PW}
  Dừng:   docker compose down     Log:  docker compose logs -f api worker
=============================================================
EOF
