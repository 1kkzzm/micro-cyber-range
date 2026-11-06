#!/bin/bash
# Interface được orchestrator gắn SAU khi container start -> phải chờ eth1 xuất hiện.
IFACE="${IDS_IFACE:-eth1}"
for _ in $(seq 1 150); do ip link show "$IFACE" >/dev/null 2>&1 && break; sleep 0.2; done
ip link set "$IFACE" up promisc on
echo "[ids] listening on $IFACE"
exec suricata -c /etc/suricata/suricata.yaml --af-packet="$IFACE" -v
