#!/bin/sh
# Apply the IPv4 policy inside the dedicated VPN node, before enabling wg0.
set -eu

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

[ "$#" = 2 ] || fail 'Usage: configure-vpn-firewall LAB_INTERFACE PEER_IPV4'
lab=$1
peer=$2
case "$lab" in
  ''|lo|wg0|-*|*[!a-zA-Z0-9_.-]*) fail 'Invalid lab interface' ;;
esac
printf '%s\n' "$peer" | awk -F. '
  NR != 1 || NF != 4 { exit 1 }
  {
    for (i = 1; i <= 4; i++)
      if ($i !~ /^(0|[1-9][0-9]{0,2})$/ || $i > 255) exit 1
    if ($1 == 0 || $1 == 127 || $1 >= 224) exit 1
  }
  END { if (NR != 1) exit 1 }
' || fail 'Expected one IPv4 peer address'

wg show wg0 listen-port >/dev/null
link=$(ip -o link show dev wg0)
printf '%s\n' "$link" | awk -F '[<>]' '
  NF < 3 || $2 ~ /(^|,)UP(,|$)/ { exit 1 }
' || fail 'Bring wg0 down before configuring its firewall'

routes=$(ip -4 -o route show dev "$lab" proto kernel scope link)
subnet=$(printf '%s\n' "$routes" | awk '
  NR == 1 && $1 ~ /^[0-9.]+\/[1-9][0-9]*$/ { print $1; valid = 1 }
  END { if (NR != 1 || !valid) exit 1 }
') || fail 'The lab interface must have one directly connected IPv4 subnet'

# Declaring our chains replaces their contents under --noflush and preserves other rules.
iptables-restore --wait 2 --noflush <<EOF
*filter
:CR_VPN_FORWARD - [0:0]
-A CR_VPN_FORWARD -i wg0 -o $lab -s $peer/32 -d $subnet -j ACCEPT
-A CR_VPN_FORWARD -i $lab -o wg0 -s $subnet -d $peer/32 -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
-A CR_VPN_FORWARD -j DROP
COMMIT
*nat
:CR_VPN_SNAT - [0:0]
-A CR_VPN_SNAT -o $lab -s $peer/32 -d $subnet -j MASQUERADE
COMMIT
EOF

prepend() {
  table=$1
  chain=$2
  shift 2
  if ! iptables -w 2 -t "$table" -C "$chain" "$@" 2>/dev/null; then
    iptables -w 2 -t "$table" -I "$chain" 1 "$@"
  fi
}

prepend filter INPUT -i wg0 -j DROP
prepend filter FORWARD -i wg0 -j CR_VPN_FORWARD
prepend filter FORWARD -o wg0 -j CR_VPN_FORWARD
prepend nat POSTROUTING -j CR_VPN_SNAT
