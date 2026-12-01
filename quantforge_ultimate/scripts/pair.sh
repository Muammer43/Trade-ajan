#!/usr/bin/env bash
# Print a one-time pairing code (valid 10 minutes) for the Android app.
source "$(dirname "$0")/_common.sh"
cd "$BACKEND" && py -m app.cli pair 2>/dev/null | grep "Pairing code"
