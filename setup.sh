#!/usr/bin/env bash
# =============================================================================
#  Micro Cyber Range — one-command setup (Spec 3.8 / Step 10)
#
#    ./setup.sh              # cài Docker nếu thiếu -> kiểm tra host -> .env -> build -> up -> seed
#    ./setup.sh --managed    # build image cần cho cấu hình web managed mặc định
#    ./setup.sh --gui        # build desktop và bật Guacamole
#    ./setup.sh --no-build   # bỏ qua build (đã build trước)
#    ./setup.sh --dev        # dùng thêm docker-compose.dev.yml
#    ./setup.sh --no-install # KHÔNG tự cài Docker (báo lỗi nếu thiếu)
#
#  Yêu cầu: Ubuntu 22.04/24.04 (native, dual-boot, VM hoặc WSL2), quyền sudo (cài gói, nạp kernel
#  module, iptables, AppArmor). Docker >= 24 + Compose >= 2.20: tự cài từ kho apt của Ubuntu nếu thiếu.
# =============================================================================
set -euo pipefail
cd "$(dirname "$0")"

BUILD=1; DEV=0; INSTALL=1; MANAGED=0; GUI=0
for a in "$@"; do
  case "$a" in
    --no-build) BUILD=0 ;;
    --managed) MANAGED=1 ;;
    --gui) GUI=1 ;;
    --dev) DEV=1 ;;
    --no-install) INSTALL=0 ;;
    -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
  esac
done

c_ok()   { printf "\e[32m✔ %s\e[0m\n" "$*"; }
c_warn() { printf "\e[33m⚠ %s\e[0m\n" "$*"; }
c_err()  { printf "\e[31m✘ %s\e[0m\n" "$*"; exit 1; }
ver_ge() { [ "$(printf '%s\n%s' "$2" "$1" | sort -V | head -1)" = "$2" ]; }
# Ghi/ghi đè KEY=VALUE trong .env (giữ nguyên các dòng khác)
env_set() { if grep -q "^$1=" .env; then sed -i "s|^$1=.*|$1=$2|" .env; else echo "$1=$2" >>.env; fi; }

COMPOSE=(docker compose -f docker-compose.yml)
(( DEV )) && COMPOSE+=(-f docker-compose.dev.yml)
(( GUI )) && COMPOSE+=(--profile gui)

echo "== 1/7 Kiểm tra môi trường =="
[[ "$(uname -s)" == "Linux" ]] || c_err "Cần Linux (Ubuntu 22.04/24.04 hoặc WSL2)"
if [[ -f /etc/os-release ]]; then . /etc/os-release; c_ok "OS: ${PRETTY_NAME}"; fi
if grep -qi microsoft /proc/version 2>/dev/null; then
  c_warn "Đang chạy trong WSL2 — xem docs/11-deployment.md mục WSL2"
  [[ "$(ps -p 1 -o comm= 2>/dev/null)" == systemd ]]     || c_err "WSL2 chưa bật systemd: thêm [boot] systemd=true vào /etc/wsl.conf rồi chạy 'wsl --shutdown' trên Windows"
fi
# `sudo true` (không dùng `sudo -v`: -v đòi mật khẩu nếu BẤT KỲ rule sudoers nào cần, kể cả khi user có NOPASSWD)
sudo true || c_err "Cần quyền sudo"

# --- Docker: tự cài từ kho apt của Ubuntu nếu chưa có (docker.io 24+ / docker-compose-v2) ---------
if ! command -v docker >/dev/null || ! docker compose version >/dev/null 2>&1; then
  (( INSTALL )) || c_err "Chưa có Docker/Compose v2 (bỏ --no-install để setup.sh tự cài)"
  [[ "${ID:-}" == "ubuntu" ]] || c_err "Tự cài Docker chỉ hỗ trợ Ubuntu. Xem https://docs.docker.com/engine/install/"
  echo "-- Cài Docker từ kho apt của Ubuntu"
  sudo apt-get update -qq
  PKGS=(docker.io docker-compose-v2)
  # buildx: builder mặc định của `docker compose build` (không có thì Compose báo thiếu plugin)
  apt-cache show docker-buildx >/dev/null 2>&1 && PKGS+=(docker-buildx)
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "${PKGS[@]}" >/dev/null
  sudo systemctl enable --now docker
  c_ok "Đã cài: ${PKGS[*]}"
