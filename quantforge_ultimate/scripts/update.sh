#!/usr/bin/env bash
# Update code (git pull), dependencies and database schema. Data is preserved; a backup is taken first.
source "$(dirname "$0")/_common.sh"
was_running=0; running "$SUPERPID" && was_running=1
info "Backing up before update"
(cd "$BACKEND" && py -m app.cli backup pre-update >/dev/null 2>&1) || warn "backup failed (continuing)"
if [ "$was_running" = 1 ]; then "$ROOT/scripts/stop.sh"; fi
if git -C "$ROOT" rev-parse >/dev/null 2>&1; then git -C "$ROOT" pull --ff-only || warn "git pull failed"; fi
if is_termux; then REQ="$BACKEND/requirements-termux.txt"; else REQ="$BACKEND/requirements.txt"; fi
py -m pip install -r "$REQ"
(cd "$BACKEND" && py -m app.cli migrate)
if [ "$was_running" = 1 ]; then "$ROOT/scripts/start.sh"; fi
info "Update complete (version $(cat "$ROOT/VERSION"))"
