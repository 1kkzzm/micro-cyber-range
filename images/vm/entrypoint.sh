#!/usr/bin/env bash
# Entrypoint của node VM (issue #91). Chạy trong container `network_mode=none` do orchestrator tạo.
#
# Biến môi trường (orchestrator/runtime/docker_runtime.py đặt khi tạo container):
#   CR_VM_NET     JSON {"interfaces":[{"name":"eth1","ip":"10.0.2.10/24"}],"routes":[{"dst":"default","via":"10.0.2.1"}]}
#   CR_VM_MEMORY  RAM guest cho QEMU (vd 256M)      CR_VM_VCPUS  số vCPU (mặc định 1)
#   CR_VM_ACCEL   kvm | tcg | auto (auto: có /dev/kvm ghi được -> kvm)
#
# Luồng:
#   1. Chờ orchestrator gắn đủ ethN vào netns (engine gắn SAU khi container đã chạy).
#   2. Mỗi ethN: tạo tapN cho QEMU, nối 2 chiều ethN <-> tapN bằng tc ingress + mirred redirect
#      (L2 trong suốt: không cần bridge, không cần promisc; stack của container không thấy gói nào).
#   3. Seed NoCloud (ổ đĩa nhãn `cidata`): user-data là script sh gán IP/route BÊN TRONG guest, tìm
#      NIC theo MAC tất định (không phụ thuộc thứ tự eth0/eth1 trong guest).
#   4. exec QEMU (vòng đời container = vòng đời VM). Serial console: /run/vm/serial.sock (vm-console),
#      log boot: /run/vm/console.log (cũng in ra `docker logs`).
set -euo pipefail

VM_DIR=/run/vm
BASE=/vm/base.qcow2
MEM=${CR_VM_MEMORY:-256M}
VCPUS=${CR_VM_VCPUS:-1}
ACCEL=${CR_VM_ACCEL:-auto}
NET_JSON=${CR_VM_NET:-'{"interfaces":[],"routes":[]}'}
IFACE_TIMEOUT=${CR_VM_IFACE_TIMEOUT:-60}

log() { echo "[vm $(hostname)] $*"; }
die() { log "LỖI: $*"; exit 1; }

mkdir -p "$VM_DIR/seed"
mapfile -t IFACES < <(jq -r '.interfaces[].name' <<<"$NET_JSON")

# --- 1. Chờ interface do orchestrator gắn -------------------------------------------------------
for ifc in "${IFACES[@]}"; do
  for _ in $(seq $((IFACE_TIMEOUT * 10))); do
    [[ -e "/sys/class/net/$ifc" ]] && break
    sleep 0.1
  done
  [[ -e "/sys/class/net/$ifc" ]] || die "quá ${IFACE_TIMEOUT}s chưa thấy $ifc (orchestrator chưa gắn?)"
done
log "đủ interface: ${IFACES[*]:-<không có>}"

