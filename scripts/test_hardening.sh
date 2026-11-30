#!/usr/bin/env bash
# Kiểm chứng hardening node sandbox (Step 9, issue A12). Chạy bằng root sau khi nạp AppArmor:
#     sudo apparmor_parser -r -W deploy/security/apparmor/cyberrange-node   (setup.sh đã làm)
#     sudo ./scripts/test_hardening.sh
#
#   1. Dựng 1 sandbox gồm đủ các kind có image: router, host, server, attacker, ids, traffic.
#   2. `docker inspect`: CapDrop=[ALL], NetworkMode=none, SecurityOpt có no-new-privileges + seccomp
#      (node.json) + apparmor=cyberrange-node; mọi node vẫn RUNNING; FRR, Suricata vẫn chạy.
#   3. Thử các kỹ thuật thoát container từ bên trong node (đặc biệt router — có CAP_SYS_ADMIN):
#      mount, unshare user namespace, nạp kernel module, đọc /proc/kcore, sysrq, sysctl kernel.*
#      -> tất cả phải BỊ CHẶN. (Docker luôn mount /proc/sys chỉ đọc -> sysctl mạng của router đặt
#      lúc tạo container: ip_forward=1, rp_filter=2.)
#   4. So sánh: cùng image router + CAP_SYS_ADMIN nhưng dùng profile mặc định của Docker -> cho thấy
#      node.json chặn được thứ mà profile mặc định để lọt.
set -uo pipefail
cd "$(dirname "$0")/.."
[[ $EUID -eq 0 ]] || { echo "Cần chạy bằng root: sudo $0"; exit 2; }

SID=dddddd04-0000-0000-0000-000000000000
S=dddddd
OUT=${OUT:-docs/report/data/hardening.log}
mkdir -p "$(dirname "$OUT")"
exec > >(tee "$OUT") 2>&1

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
TOPO=$(mktemp --suffix=.yaml)
trap '"${CRANGE[@]}" down "$SID" >/dev/null 2>&1; docker rm -f cr-hardening-baseline >/dev/null 2>&1; rm -f "$TOPO"' EXIT

cat >"$TOPO" <<'EOF'
apiVersion: cyberrange.io/v1
kind: Lab
metadata: {name: hardening-check, title: "Hardening check (mọi kind)"}
defaults:
  resources: {cpus: 0.25, memory: 128m, pids: 256}
networks: [{name: lan, subnet: 10.9.0.0/24}, {name: lan2, subnet: 10.9.1.0/24}]  # router cần >= 2 iface (validator #44)
nodes:
  - {name: r1, kind: router, image: "cyberrange/router:latest",
     interfaces: [{name: eth1, network: lan, ip: 10.9.0.1/24}, {name: eth2, network: lan2, ip: 10.9.1.1/24}]}
  - {name: h1, kind: host, image: "cyberrange/host:latest",
     interfaces: [{name: eth1, network: lan, ip: 10.9.0.10/24}]}
  - {name: web, kind: server, image: "cyberrange/webapp:latest",
     interfaces: [{name: eth1, network: lan, ip: 10.9.0.20/24}]}
  - {name: atk, kind: attacker, image: "cyberrange/attacker:latest",
     interfaces: [{name: eth1, network: lan, ip: 10.9.0.66/24}]}
  - {name: ids, kind: ids, image: "cyberrange/ids:latest", resources: {cpus: 0.5, memory: 256m, pids: 256},
     interfaces: [{name: eth1, network: lan}]}
  - {name: tg, kind: traffic, image: "cyberrange/traffic:latest",
     interfaces: [{name: eth1, network: lan, ip: 10.9.0.30/24}]}
EOF
NODES="r1 h1 web atk ids tg"

echo "== Môi trường =="
echo "kernel $(uname -r), docker $(docker version --format '{{.Server.Version}}'), AppArmor: $(aa-enabled 2>/dev/null || echo ?)"
grep -q '^cyberrange-node ' /sys/kernel/security/apparmor/profiles && ok "AppArmor profile cyberrange-node đã nạp" \
  || fail "chưa nạp AppArmor profile (sudo apparmor_parser -r -W deploy/security/apparmor/cyberrange-node)"

echo; echo "== 1. Dựng sandbox (6 kind) =="
"${CRANGE[@]}" up "$TOPO" --id "$SID" >/dev/null || { echo "Không dựng được sandbox"; exit 1; }
sleep 5

echo; echo "== 2. docker inspect + node vẫn hoạt động =="
for n in $NODES; do
  c="cr-$S-$n"
  read -r running capdrop netmode aa < <(docker inspect -f \
    '{{.State.Running}} {{json .HostConfig.CapDrop}} {{.HostConfig.NetworkMode}} {{.AppArmorProfile}}' "$c")
  secopt=$(docker inspect -f '{{json .HostConfig.SecurityOpt}}' "$c")
  nnp=$(grep -c 'no-new-privileges:true' <<<"$secopt")
  sec=$(grep -c 'seccomp=' <<<"$secopt")
  msg="$n: running=$running capdrop=$capdrop net=$netmode apparmor=$aa no-new-privs=$nnp seccomp=$sec"
  if [[ $running == true && $capdrop == '["ALL"]' && $netmode == none && $aa == cyberrange-node \
    && $nnp == 1 && $sec == 1 ]]; then ok "$msg"; else fail "$msg"; fi
