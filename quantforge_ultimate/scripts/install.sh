#!/usr/bin/env bash
# Install QUANTFORGE ULTIMATE AI backend (Termux on Android, or Linux/macOS).
source "$(dirname "$0")/_common.sh"
info "Installing into $ROOT"
if is_termux; then
  info "Termux detected – installing system packages (prebuilt numpy/cryptography, rust for pydantic-core)"
  pkg update -y
  pkg install -y python python-numpy python-cryptography rust binutils clang make libffi openssl sqlite termux-api || \
    pkg install -y python python-numpy python-cryptography rust binutils clang make libffi openssl sqlite
  python -m venv --system-site-packages "$VENV"
  REQ="$BACKEND/requirements-termux.txt"
  export CARGO_BUILD_TARGET="$(rustc -vV 2>/dev/null | sed -n 's/host: //p')" || true
  export ANDROID_API_LEVEL="${ANDROID_API_LEVEL:-24}"
else
  command -v python3 >/dev/null || fail "python3 not found"
  python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' || fail "Python 3.11+ required"
  python3 -m venv "$VENV"
  REQ="$BACKEND/requirements.txt"
fi
py -m pip install --upgrade pip wheel
info "Installing Python dependencies ($REQ) – on a phone pydantic-core may take 10-20 minutes to compile"
py -m pip install -r "$REQ"
if [ "${QF_INSTALL_OPTIONAL:-0}" = "1" ]; then
  info "Installing optional packages (scipy/optuna/ccxt)"
  if is_termux; then pkg install -y python-scipy || warn "python-scipy unavailable; skipped"; fi
  py -m pip install optuna==4.1.0 ccxt==4.5.64 || warn "optional packages failed; core features still work"
fi
if [ ! -f "$BACKEND/.env" ]; then
  cp "$BACKEND/.env.example" "$BACKEND/.env"
  ADMIN="$(py -c 'import secrets;print(secrets.token_urlsafe(24))')"
  sed -i.bak "s|^QF_ADMIN_KEY=.*|QF_ADMIN_KEY=$ADMIN|" "$BACKEND/.env" && rm -f "$BACKEND/.env.bak"
  chmod 600 "$BACKEND/.env"
  info "Created backend/.env (admin key generated; keep it private)"
fi
info "Creating / upgrading database"
(cd "$BACKEND" && py -m app.cli migrate)
info "Running health check"
(cd "$BACKEND" && py -m app.cli healthcheck) || warn "health check reported a problem"
if is_termux; then
  mkdir -p "$HOME/.termux/boot"
  cat > "$HOME/.termux/boot/quantforge.sh" <<BOOT
#!/data/data/com.termux/files/usr/bin/sh
termux-wake-lock 2>/dev/null
"$ROOT/scripts/start.sh"
BOOT
  chmod +x "$HOME/.termux/boot/quantforge.sh"
  info "Boot script installed (requires the Termux:Boot app to auto-start after reboot)"
  warn "Disable battery optimisation for Termux (Android Settings → Apps → Termux → Battery → Unrestricted)."
fi
cat <<MSG

Installation finished.
  1) Optional: add your Twelve Data key:  echo YOUR_KEY | ./scripts/set-key.sh
  2) Start the backend:                   ./scripts/start.sh
  3) Pair the Android app:                ./scripts/pair.sh   (type the code into the app)
MSG
