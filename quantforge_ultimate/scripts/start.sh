#!/usr/bin/env bash
# Start the backend under a small supervisor that restarts it if it crashes.
source "$(dirname "$0")/_common.sh"
[ -x "$VENV/bin/python" ] || fail "Not installed. Run ./scripts/install.sh first."
if running "$SUPERPID"; then info "Already running (supervisor $(cat "$SUPERPID"))"; exit 0; fi
if is_termux; then termux-wake-lock 2>/dev/null || warn "termux-wake-lock unavailable (install Termux:API)"; fi
# rotate the raw server output (the app log rotates itself)
if [ -f "$LOGS/server.out" ] && [ "$(wc -c < "$LOGS/server.out")" -gt 5000000 ]; then
  mv -f "$LOGS/server.out" "$LOGS/server.out.1"
fi
nohup "$ROOT/scripts/supervise.sh" >> "$LOGS/supervisor.log" 2>&1 &
echo $! > "$SUPERPID"
PORT="$(port)"
for _ in $(seq 1 40); do
  if curl -fsS "http://127.0.0.1:$PORT/health" >/dev/null 2>&1; then
    info "Backend up on http://127.0.0.1:$PORT (paper trading only)"; exit 0
  fi
  sleep 1
done
warn "Backend did not answer within 40 s; see $LOGS/server.out"; exit 1
