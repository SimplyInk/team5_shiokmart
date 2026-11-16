#!/usr/bin/env bash
# Start the chatbot page on the port set in .env (macOS or Linux). No arguments.
# NOTE: not yet tested on macOS. Tested status: Windows only.
# Usage: bash scripts/ui/start-chatbot.sh
# Needs: conda on PATH, the "shiokmart" conda env, a .env file in the repo root, and lsof.
# Logs go to outputs/ui-chatbot.log.

set -euo pipefail

APP='chatbot'
KEY='CHATBOT_UI_PORT'
DEFAULT_PORT=8501
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"

PORT="$DEFAULT_PORT"
if [ -f "$ROOT/.env" ]; then
  value="$(grep -E "^[[:space:]]*${KEY}[[:space:]]*=" "$ROOT/.env" | tail -n 1 | cut -d= -f2- | tr -d '[:space:]\r' || true)"
  [ -n "$value" ] && PORT="$value"
fi

listeners() { lsof -nP -iTCP:"$PORT" -sTCP:LISTEN -t 2>/dev/null || true; }

if [ -n "$(listeners)" ]; then
  echo "$APP is already running on http://127.0.0.1:$PORT"
  exit 0
fi

mkdir -p "$ROOT/outputs"
LOG="$ROOT/outputs/ui-$APP.log"
cd "$ROOT"
nohup conda run -n shiokmart python scripts/run_ui.py "$APP" > "$LOG" 2>&1 &

for _ in $(seq 1 60); do
  sleep 1
  if [ -n "$(listeners)" ]; then
    echo "$APP started: http://127.0.0.1:$PORT"
    echo "logs: $LOG"
    exit 0
  fi
done

echo "$APP did not start within 60 seconds. Check $LOG" >&2
exit 1