fi
# User chưa thuộc group docker (hoặc vừa được thêm, phiên hiện tại chưa nhận) -> thêm rồi chạy lại
# script trong group docker bằng `sg` (không cần đăng xuất).
if ! docker info >/dev/null 2>&1; then
  if ! id -nG "$USER" | tr ' ' '\n' | grep -qx docker; then
    sudo usermod -aG docker "$USER"
    c_ok "Đã thêm $USER vào group docker"
  fi
  if [[ -z "${CR_SETUP_REEXEC:-}" ]] && sudo docker info >/dev/null 2>&1; then
    echo "-- Chạy lại setup.sh trong group docker"
    ARGS=""; (( $# )) && ARGS=$(printf '%q ' "$@")  # không có tham số thì không truyền '' thừa
    exec sg docker -c "CR_SETUP_REEXEC=1 bash $(printf '%q' "$0") $ARGS"
  fi
  c_err "Docker daemon không chạy hoặc không truy cập được (sudo systemctl status docker)"
fi

DV=$(docker version --format '{{.Server.Version}}' 2>/dev/null) || c_err "Docker daemon không chạy"
ver_ge "$DV" "24.0" || c_err "Docker $DV < 24.0"
c_ok "Docker $DV"
CV=$(docker compose version --short 2>/dev/null | sed 's/^v//') || c_err "Chưa có Docker Compose v2"
ver_ge "$CV" "2.20" || c_err "Compose $CV < 2.20"
c_ok "Compose $CV"
# Docker Desktop chạy daemon trong VM riêng: worker không thấy PID/netns của container
if docker info --format '{{.OperatingSystem}}' 2>/dev/null | grep -qi "docker desktop"; then
  c_err "Docker Desktop không dùng được với driver linux-bridge — cài Docker Engine trong Ubuntu/WSL2 (docs/11 §4)"
fi

[[ -f /sys/fs/cgroup/cgroup.controllers ]] && c_ok "cgroup v2" || c_warn "Không phải cgroup v2 — giới hạn CPU/RAM có thể sai"
if [[ $(uname -m) == x86_64 && -c /dev/kvm ]]; then
  VM_KVM=1
  c_ok "KVM khả dụng cho guest x86_64"
else
  VM_KVM=0
  c_warn "Guest x86_64 sẽ chạy TCG trên host này"
fi
MEM_GB=$(awk '/MemTotal/ {printf "%.0f", $2/1024/1024}' /proc/meminfo)
(( MEM_GB >= 8 )) && c_ok "RAM ${MEM_GB}GB" || c_warn "RAM ${MEM_GB}GB (< 8GB, khuyến nghị 16GB)"
for t in curl openssl; do command -v "$t" >/dev/null || sudo apt-get install -y -qq "$t" >/dev/null; done

echo "== 2/7 Kernel modules & firewall isolation (sudo) =="
sudo bash deploy/security/host-isolation.sh

# Thử thật từng tính năng kernel trong 1 netns tạm (không đụng mạng host). Không tin `modprobe`:
# kernel WSL2 5.15 build thẳng phần lớn tính năng vào kernel (=y) -> modprobe có thể báo lỗi dù có.
# Classifier: matchall, thiếu thì u32 (WSL2 5.15 không có cls_matchall nhưng có cls_u32) — giống driver.
probe_kernel() {
  local ns="crprobe$$" rc=0
  sudo ip netns add "$ns" || return 2
  sudo ip -n "$ns" link add crpb0 type bridge 2>/dev/null || rc=2
  if ! sudo ip -n "$ns" link add crpv0 type veth peer name crpv1 2>/dev/null; then
    rc=2
  elif ! { sudo ip netns exec "$ns" tc qdisc add dev crpv0 ingress \
        && { sudo ip netns exec "$ns" tc filter add dev crpv0 parent ffff: protocol all matchall \
               action mirred egress mirror dev crpv1 \
             || sudo ip netns exec "$ns" tc filter add dev crpv0 parent ffff: protocol all \
               u32 match u32 0 0 action mirred egress mirror dev crpv1; }; } >/dev/null 2>&1; then
    (( rc )) || rc=1
  fi
  sudo ip netns del "$ns"
  return $rc
}
IDS_MIRROR=tc
if probe_kernel; then
  c_ok "Kernel: bridge, veth, tc ingress + mirred (IDS nhận traffic qua tc mirred)"
else
  case $? in
    1) IDS_MIRROR=hub
       c_warn "Kernel thiếu sch_ingress/act_mirred (hoặc cả cls_matchall lẫn cls_u32) — IDS chạy chế độ dự phòng hub (docs/11 §4)" ;;
    *) c_err "Kernel thiếu bridge/veth hoặc không tạo được netns — driver linux-bridge không chạy được" ;;
  esac
