#!/usr/bin/env bash
source "$(dirname "$0")/_common.sh"
PORT="$(port)"
if curl -fsS "http://127.0.0.1:$PORT/health"; then echo; info "API: OK"; else warn "API: not responding"; fi
if running "$SUPERPID"; then info "Supervisor: running"; else warn "Supervisor: not running"; fi
cd "$BACKEND" && py -m app.cli healthcheck 2>/dev/null
