#!/bin/sh
# Chạy lúc BUILD image (stage `guest` của Dockerfile): chuẩn bị guest CirrOS cho boot thẳng kernel.
#
# Vì sao: init của CirrOS 0.6 chạy cứng `dhcpcd --noipv4ll -w -t 180` (/etc/init.d/S40network) ->
# trong sandbox không có DHCP server, guest đứng chờ 3 phút rồi mới chạy user-data (đã đo: ping được
# sau ~186 s). Ta lấy kernel + initrd ra khỏi đĩa, vá 2 script DHCP để BỎ QUA khi kernel cmdline có
# `cr.nodhcp`, rồi QEMU boot bằng -kernel/-initrd/-append (images/vm/entrypoint.sh). IP/route vẫn do
# seed NoCloud (user-data) cấu hình như cũ.
#
# Vào:  /base.qcow2 (đã kiểm SHA256)       Ra: /out/{base.qcow2, vmlinuz, initrd.img, cmdline}
set -eu
mkdir -p /out /w
cd /w
cp /base.qcow2 /out/base.qcow2

qemu-img convert -O raw /base.qcow2 disk.raw
# Phân vùng 1 (ext3, nhãn cirros-rootfs) chứa /boot/vmlinuz-* và /boot/initrd.img-*.
part=$(sfdisk -J disk.raw | jq -c '.partitiontable.partitions[] | select(.node | endswith("raw1"))')
start=$(echo "$part" | jq .start)
size=$(echo "$part" | jq .size)
dd if=disk.raw of=root.ext bs=512 skip="$start" count="$size" status=none

kernel=$(debugfs -R "ls /boot" root.ext 2>/dev/null | tr -s ' ' '\n' | grep -m1 '^vmlinuz-')
initrd=$(debugfs -R "ls /boot" root.ext 2>/dev/null | tr -s ' ' '\n' | grep -m1 '^initrd.img-')
[ -n "$kernel" ] && [ -n "$initrd" ] || { echo "không tìm thấy kernel/initrd trong /boot"; exit 1; }
debugfs -R "dump /boot/$kernel /out/vmlinuz" root.ext 2>/dev/null
debugfs -R "dump /boot/$initrd initrd.gz" root.ext 2>/dev/null

# Cmdline gốc lấy từ grub legacy (menu.lst: "kernel /vmlinuz <cmdline>")
debugfs -R "cat /boot/grub/menu.lst" root.ext 2>/dev/null \
  | awk '$1 == "kernel" { $1 = ""; $2 = ""; sub(/^ +/, ""); print }' >/out/cmdline
grep -q cirros-rootfs /out/cmdline || { echo "cmdline lạ: $(cat /out/cmdline)"; exit 1; }

mkdir ir
(cd ir && zcat ../initrd.gz | cpio -idm --quiet)
SKIP='grep -qw cr.nodhcp /proc/cmdline'
sed -i "s#^\([[:space:]]*\)/sbin/dhcpcd --noipv4ll -w -t 180#\1$SKIP || /sbin/dhcpcd --noipv4ll -w -t 180#" \
  ir/etc/init.d/S40network
sed -i "s#^\[ -f \$CONFIG \] || exit 0#&\n$SKIP \&\& exit 0#" ir/etc/init.d/S41dhcpcd
grep -q "cr.nodhcp" ir/etc/init.d/S40network || { echo "vá S40network thất bại"; exit 1; }
grep -q "cr.nodhcp" ir/etc/init.d/S41dhcpcd || { echo "vá S41dhcpcd thất bại"; exit 1; }
(cd ir && find . | cpio -o -H newc --quiet | gzip -9 >/out/initrd.img)

echo "guest: kernel=$kernel initrd=$initrd cmdline='$(cat /out/cmdline)'"