fi
[[ -e /proc/sys/net/bridge/bridge-nf-call-iptables ]] \
  || c_warn "Không có br_netfilter — iptables không thấy traffic trong bridge (cô lập giữa sandbox vẫn giữ nhờ bridge riêng)"
APPARMOR=none
if command -v apparmor_parser >/dev/null && [[ -d /sys/kernel/security/apparmor ]]; then
  # Cài vào /etc/apparmor.d để apparmor.service tự nạp lại khi khởi động. Chỉ `apparmor_parser -r`
  # thì profile mất sau reboot, trong khi .env vẫn ghi ORCH_APPARMOR_PROFILE=cyberrange-node ->
  # Docker từ chối tạo MỌI node ("unable to apply apparmor profile") — đã gặp trên VM.
  sudo install -m 0644 deploy/security/apparmor/cyberrange-node /etc/apparmor.d/cyberrange-node \
    && sudo apparmor_parser -r -W /etc/apparmor.d/cyberrange-node && APPARMOR=cyberrange-node \
    && c_ok "AppArmor profile cyberrange-node (cài vào /etc/apparmor.d, tự nạp khi khởi động)"
else
  c_warn "AppArmor không khả dụng — node dùng profile mặc định của Docker"
fi

echo "== 3/7 File .env =="
if [[ ! -f .env ]]; then
  cp .env.example .env
  rnd() { openssl rand -hex 32; }
  env_set POSTGRES_PASSWORD "$(rnd)"
  env_set CR_JWT_SECRET "$(rnd)"
  env_set CR_FLAG_SECRET "$(rnd)"
  env_set CR_BOOTSTRAP_ADMIN_PASSWORD "Admin-$(openssl rand -hex 4)"
  chmod 600 .env
  c_ok "Đã tạo .env với secret ngẫu nhiên"
else
  c_ok ".env đã tồn tại — giữ nguyên secret"
fi
if (( GUI )) && ! grep -q '^CR_DESKTOP_VNC_SECRET=.' .env; then
  env_set CR_DESKTOP_VNC_SECRET "$(openssl rand -hex 32)"
fi
# Worker chạy trong container không đọc được danh sách profile AppArmor của host -> truyền qua .env
env_set ORCH_APPARMOR_PROFILE "$APPARMOR"
# Node VM (kind: vm) dùng /dev/kvm nếu host có; worker trong container không tự thấy -> ghi vào .env
env_set ORCH_VM_KVM "$VM_KVM"
VM_ENABLED=${CR_VM_ENABLED:-$(sed -n 's/^CR_VM_ENABLED=//p' .env | tail -n 1)}
case "${VM_ENABLED,,}" in
  1|true|yes|on) VM_ENABLED=1 ;;
  0|false|no|off|'') VM_ENABLED=0 ;;
  *) c_err "CR_VM_ENABLED không hợp lệ. Dùng 0 hoặc 1." ;;
