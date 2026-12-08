#!/usr/bin/env bash
# Smoke test the desktop image on the Ubuntu development VM.
set -euo pipefail
umask 077

image=${1:-cyberrange/desktop:latest}
workdir=$(mktemp -d)
name="mcr-desktop-test-${workdir##*.}"
started=0
missing_started=0
cleanup() {
  if (( started )); then
    docker rm -f "$name" >/dev/null
  fi
  if (( missing_started )); then
    docker rm -f "$name-missing" >/dev/null
  fi
  rm -f -- "$workdir/password"
  rmdir -- "$workdir"
}
trap cleanup EXIT

docker run -d --name "$name-missing" --network none "$image" >/dev/null
missing_started=1
test "$(timeout 8s docker wait "$name-missing")" = 1
docker logs "$name-missing" 2>&1 | grep -Fq 'desktop: missing readable VNC password file'
printf '%s\n' 'PASS: credential file is mandatory'
openssl rand -hex 4 > "$workdir/password"
# Only this file is mounted into the disposable student-owned container.
chmod 0444 "$workdir/password"
docker run -d --init --network none --cap-drop ALL --security-opt no-new-privileges \
  --memory 384m --name "$name" \
  --mount "type=bind,src=$workdir/password,dst=/run/secrets/desktop_vnc_password,readonly" \
  "$image" >/dev/null
started=1

for ((attempt=0; attempt<60; attempt++)); do
  if docker exec "$name" sh -c 'xdpyinfo >/dev/null && ss -H -ltn "sport = :5900" | grep -q LISTEN'; then
    break
  fi
  sleep 0.25
done

test "$(docker exec "$name" id -u)" = 1000
test "$(docker inspect --format '{{.HostConfig.NetworkMode}}' "$name")" = none
docker exec "$name" bash -ec '
    xdpyinfo >/dev/null
    ss -H -ltn "sport = :5900" | awk '"'"'
        $4 !~ /^(127\.0\.0\.1|\[::1\]):5900$/ { bad = 1 }
        END { if (!NR || bad) exit 1 }
    '"'"'
    exec 3<>/dev/tcp/127.0.0.1/5900
    IFS= read -r -t 3 greeting <&3
    [[ "$greeting" == "RFB 003.008" ]]
    printf "RFB 003.008\n" >&3
    IFS= read -r -t 3 -N 2 security_types <&3
    [[ "$security_types" == $'"'"'\x01\x02'"'"' ]]
'
printf '%s\n' 'PASS: UID 1000, network none, local X11, loopback RFB requires VNC authentication'
docker stop -t 8 "$name" >/dev/null
test "$(docker inspect --format '{{.State.ExitCode}}' "$name")" = 0
printf '%s\n' 'PASS: desktop shuts down cleanly on SIGTERM'
