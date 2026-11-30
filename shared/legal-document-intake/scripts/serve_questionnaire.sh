#!/usr/bin/env bash
# Publish a questionnaire page on a temporary Cloudflare link, and take it down again.
#
#   serve_questionnaire.sh start <questionnaire.html>   prints QUESTIONNAIRE_URL=, STATE_DIR=, HTTP_STATUS= (200 = ready), NEXT=
#   serve_questionnaire.sh stop <state-dir>             stops the local server, the tunnel and the link watcher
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
# At 200, start also writes 问卷链接.txt next to the page (link, time, handover message) and, on
# macOS, shows a notification with the link and copies that file to the clipboard
# (QUESTIONNAIRE_NOTIFY=0 turns both off). A watcher then fetches the link every 35 s while the
# tunnel runs, which also keeps the tunnel's single connection in use; status prints what it saw
# (WATCH_LAST_OK=, WATCH_FAIL_COUNT=, WATCH_DEAD=). After 3 failures in a row it notifies and
# stops; it never restarts the tunnel, because a new tunnel is a new link (QUESTIONNAIRE_WATCH=0
# turns it off).
# The NEXT= line tells the agent to report the link before doing anything else: in several sessions
# the agent went straight on to later steps and the operator never got the link.
set -euo pipefail

usage() { sed -n '2,23p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }

WATCH_EVERY=35  # seconds between watcher fetches
WATCH_FAILS=3   # failures in a row before the link counts as dead

# True when the tunnel log shows QUIC failing and http2 is not already in use (LWC-2026-0022).
# The protocol is the one "start" ran with (state/protocol), so "status" needs no variable.
quic_blocked() {
  [ "$(cat "$1/protocol" 2>/dev/null || echo "${TUNNEL_TRANSPORT_PROTOCOL:-}")" != http2 ] || return 1
  grep -qiE 'failed to dial to edge with quic|failed to dial a quic connection|suggested_protocol=http2' "$1/tunnel.log" 2>/dev/null
}

# macOS only: show a notification (title, text) and, given a file, copy it to the clipboard.
# The link went unseen in several sessions (LWC-2026-0019 to 0021, 2026-11-26, 2026-11-27); this
# does not depend on what the agent writes. Failures are ignored.
notify() {
  [ "${QUESTIONNAIRE_NOTIFY:-1}" != 0 ] && [ "$(uname -s)" = Darwin ] || return 0
  osascript -e "display notification \"$2\" with title \"$1\"" >/dev/null 2>&1 || true
  if [ -n "${3:-}" ]; then pbcopy <"$3" >/dev/null 2>&1 || true; fi
}

# Fetch the link every WATCH_EVERY seconds while the tunnel runs and record the result in
# <state>/watch/. On 2026-11-27 a quick tunnel answered 530 about 8 minutes after publishing,
# with both processes alive and cloudflared reporting its one connection ready.
watch_link() {
  wurl=$1 wdir=$2/watch fails=0
  while kill -0 "$(cat "$2/tunnel.pid" 2>/dev/null)" 2>/dev/null; do
    sleep "$WATCH_EVERY"
    wcode=$(curl -s -m 15 -o /dev/null -w '%{http_code}' "$wurl/" || true)
    if [ "$wcode" = 200 ]; then
      fails=0
      date -u +%Y-%m-%dT%H:%M:%SZ >"$wdir/last_ok"
    else
      fails=$((fails + 1))
    fi
    echo "$fails" >"$wdir/fail_count"
    if [ "$fails" -ge "$WATCH_FAILS" ]; then
      echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) $wcode" >"$wdir/dead"
      notify "问卷链接已失效（HTTP $wcode），需要重新发布" "$wurl"
      return 0
    fi
  done
}

