#!/usr/bin/env bash
# ./scripts/backup.sh               -> create a backup (safe while running)
# ./scripts/backup.sh list          -> list backups
# ./scripts/backup.sh restore FILE  -> restore (stops the backend first)
source "$(dirname "$0")/_common.sh"
cd "$BACKEND"
case "${1:-create}" in
  create) py -m app.cli backup "${2:-manual}" 2>/dev/null | tail -1 ;;
  list) ls -lh "$DATA/backups"/quantforge-*.tar.gz 2>/dev/null || info "no backups yet" ;;
  restore)
    [ -n "${2:-}" ] || fail "usage: backup.sh restore <file>"
    was_running=0; running "$SUPERPID" && was_running=1
    if [ "$was_running" = 1 ]; then "$ROOT/scripts/stop.sh"; fi
    py -m app.cli restore "$2"
    if [ "$was_running" = 1 ]; then "$ROOT/scripts/start.sh"; fi
    ;;
  *) fail "unknown command $1" ;;
esac