# --- 2. ethN <-> tapN ----------------------------------------------------------------------------
HASH=$(hostname | md5sum)
NETARGS=()
declare -A MAC_OF
n=0
for ifc in "${IFACES[@]}"; do
  tap="tap${ifc#eth}"
  mac=$(printf '52:54:00:%s:%s:%02x' "${HASH:0:2}" "${HASH:2:2}" "$n")
  MAC_OF[$ifc]=$mac
  ip tuntap add dev "$tap" mode tap
  ip link set "$tap" mtu "$(cat "/sys/class/net/$ifc/mtu")" up
  ip link set "$ifc" up
  for pair in "$ifc:$tap" "$tap:$ifc"; do
    src=${pair%%:*} dst=${pair##*:}
    tc qdisc add dev "$src" ingress
    # Kernel WSL2 5.15 không có cls_matchall -> dùng u32 "match u32 0 0" (cũng khớp mọi frame)
    tc filter add dev "$src" parent ffff: protocol all matchall \
        action mirred egress redirect dev "$dst" 2>/dev/null \
      || tc filter add dev "$src" parent ffff: protocol all u32 match u32 0 0 \
        action mirred egress redirect dev "$dst"
  done
  # romfile= : không nạp PXE ROM (không cần boot mạng, image không kèm ipxe)
  NETARGS+=(-netdev "tap,id=n$n,ifname=$tap,script=no,downscript=no"
            -device "virtio-net-pci,netdev=n$n,mac=$mac,romfile=")
  n=$((n + 1))
done

# --- 3. Seed NoCloud ------------------------------------------------------------------------------
# CirrOS >= 0.6 đọc meta-data dạng JSON (YAML sẽ bị bỏ qua: "json2fstree failed"). network-interfaces
# (cú pháp /etc/network/interfaces) cho IP tĩnh để guest KHÔNG chờ DHCP (mặc định dhcpcd chờ 3 phút).
# Thứ tự NIC trong guest = thứ tự -device virtio-net trên dòng lệnh QEMU -> eth0, eth1, ...
prefix2mask() { local p=$1 m="" i; for i in 1 2 3 4; do
  if ((p >= 8)); then m+=255; p=$((p - 8)); else m+=$((256 - 2 ** (8 - p))); p=0; fi
  ((i < 4)) && m+=.; done; echo "$m"; }
ENI=$'auto lo\niface lo inet loopback\n'
gidx=0
while IFS=$'\t' read -r name ip; do
  g="eth$gidx"
  if [[ -n "$ip" ]]; then
    ENI+=$'auto '"$g"$'\niface '"$g"$' inet static\n  address '"${ip%/*}"$'\n  netmask '"$(prefix2mask "${ip#*/}")"$'\n'
  else
    ENI+=$'auto '"$g"$'\niface '"$g"$' inet manual\n  up ip link set '"$g"$' up\n'
  fi
  gidx=$((gidx + 1))
done < <(jq -r '.interfaces[] | [.name, (.ip // "")] | @tsv' <<<"$NET_JSON")
while IFS=$'\t' read -r dst via; do
  [[ "$dst" == default ]] && dst=0.0.0.0/0
  ENI+=$'  up ip route replace '"$dst"' via '"$via"$'\n'
done < <(jq -r '.routes[] | [.dst, .via] | @tsv' <<<"$NET_JSON")
jq -n --arg id "$(hostname)-$(date +%s)" --arg host "$(hostname)" --arg eni "$ENI" \
  '{"instance-id": $id, "local-hostname": $host, "network-interfaces": $eni}' \
  >"$VM_DIR/seed/meta-data"
{
  echo '#!/bin/sh'
  echo '# Sinh tự động bởi cyberrange/vm entrypoint: cấu hình mạng theo topology.'
  echo 'say() { echo "CR-VM: $*"; echo "CR-VM: $*" >/dev/console 2>/dev/null; }'
  echo 'ifby() { for d in /sys/class/net/*; do [ "$(cat "$d/address")" = "$1" ] && { basename "$d"; return; }; done; }'
  while IFS=$'\t' read -r name ip; do
    mac=${MAC_OF[$name]}
    echo "d=\$(ifby $mac); [ -n \"\$d\" ] || say 'FAIL không thấy NIC $mac ($name)'"
    echo "ip link set \"\$d\" up"
    [[ -n "$ip" ]] && echo "ip addr flush dev \"\$d\"; ip addr add $ip dev \"\$d\""
  done < <(jq -r '.interfaces[] | [.name, (.ip // "")] | @tsv' <<<"$NET_JSON")
  while IFS=$'\t' read -r dst via; do
    echo "ip route replace $dst via $via"
  done < <(jq -r '.routes[] | [.dst, .via] | @tsv' <<<"$NET_JSON")
  echo 'say "NET-OK $(ip -4 -o addr show | awk '"'"'$2!="lo"{printf "%s=%s ", $2, $4}'"'"')"'
} >"$VM_DIR/seed/user-data"

xorriso -as mkisofs -quiet -V cidata -J -r -o "$VM_DIR/seed.iso" "$VM_DIR/seed" 2>/dev/null \
  || die "không tạo được seed.iso"
if [[ ! -f "$VM_DIR/disk.qcow2" ]]; then
  qemu-img create -q -f qcow2 -b "$BASE" -F qcow2 "$VM_DIR/disk.new.qcow2"
  mv "$VM_DIR/disk.new.qcow2" "$VM_DIR/disk.qcow2"
fi

# --- 4. QEMU --------------------------------------------------------------------------------------
if [[ "$ACCEL" == auto ]]; then
  if [[ -c /dev/kvm && -w /dev/kvm ]]; then ACCEL=kvm; else ACCEL=tcg; fi
elif [[ "$ACCEL" == kvm && ! -w /dev/kvm ]]; then
  ACCEL=tcg
fi
case "$ACCEL" in
  kvm) ACCEL_ARGS=(-accel kvm -cpu host) ;;
  # tb-size: bộ đệm dịch mã của TCG mặc định tới 1 GiB -> vượt memory.max của container và bị
  # OOM-kill (đã gặp: qemu anon-rss 260 MB > 256 MiB). 32 MiB đủ cho guest nhỏ.
  tcg) ACCEL_ARGS=(-accel tcg,tb-size=32 -cpu max); log "Guest chạy bằng TCG" ;;
  *) die "CR_VM_ACCEL không hợp lệ: $ACCEL" ;;
esac
echo "$ACCEL" >"$VM_DIR/accel"
log "QEMU: accel=$ACCEL mem=$MEM vcpus=$VCPUS nics=${#IFACES[@]}"

: >"$VM_DIR/console.log"
tail -n +1 -F "$VM_DIR/console.log" 2>/dev/null &

# Boot thẳng kernel/initrd đã vá (images/vm/patch-guest.sh): `cr.nodhcp` -> guest không chờ DHCP 3 phút.
exec qemu-system-x86_64 "${ACCEL_ARGS[@]}" -name "$(hostname)" -m "$MEM" -smp "$VCPUS" \
  -nodefaults -no-user-config -display none \
  -kernel /vm/vmlinuz -initrd /vm/initrd.img -append "$(cat /vm/cmdline) cr.nodhcp" \
  -chardev "socket,id=ser0,path=$VM_DIR/serial.sock,server=on,wait=off,logfile=$VM_DIR/console.log" \
  -serial chardev:ser0 \
  -monitor "unix:$VM_DIR/monitor.sock,server=on,wait=off" \
  -drive "file=$VM_DIR/disk.qcow2,if=virtio,format=qcow2" \
  -drive "file=$VM_DIR/seed.iso,if=virtio,format=raw,readonly=on" \
  "${NETARGS[@]}"
