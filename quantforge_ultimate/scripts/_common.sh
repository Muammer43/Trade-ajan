#!/usr/bin/env bash
# Shared helpers for QUANTFORGE ULTIMATE AI scripts.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND="$ROOT/backend"
VENV="$BACKEND/.venv"
DATA="$ROOT/data"
LOGS="$ROOT/logs"
PIDFILE="$DATA/backend.pid"
SUPERPID="$DATA/supervisor.pid"
mkdir -p "$DATA" "$LOGS"
chmod 700 "$DATA" 2>/dev/null || true
is_termux() { [ -n "${PREFIX:-}" ] && [[ "$PREFIX" == *com.termux* ]]; }
py() { "$VENV/bin/python" "$@"; }
port() { grep -E '^QF_PORT=' "$BACKEND/.env" 2>/dev/null | cut -d= -f2 | grep -E '^[0-9]+$' || echo 8765; }
running() { [ -f "$1" ] && kill -0 "$(cat "$1")" 2>/dev/null; }
info() { printf '\033[1;36m[QF]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[QF]\033[0m %s\n' "$*"; }
fail() { printf '\033[1;31m[QF]\033[0m %s\n' "$*"; exit 1; }
