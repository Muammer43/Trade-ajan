#!/usr/bin/env bash
# Store the Twelve Data API key encrypted: echo KEY | ./scripts/set-key.sh
source "$(dirname "$0")/_common.sh"
cd "$BACKEND" && py -m app.cli set-key