# First 200 for this state dir: write 问卷链接.txt next to the page, notify, start the watcher.
# Runs once (from start, or from a later status when the link took longer to come up).
on_ready() {
  url=$1 state=$2
  [ -f "$state/ready" ] && return 0
  date -u +%Y-%m-%dT%H:%M:%SZ >"$state/ready"
  linkfile="$(dirname "$(cat "$state/page")")/问卷链接.txt"
  {
    echo "$url"
    echo "HTTP 200 at $(date '+%Y-%m-%d %H:%M:%S %z')"
    if [ -f "$(cat "$state/handover" 2>/dev/null || true)" ]; then
      echo
      sed "s#<QUESTIONNAIRE_URL>#$url#g" "$(cat "$state/handover")"
    fi
  } >"$linkfile" 2>/dev/null || true
  notify "问卷链接已可访问（交付消息已复制）" "$url" "$linkfile"
  if [ "${QUESTIONNAIRE_WATCH:-1}" != 0 ]; then
    mkdir -p "$state/watch"
    date -u +%Y-%m-%dT%H:%M:%SZ >"$state/watch/last_ok"
    echo 0 >"$state/watch/fail_count"
    nohup bash "$0" watch "$state" "$url" >/dev/null 2>&1 &
    echo $! >"$state/watch.pid"
  fi
}

# Print QUESTIONNAIRE_URL=, STATE_DIR=, HTTP_STATUS=, the watcher lines, the handover message at 200, and NEXT=.
report() {
  url=$1 state=$2 code=$3
  echo "QUESTIONNAIRE_URL=$url"
  echo "STATE_DIR=$state"
  echo "HTTP_STATUS=$code"
  linkfile="$(dirname "$(cat "$state/page" 2>/dev/null || echo .)")/问卷链接.txt"
  if [ "$code" = 200 ] && [ -f "$linkfile" ]; then echo "LINK_FILE=$linkfile"; fi
  if [ -d "$state/watch" ]; then
    echo "WATCH_LAST_OK=$(cat "$state/watch/last_ok" 2>/dev/null || echo never)"
    echo "WATCH_FAIL_COUNT=$(cat "$state/watch/fail_count" 2>/dev/null || echo 0)"
    if [ -f "$state/watch/dead" ]; then echo "WATCH_DEAD=$(cat "$state/watch/dead")"; fi
  fi
  handover=$(cat "$state/handover" 2>/dev/null || true)
  if [ "$code" = 200 ] && [ -f "$handover" ]; then
    echo "----- HANDOVER MESSAGE -----"
    sed "s#<QUESTIONNAIRE_URL>#$url#g" "$handover"
    echo "----- END -----"
    echo "NEXT=Before any other tool call, send the handover message above to the operator verbatim as reply text, a text block whose first line is the link. A progress update between tool calls is not a reply: the operator sees only a short summary of it, without the link. You may add one line on what you will do while waiting. Then carry on with work that does not depend on the answers. Repeat the link in the final message of the turn."
  elif [ "$code" = 200 ]; then
    echo "NEXT=Before any other tool call, reply to the operator in a text block whose first line is QUESTIONNAIRE_URL, then one line saying the questionnaire is published; a progress update is not a reply. You may then carry on with work that does not depend on the answers. Repeat the link in the final message of the turn."
  elif [ -f "$state/watch/dead" ]; then
    echo "NEXT=The watcher found the link dead ($(cat "$state/watch/dead")); it will not come back. Run: $0 stop $state; then TUNNEL_TRANSPORT_PROTOCOL=http2 $0 start $(cat "$state/page" 2>/dev/null || echo '<questionnaire.html>') (the link will change), and send the new link to the operator as reply text, first line the link, saying the old one no longer works."
  elif [ "$code" = 000 ] && [ -s "$state/watch/last_ok" ]; then
    echo "NEXT=000 usually means this check ran inside the sandbox; the watcher, which runs outside it, last saw 200 at $(cat "$state/watch/last_ok"). Run status outside the sandbox before telling anyone the link is down."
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
  if [ "$code" = 200 ]; then
    on_ready "$url" "$state"
  else
    echo "link not reachable yet; run: $0 status $state (send it only after it shows 200)" >&2
  fi
  report "$url" "$state" "$code"
  ;;
watch)
  # Internal: started by "start" in the background.
  [ -d "${2:-}" ] && [ -n "${3:-}" ] || usage
  watch_link "$3" "$2"
  ;;
stop)
  state=${2:-}
  [ -d "$state" ] || { echo "no such state dir: $state" >&2; exit 2; }
  for f in watch.pid tunnel.pid http.pid; do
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
  if [ "$code" = 200 ]; then on_ready "$url" "$state"; fi
  report "$url" "$state" "$code"
  ;;
*)
  usage
  ;;
esac