esac
env_set CR_VM_ENABLED "$VM_ENABLED"
# Image Metasploit (~3.6GB, D16) chỉ dùng cho scenario adversary có payload msf.
MSF_ENABLED=${CR_MSF_ENABLED:-$(sed -n 's/^CR_MSF_ENABLED=//p' .env | tail -n 1)}
case "${MSF_ENABLED,,}" in
  1|true|yes|on) MSF_ENABLED=1 ;;
  0|false|no|off|'') MSF_ENABLED=0 ;;
  *) c_err "CR_MSF_ENABLED không hợp lệ. Dùng 0 hoặc 1." ;;
esac
env_set CR_MSF_ENABLED "$MSF_ENABLED"
# Cách mirror traffic sang IDS theo kết quả thử kernel ở bước 2 (tc | hub)
env_set ORCH_IDS_MIRROR "$IDS_MIRROR"
ADMIN_PW=$(grep ^CR_BOOTSTRAP_ADMIN_PASSWORD= .env | cut -d= -f2-)
HTTP_PORT=$(grep ^CR_HTTP_PORT= .env | cut -d= -f2- || true)
HTTP_PORT=${HTTP_PORT:-8080}

LAB_SOCKET=$("${COMPOSE[@]}" config --format json | python3 -c '
import json, sys
volumes = json.load(sys.stdin)["services"]["worker"]["volumes"]
print(next(volume["source"] for volume in volumes if volume["target"] == "/var/run/docker.sock"))
')
[[ -S "$LAB_SOCKET" ]] || c_err "Không tìm thấy socket Docker của lab: $LAB_SOCKET"
if [[ "$APPARMOR" != none ]]; then
  LAB_SECURITY=$(sudo docker -H "unix://$LAB_SOCKET" info --format '{{range .SecurityOptions}}{{println .}}{{end}}') \
    || c_err "Không thể kiểm tra daemon Docker của lab: $LAB_SOCKET"
  grep -Eq '^name=apparmor(,|$)' <<< "$LAB_SECURITY" \
    || c_err "Daemon Docker của lab không hỗ trợ AppArmor: $LAB_SOCKET (cần profile $APPARMOR)"
fi

if (( BUILD )); then
  echo "== 4/7 Build image node sandbox =="
  # Build từng image: 1 image lỗi (vd đổi tag upstream) không được chặn cả nền tảng khởi động.
  # `timeout` + thử lại 1 lần: apk/apt có thể treo vô hạn khi mirror đứt giữa chừng (gặp thật
  # trên VM: `apk add` đứng 2 giờ, không còn kết nối TCP nào).
  BUILD_TIMEOUT=${CR_BUILD_TIMEOUT:-900}
  FAILED=()
  MANAGED_IMAGES=(router host server traffic ids attacker)
  (( GUI )) && MANAGED_IMAGES+=(desktop)
  (( VM_ENABLED )) && MANAGED_IMAGES+=(vm)
  (( MSF_ENABLED )) && MANAGED_IMAGES+=(attacker-msf)
  NODE_IMAGES=("${MANAGED_IMAGES[@]}")
  if (( ! MANAGED )); then
    NODE_IMAGES+=(webapp waf)
    (( VM_ENABLED )) || NODE_IMAGES+=(vm)
  fi
  for img in "${NODE_IMAGES[@]}"; do
    ok=0
    for try in 1 2; do
      if timeout "$BUILD_TIMEOUT" ./images/build-all.sh "$img" >/dev/null 2>"/tmp/cr-build-$img.log"; then
        ok=1; break
      fi
      (( try == 1 )) && c_warn "cyberrange/$img lỗi/quá ${BUILD_TIMEOUT}s — thử lại"
    done
    if (( ok )); then c_ok "cyberrange/$img"
    elif [[ "$img" == desktop ]]; then c_err "Desktop build lỗi — xem /tmp/cr-build-desktop.log"
    else FAILED+=("$img"); c_warn "cyberrange/$img build lỗi — xem /tmp/cr-build-$img.log"; fi
  done
  if ((${#FAILED[@]})); then
    (( ! MANAGED )) || c_err "Image managed lỗi: ${FAILED[*]} — xem /tmp/cr-build-<image>.log"
    c_warn "Image lỗi: ${FAILED[*]} — scenario dùng các image này sẽ không chạy được"
  fi
  if [[ ! "$LAB_SOCKET" -ef /var/run/docker.sock ]]; then
    LAB_TAGS=()
    for img in "${MANAGED_IMAGES[@]}"; do LAB_TAGS+=("cyberrange/$img:latest"); done
    docker save "${LAB_TAGS[@]}" | sudo docker -H "unix://$LAB_SOCKET" load \
      || c_err "Không thể cập nhật image trên daemon Docker của lab"
  fi
  echo "== 5/7 Build & pull service images =="
  "${COMPOSE[@]}" pull -q --ignore-buildable postgres redis docker-proxy
  "${COMPOSE[@]}" build
else
  c_warn "Bỏ qua build (--no-build)"
fi

echo "== 6/7 Khởi động (migration chạy tự động trong container api) =="
UP=(up -d)
if (( GUI )); then
  docker image inspect cyberrange/desktop:latest >/dev/null 2>&1 \
    || c_err "Thiếu image cyberrange/desktop:latest (bỏ --no-build để build)"
  UP+=(--wait --wait-timeout 180)
fi
"${COMPOSE[@]}" "${UP[@]}"
printf "Chờ API healthy"
HEALTHY=0
for _ in $(seq 1 90); do
  if curl -fs "http://localhost:${HTTP_PORT}/api/v1/health" >/dev/null 2>&1; then HEALTHY=1; break; fi
  printf "."; sleep 2
done
echo
if (( ! HEALTHY )); then
  "${COMPOSE[@]}" ps
  "${COMPOSE[@]}" logs --tail 30 api web
  c_err "API không healthy sau 180 s — xem log ở trên (docs/11-deployment.md mục Xử lý sự cố)"
fi
c_ok "API OK"
# Xác nhận đăng nhập admin được (tiêu chí Step 10: "đăng nhập được UI")
LOGIN=$(curl -s -o /dev/null -w '%{http_code}' -H 'Content-Type: application/json' \
  -d "{\"username\":\"admin\",\"password\":\"${ADMIN_PW}\"}" "http://localhost:${HTTP_PORT}/api/v1/auth/login")
[[ "$LOGIN" == 200 ]] && c_ok "Đăng nhập admin OK" \
  || c_warn "Đăng nhập admin trả HTTP $LOGIN (DB đã có user từ trước? mật khẩu admin chỉ tạo lần đầu)"
# Worker nhúng Beat; nếu container này chết thì job provision nằm pending mãi và UI treo
# "Provisioning …". Kiểm tra sau khi API sẵn sàng (worker depends_on api healthy).
WORKER_STATE=""
for _ in $(seq 1 20); do
  WORKER_STATE=$("${COMPOSE[@]}" ps --format '{{.Service}} {{.State}}' 2>/dev/null \
    | awk '$1=="worker"{print $2; exit}' || true)
  [[ "$WORKER_STATE" == "running" ]] && break
  sleep 2
done
if [[ "$WORKER_STATE" != "running" ]]; then
  "${COMPOSE[@]}" ps
  "${COMPOSE[@]}" logs --tail 40 worker || true
  c_err "Container worker không chạy (state=${WORKER_STATE:-không tìm thấy}) — job provision sẽ treo ở pending. Thử: docker compose up -d --no-deps --force-recreate worker"
fi
c_ok "Worker/Beat đang chạy"
"${COMPOSE[@]}" ps --format '{{.Service}}: {{.State}}' | sed 's/^/   /'

echo "== 7/7 Seed dữ liệu mẫu =="
if [[ "${CR_SEED_DEMO:-0}" == 1 ]]; then
  "${COMPOSE[@]}" exec -T api python /srv/scripts/seed.py </dev/null
else
  echo "   Bỏ qua tài khoản demo (CR_SEED_DEMO=1 để bật)."
fi

cat <<EOF

=============================================================
  Micro Cyber Range đã chạy:  http://localhost:${HTTP_PORT}
  Swagger API:               http://localhost:${HTTP_PORT}/docs
  Admin:                     admin / ${ADMIN_PW}
  Dừng:   docker compose down     Log:  docker compose logs -f api worker
=============================================================
EOF
