#!/usr/bin/env bash
source "$(dirname "$0")/_common.sh"
touch "$DATA/stop.flag"
if running "$PIDFILE"; then kill "$(cat "$PIDFILE")" 2>/dev/null || true; fi
for _ in $(seq 1 15); do running "$PIDFILE" || break; sleep 1; done
if running "$PIDFILE"; then kill -9 "$(cat "$PIDFILE")" 2>/dev/null || true; fi
if running "$SUPERPID"; then kill "$(cat "$SUPERPID")" 2>/dev/null || true; fi
rm -f "$PIDFILE" "$SUPERPID" "$DATA/stop.flag"
if is_termux; then termux-wake-unlock 2>/dev/null || true; fi
info "Backend stopped"
