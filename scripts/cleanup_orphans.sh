#!/usr/bin/env bash
# Dọn MỌI tài nguyên sandbox (dùng khi worker crash / sau demo). Cần root.
set -uo pipefail
echo "Containers:"; docker ps -aq --filter label=cyberrange.managed=true | xargs -r docker rm -f
echo "veth:";   for i in $(ip -o link show | awk -F': ' '{print $2}' | cut -d@ -f1 | grep '^cv'); do ip link del "$i" && echo "  - $i"; done
echo "bridges:"; for b in $(ip -o link show type bridge | awk -F': ' '{print $2}' | grep '^cb'); do ip link del "$b" && echo "  - $b"; done
echo "iptables:"; iptables -S CR-FORWARD 2>/dev/null | grep -- '-j ACCEPT' | sed 's/^-A/-D/' | while read -r r; do
  # shellcheck disable=SC2086
  iptables -w $r && echo "  - $r"; done
echo "Xong."