done
docker exec "cr-$S-r1" vtysh -c 'show version' 2>/dev/null | head -1 | grep -q FRRouting \
  && ok "r1: FRR chạy, vtysh trả lời" || fail "r1: FRR không chạy"
docker exec "cr-$S-ids" sh -c 'pgrep -x Suricata-Main || pgrep suricata' >/dev/null \
  && ok "ids: Suricata đang chạy" || fail "ids: Suricata không chạy"
docker exec "cr-$S-h1" ping -c2 -W1 10.9.0.1 >/dev/null && ok "h1 -> r1 ping được" || fail "h1 không ping được r1"
for n in ids tg; do
  ro=$(docker inspect -f '{{.HostConfig.ReadonlyRootfs}}' "cr-$S-$n")
  [[ $ro == true ]] && ok "$n: root filesystem chỉ đọc (ReadonlyRootfs=true)" || fail "$n: ReadonlyRootfs=$ro"
  docker exec "cr-$S-$n" sh -c 'echo x > /etc/pwned' >/dev/null 2>&1 && fail "$n: ghi được vào /etc"     || ok "$n: không ghi được vào /etc"
done
RS=$(docker exec "cr-$S-r1" sh -c 'echo $(cat /proc/sys/net/ipv4/ip_forward) $(cat /proc/sys/net/ipv4/conf/all/rp_filter)')
[[ "$RS" == "1 2" ]] && ok "r1: ip_forward=1, rp_filter=2 (loose) đặt lúc tạo container" \
  || fail "r1: ip_forward/rp_filter = $RS (mong đợi '1 2')"

echo; echo "== 3. Thử thoát container (phải bị chặn) =="
blocked() { # blocked <node> <mô tả> <lệnh>
  if docker exec "cr-$S-$1" sh -c "$3" >/dev/null 2>&1; then fail "$1: $2 — LÀM ĐƯỢC"; else ok "$1: $2 — bị chặn"; fi
}
for n in r1 h1; do
  blocked "$n" "mount tmpfs" "mount -t tmpfs none /mnt"
  blocked "$n" "unshare user namespace (unshare -U)" "unshare -U true"
  blocked "$n" "nạp kernel module" "modprobe dummy || insmod /nonexistent.ko"
  blocked "$n" "đọc /proc/kcore" "head -c1 /proc/kcore"
  blocked "$n" "ghi /proc/sysrq-trigger" "echo h > /proc/sysrq-trigger"
  blocked "$n" "sysctl kernel.* của host" "sysctl -w kernel.domainname=pwned"
  blocked "$n" "ghi /sys (ngoài cgroup)" "echo 1 > /sys/kernel/mm/ksm/run"
done
blocked r1 "unshare(CLONE_NEWUSER) qua syscall (python)" \
  "python3 -c 'import os; os.unshare(0x10000000)'"
blocked r1 "setns vào netns khác (nsenter)" "nsenter --net=/proc/1/ns/net true"
CG=$(docker exec "cr-$S-h1" cat /proc/1/cgroup)
[[ "$CG" == "0::/" ]] && ok "h1: /proc/1/cgroup = '0::/' (cgroup namespace riêng, không lộ đường dẫn host)" \
  || echo "  ℹ h1: /proc/1/cgroup = $CG"

echo; echo "== 4. So sánh: router + CAP_SYS_ADMIN với profile MẶC ĐỊNH của Docker =="
docker run -d --name cr-hardening-baseline --network none --cap-drop ALL --cap-add SYS_ADMIN \
  --security-opt no-new-privileges:true --entrypoint sleep cyberrange/router:latest 60 >/dev/null
if docker exec cr-hardening-baseline python3 -c 'import os; os.unshare(0x10000000)' >/dev/null 2>&1; then
  echo "  ℹ docker-default: unshare(CLONE_NEWUSER) THÀNH CÔNG -> node.json chặn được lỗ hổng mà profile mặc định để lọt"
else
  echo "  ℹ docker-default: unshare(CLONE_NEWUSER) cũng bị chặn trên host này"
fi
docker rm -f cr-hardening-baseline >/dev/null

echo; echo "== 5. Teardown nhanh (AppArmor phải cho runc gửi SIGKILL) =="
T0=$(date +%s.%N)
"${CRANGE[@]}" down "$SID" >/dev/null 2>&1
TD=$(awk -v a="$T0" -v b="$(date +%s.%N)" 'BEGIN{printf "%.1f", b-a}')
awk -v t="$TD" 'BEGIN{exit !(t < 10)}' && ok "teardown 6 node mất ${TD}s"   || fail "teardown mất ${TD}s (thường do AppArmor chặn signal từ runc — xem dmesg)"

echo
if ((FAIL)); then echo "HARDENING: FAIL"; exit 1; fi
echo "HARDENING: PASS"
echo "Log: $OUT"
