#!/usr/bin/env bash
# Restart loop with exponential back-off. Stopped by ./scripts/stop.sh.
source "$(dirname "$0")/_common.sh"
cd "$BACKEND"
PORT="$(port)"
delay=2
while true; do
  start_ts=$(date +%s)
  "$VENV/bin/python" -m uvicorn app.main:app --host 127.0.0.1 --port "$PORT" --workers 1 \
     --log-level warning >> "$LOGS/server.out" 2>&1 &
  echo $! > "$PIDFILE"
  wait "$(cat "$PIDFILE")" || true
  [ -f "$DATA/stop.flag" ] && { rm -f "$DATA/stop.flag" "$PIDFILE"; exit 0; }
  ran=$(( $(date +%s) - start_ts ))
  [ "$ran" -gt 60 ] && delay=2
  echo "$(date -u +%FT%TZ) backend exited after ${ran}s; restarting in ${delay}s"
  sleep "$delay"
  delay=$(( delay < 60 ? delay * 2 : 60 ))
done
