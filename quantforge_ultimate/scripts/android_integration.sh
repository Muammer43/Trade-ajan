#!/usr/bin/env bash
# Runs the Android data layer (Robolectric JVM test) against a REAL local backend.
# Requires: backend running (./scripts/start.sh), Android SDK (ANDROID_HOME).
source "$(dirname "$0")/_common.sh"
CODE="$(cd "$BACKEND" && py -m app.cli pair 2>/dev/null | awk '/Pairing code/ {print $3}')"
[ -n "$CODE" ] || fail "could not create a pairing code"
cd "$ROOT/android/QuantForge"
./gradlew --no-daemon :app:testDebugUnitTest --tests '*RealBackendIntegrationTest*' \
  -Pqf.it.baseUrl="http://127.0.0.1:$(port)" -Pqf.it.pairCode="$CODE"
