#!/bin/bash
# T1046 Network Service Discovery.  --target <ip|cidr> --mode syn|service|ping
source "$(dirname "$0")/_lib.sh"; parse_args "$@"; require ARG_target
case "${ARG_mode:-syn}" in
  syn)     opts="-sS -T4 --top-ports 200" ;;
  service) opts="-sS -sV -T4 --top-ports 100" ;;
  ping)    opts="-sn" ;;
  *) echo "mode không hỗ trợ"; exit 2 ;;
esac
log "nmap $opts $ARG_target"
# shellcheck disable=SC2086
exec nmap $opts -oG - "$ARG_target"
