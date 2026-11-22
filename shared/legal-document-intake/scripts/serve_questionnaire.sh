#!/usr/bin/env bash
# Publish a questionnaire page on a temporary Cloudflare link, and take it down again.
#
#   serve_questionnaire.sh start <questionnaire.html>   prints QUESTIONNAIRE_URL=, STATE_DIR=, HTTP_STATUS= (200 = ready), NEXT=
#   serve_questionnaire.sh stop <state-dir>             stops the local server and the tunnel
#   serve_questionnaire.sh status <state-dir>           prints "<url> <code>", then the same lines as start
#
# Only a copy of the page is served, from its own empty directory, on 127.0.0.1. The link is a
# Cloudflare quick tunnel (no account): it works while the two processes run and is gone after stop.
# Needs python3, curl and cloudflared (macOS: brew install cloudflared).
# If the host kills background processes when a command returns, run "start" with the host's
# background option and keep it running until the answers are back.
# At 200, the handover message that questionnaire_html.py wrote next to the page
# (<name>.handover.txt) is printed with the link filled in, to be sent to the operator verbatim.
# If QUIC is blocked the link stays at 530; when the tunnel log shows it, NEXT= says to restart
# with TUNNEL_TRANSPORT_PROTOCOL=http2.
# The NEXT= line tells the agent to report the link before doing anything else: in several sessions
# the agent went straight on to later steps and the operator never got the link.
set -euo pipefail

usage() { sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }

# True when the tunnel log shows QUIC failing and http2 is not already in use (LWC-2026-0022).
# The protocol is the one "start" ran with (state/protocol), so "status" needs no variable.
quic_blocked() {
  [ "$(cat "$1/protocol" 2>/dev/null || echo "${TUNNEL_TRANSPORT_PROTOCOL:-}")" != http2 ] || return 1
  grep -qiE 'failed to dial to edge with quic|failed to dial a quic connection|suggested_protocol=http2' "$1/tunnel.log" 2>/dev/null
}

# Print QUESTIONNAIRE_URL=, STATE_DIR=, HTTP_STATUS=, the handover message at 200, and NEXT=.
report() {
  url=$1 state=$2 code=$3
  echo "QUESTIONNAIRE_URL=$url"
  echo "STATE_DIR=$state"
  echo "HTTP_STATUS=$code"
  handover=$(cat "$state/handover" 2>/dev/null || true)
  if [ "$code" = 200 ] && [ -f "$handover" ]; then
    echo "----- HANDOVER MESSAGE -----"
    sed "s#<QUESTIONNAIRE_URL>#$url#g" "$handover"
    echo "----- END -----"
    echo "NEXT=Before any other tool call, send the handover message above to the operator verbatim, as reply text (not only in thinking or tool output); you may add one line on what you will do while waiting. Then carry on with work that does not depend on the answers. Repeat the link in the final message of the turn."
  elif [ "$code" = 200 ]; then
    echo "NEXT=Before any other tool call, reply to the operator: say the questionnaire is published and give QUESTIONNAIRE_URL on its own line. You may then carry on with work that does not depend on the answers. Repeat the link in the final message of the turn."
  elif quic_blocked "$state"; then
    echo "NEXT=The tunnel log shows QUIC failing. Run: $0 stop $state; then TUNNEL_TRANSPORT_PROTOCOL=http2 $0 start $(cat "$state/page" 2>/dev/null || echo '<questionnaire.html>') (the link will change), and send the new link once it shows 200."
  else
    echo "NEXT=Run: $0 status $state until it shows 200, then reply to the operator with the link before any other step."
  fi
}

cmd=${1:-}
case "$cmd" in
start)
  page=${2:-}
  [ -f "$page" ] || { echo "no such file: $page" >&2; exit 2; }
  command -v cloudflared >/dev/null || {
    echo "cloudflared is not installed (macOS: brew install cloudflared); send the HTML file itself instead" >&2
    exit 3
  }
  tmp=${TMPDIR:-/tmp}
  state=$(mktemp -d "${tmp%/}/questionnaire.XXXXXX")
  mkdir "$state/site"
  cp "$page" "$state/site/index.html"
  (cd "$(dirname "$page")" && echo "$PWD/$(basename "$page")") >"$state/page"
  echo "${TUNNEL_TRANSPORT_PROTOCOL:-}" >"$state/protocol"
  draft="${page%.htm*}.handover.txt"
  [ -f "$draft" ] && (cd "$(dirname "$draft")" && echo "$PWD/$(basename "$draft")") >"$state/handover"
  port=$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1]); s.close()')
  nohup python3 -m http.server "$port" --bind 127.0.0.1 --directory "$state/site" >"$state/http.log" 2>&1 &
  echo $! >"$state/http.pid"
  nohup cloudflared tunnel --no-autoupdate --url "http://127.0.0.1:$port" >"$state/tunnel.log" 2>&1 &
  echo $! >"$state/tunnel.pid"
  url=""
  for _ in $(seq 1 60); do
    url=$(grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' "$state/tunnel.log" | head -1 || true)
    [ -n "$url" ] && break
    sleep 0.5
  done
  if [ -z "$url" ]; then
    echo "tunnel did not start; see $state/tunnel.log" >&2
    "$0" stop "$state" >/dev/null
    exit 4
  fi
  # A new trycloudflare hostname can take a minute or two to resolve. If QUIC is still failing
  # after about half a minute, stop waiting: the link will not come up without http2.
  code=000
  for i in $(seq 1 40); do
    code=$(curl -s -m 10 -o /dev/null -w '%{http_code}' "$url/" || true)
    [ "$code" = 200 ] && break
    [ "$i" -ge 10 ] && quic_blocked "$state" && break
    sleep 3
  done
  [ "$code" = 200 ] || echo "link not reachable yet; run: $0 status $state (send it only after it shows 200)" >&2
  report "$url" "$state" "$code"
  ;;
stop)
  state=${2:-}
  [ -d "$state" ] || { echo "no such state dir: $state" >&2; exit 2; }
  for f in tunnel.pid http.pid; do
    if [ -f "$state/$f" ]; then
      kill "$(cat "$state/$f")" 2>/dev/null || true
      rm -f "$state/$f"
    fi
  done
  echo "stopped"
  ;;
status)
  state=${2:-}
  url=$(grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' "$state/tunnel.log" 2>/dev/null | head -1 || true)
  [ -n "$url" ] || { echo "no tunnel recorded in $state" >&2; exit 2; }
  code=$(curl -s -m 10 -o /dev/null -w '%{http_code}' "$url/" || true)
  echo "$url $code"
  report "$url" "$state" "$code"
  ;;
*)
  usage
  ;;
esac
