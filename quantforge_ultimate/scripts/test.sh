#!/usr/bin/env bash
# Run the backend test suite (offline; no network needed).
source "$(dirname "$0")/_common.sh"
py -m pip install -q pytest==8.3.4
cd "$BACKEND" && QF_SCHEDULER_ENABLED=false py -m pytest -q "$@"
