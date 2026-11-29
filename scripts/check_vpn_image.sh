#!/usr/bin/env bash
# Check image networking only in a disposable Docker namespace.
set -euo pipefail

image=${1:-cyberrange/vpn:latest}
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
container=

cleanup() {
  if [[ -n "$container" ]]; then
    docker rm -f "$container" >/dev/null
  fi
}
trap cleanup EXIT

options=(
  --network none --cap-drop ALL
  --security-opt no-new-privileges
  --security-opt "seccomp=$root/deploy/security/seccomp/node.json"
  --read-only --tmpfs '/run:rw,nosuid,nodev,noexec,size=1m'
  --sysctl net.ipv4.ip_forward=0
  --memory 32m --memory-swap 32m --pids-limit 32
)

docker run --rm "${options[@]}" "$image" sh -eu -c '
  if error=$(ip link add wgcheck0 type wireguard 2>&1); then
    echo "WireGuard link unexpectedly created without NET_ADMIN" >&2
    exit 1
  fi
  printf "%s\n" "$error" | grep -Fq "Operation not permitted"
'
printf '%s\n' 'PASS: without NET_ADMIN, creating a WireGuard link is denied'

container=$(docker run -d --init "${options[@]}" --cap-add NET_ADMIN "$image")
link="wgck${container:0:8}"
inspect='{{.HostConfig.NetworkMode}} {{.HostConfig.ReadonlyRootfs}} {{.HostConfig.Privileged}} {{.HostConfig.CapDrop}} {{len .HostConfig.PortBindings}} {{len .Config.ExposedPorts}}'
test "$(docker inspect --format "$inspect" "$container")" = 'none true false [ALL] 0 0'
test -z "$(docker inspect --format '{{range .Mounts}}{{if eq .Type "bind"}}bind{{end}}{{end}}' "$container")"

docker exec -i "$container" sh -eu -s -- "$link" <<'CONTAINER'
link=$1
test "$(ip -o link show | awk -F ': ' '{print $2}')" = lo
test -z "$(ip route show default)"
test "$(cat /proc/sys/net/ipv4/ip_forward)" = 0
grep -Eq '^CapEff:[[:space:]]+0000000000001000$' /proc/self/status
grep -Eq '^CapBnd:[[:space:]]+0000000000001000$' /proc/self/status
grep -Eq '^NoNewPrivs:[[:space:]]+1$' /proc/self/status
grep -Eq '^Seccomp:[[:space:]]+2$' /proc/self/status
if touch /.vpn-smoke-write 2>/dev/null; then
  echo "VPN rootfs unexpectedly writable" >&2
  exit 1
fi

umask 077
key=/run/vpn-smoke.key
trap 'rm -f "$key"' EXIT
wg genkey > "$key"
ip link add "$link" type wireguard
wg set "$link" private-key "$key" listen-port 0
ip address add 192.0.2.1/32 dev "$link"
ip link set "$link" up
test "$(wg show "$link" listen-port)" -gt 0
ip -o -4 address show dev "$link" | grep -Fq '192.0.2.1/32'

# Private unreferenced chains only. No forwarding or NAT path is activated.
for table in filter nat; do
  iptables -w 2 -t "$table" -N CR_VPN_SMOKE
  iptables -w 2 -t "$table" -A CR_VPN_SMOKE -j RETURN
  iptables -w 2 -t "$table" -C CR_VPN_SMOKE -j RETURN
done

# Exercise the image command before any tunnel traffic can flow.
ip link add wg0 type wireguard
ip link add lab0 type veth peer name fixture0
ip address add 192.0.2.1/24 dev lab0
ip link set lab0 up
if configure-vpn-firewall lab0 192.0.2.999; then
  echo 'Invalid peer unexpectedly accepted' >&2
  exit 1
fi
if iptables -S CR_VPN_FORWARD 2>/dev/null; then
  echo 'Invalid peer changed the filter table' >&2
  exit 1
fi
configure-vpn-firewall lab0 198.51.100.2
configure-vpn-firewall lab0 198.51.100.3
iptables -C INPUT -i wg0 -j DROP
iptables -C FORWARD -i wg0 -j CR_VPN_FORWARD
iptables -C FORWARD -o wg0 -j CR_VPN_FORWARD
iptables -C CR_VPN_FORWARD -i wg0 -o lab0 -s 198.51.100.3/32 -d 192.0.2.0/24 -j ACCEPT
iptables -C CR_VPN_FORWARD -j DROP
iptables -t nat -C CR_VPN_SNAT -o lab0 -s 198.51.100.3/32 -d 192.0.2.0/24 -j MASQUERADE
test "$(iptables -S FORWARD | grep -c 'CR_VPN_FORWARD')" = 2
test "$(iptables -S CR_VPN_FORWARD | grep -c '^-A')" = 3
test "$(iptables -t nat -S POSTROUTING | grep -c 'CR_VPN_SNAT')" = 1
test "$(iptables -t nat -S CR_VPN_SNAT | grep -c '^-A')" = 1
iptables -t nat -C CR_VPN_SMOKE -j RETURN
iptables -C CR_VPN_SMOKE -j RETURN
ip link set wg0 up
if configure-vpn-firewall lab0 198.51.100.4; then
  echo 'Firewall unexpectedly accepted a live wg0' >&2
  exit 1
fi
iptables -C CR_VPN_FORWARD -i wg0 -o lab0 -s 198.51.100.3/32 -d 192.0.2.0/24 -j ACCEPT
test "$(cat /proc/sys/net/ipv4/ip_forward)" = 0
CONTAINER

docker exec "$container" test ! -e /run/vpn-smoke.key
if ip link show dev "$link" >/dev/null 2>&1; then
  echo "VPN test link is visible in the host namespace" >&2
  exit 1
fi
printf '%s\n' 'PASS: read-only isolated node configures WireGuard and private filter/NAT chains with NET_ADMIN only'
printf '%s\n' 'PASS: VPN firewall replaces peer policy without duplicating rules'

docker stop -t 5 "$container" >/dev/null
docker rm "$container" >/dev/null
if docker container inspect "$container" >/dev/null 2>&1; then
  echo "VPN test container was not removed" >&2
  exit 1
fi
container=
printf '%s\n' 'PASS: test container and its namespace removed'
