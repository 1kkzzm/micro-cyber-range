#!/bin/sh
# Run with sh against the built VM image.
set -eu

output=$(docker run --rm -t --network none --entrypoint sh "${1:-cyberrange/vm:latest}" -eu -c "$(cat <<'CONTAINER'
mkdir -p /run/vm
# Delay creation to exercise opening Shell before QEMU binds its socket.
(
    sleep 0.5
    printf 'serial-delayed-ok\n' | timeout 5 socat -u STDIN UNIX-LISTEN:/run/vm/serial.sock
) &
listener=$!
timeout --foreground -k 1 8 vm-console
wait "$listener"
test ! -S /run/vm/serial.sock
if timeout --foreground -k 1 12 vm-console; then
    exit 1
fi
CONTAINER
)")
printf '%s\n' "$output" | grep -Fq 'Đang chờ'
printf '%s\n' "$output" | grep -Fq 'serial-delayed-ok'
printf '%s\n' "$output" | grep -Fq 'sau 10 giây'
echo "Serial console accepted a delayed socket and timed out when absent."
