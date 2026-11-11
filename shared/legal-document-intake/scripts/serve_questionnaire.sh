#!/usr/bin/env bash
# Publish a questionnaire page on a temporary Cloudflare link, and take it down again.
#
#   serve_questionnaire.sh start <questionnaire.html>   prints QUESTIONNAIRE_URL=, STATE_DIR=, HTTP_STATUS= (200 = ready), NEXT=
#   serve_questionnaire.sh stop <state-dir>             stops the local server and the tunnel
#   serve_questionnaire.sh status <state-dir>           prints whether the link still answers
#
# Only a copy of the page is served, from its own empty directory, on 127.0.0.1. The link is a
# Cloudflare quick tunnel (no account): it works while the two processes run and is gone after stop.
# Needs python3, curl and cloudflared (macOS: brew install cloudflared).
# If the host kills background processes when a command returns, run "start" with the host's
# background option and keep it running until the answers are back.
# The NEXT= line tells the agent to report the link before doing anything else: in several sessions
# the agent went straight on to later steps and the operator never got the link.
set -euo pipefail

usage() { sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }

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
  # A new trycloudflare hostname can take a minute or two to resolve.
  code=000
  for _ in $(seq 1 40); do
    code=$(curl -s -m 10 -o /dev/null -w '%{http_code}' "$url/" || true)
    [ "$code" = 200 ] && break
    sleep 3
  done
  [ "$code" = 200 ] || echo "link not reachable yet; run: $0 status $state (send it only after it shows 200)" >&2
  echo "QUESTIONNAIRE_URL=$url"
  echo "STATE_DIR=$state"
  echo "HTTP_STATUS=$code"
  if [ "$code" = 200 ]; then
    echo "NEXT=Before any other tool call, reply to the operator: say the questionnaire is published and give QUESTIONNAIRE_URL on its own line. You may then carry on with work that does not depend on the answers. Repeat the link in the final message of the turn."
  else
    echo "NEXT=Run: $0 status $state until it shows 200, then reply to the operator with the link before any other step."
  fi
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
  echo "$url $(curl -s -m 10 -o /dev/null -w '%{http_code}' "$url/" || true)"
  ;;
*)
  usage
  ;;
esac
