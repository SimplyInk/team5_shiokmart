#!/usr/bin/env bash
# Stop the review page (macOS or Linux). No arguments.
# NOTE: not yet tested on macOS. Tested status: Windows only.
# Usage: bash scripts/ui/stop-review.sh
# Stops whatever listens on the page's port (from .env). It does not touch MySQL.

set -euo pipefail

APP='review'
KEY='REVIEW_UI_PORT'
DEFAULT_PORT=8502
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"

PORT="$DEFAULT_PORT"
if [ -f "$ROOT/.env" ]; then
  value="$(grep -E "^[[:space:]]*${KEY}[[:space:]]*=" "$ROOT/.env" | tail -n 1 | cut -d= -f2- | tr -d '[:space:]\r' || true)"
  [ -n "$value" ] && PORT="$value"
fi

PIDS="$(lsof -nP -iTCP:"$PORT" -sTCP:LISTEN -t 2>/dev/null || true)"
if [ -z "$PIDS" ]; then
  echo "$APP is not running on port $PORT."
  exit 0
fi
for pid in $PIDS; do
  kill "$pid" 2>/dev/null || true
  echo "stopped $APP (process $pid, port $PORT)"
done
