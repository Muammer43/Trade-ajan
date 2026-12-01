"""Local API security.

Threat model (same device): the backend listens on 127.0.0.1 only, so other
devices cannot reach it. Other *apps on the same phone* can reach localhost,
therefore every endpoint except /health and /version requires a bearer token.
A token is obtained by pairing: the user runs ``./scripts/pair.sh`` in Termux
(which only the user can do), gets a short-lived one-time code and types it
into the Android app. Only the SHA-256 hash of tokens is stored.

Sensitive settings (API keys) are encrypted at rest with Fernet using a key
file (``data/secret.key``, mode 0600) that never leaves the device and is not
in Git.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import threading
import time
from collections import defaultdict, deque
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, Header, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import AuthError, ForbiddenError, RateLimited
from app.database.session import get_db
from app.models.entities import ApiToken, SettingKV

PAIRING_TTL_SECONDS = 600
_PAIR_KEY = "pairing_code_hash"
_PAIR_EXP = "pairing_code_expires"

# ---------------------------------------------------------------- encryption
_fernet: Fernet | None = None
_fernet_lock = threading.Lock()


def _key_path() -> Path:
    return get_settings().data_dir / "secret.key"


def get_fernet() -> Fernet:
    global _fernet
    with _fernet_lock:
        if _fernet is None:
            path = _key_path()
            if not path.exists():
                path.write_bytes(Fernet.generate_key())
                os.chmod(path, 0o600)
            _fernet = Fernet(path.read_bytes().strip())
        return _fernet


def reset_crypto_cache() -> None:
    global _fernet
    _fernet = None


def encrypt(value: str) -> str:
    return get_fernet().encrypt(value.encode()).decode()


def decrypt(value: str) -> str | None:
    try:
        return get_fernet().decrypt(value.encode()).decode()
    except InvalidToken:
        return None


# ---------------------------------------------------------------- settings kv
def set_setting(db: Session, key: str, value: str, *, secret: bool = False) -> None:
    row = db.get(SettingKV, key)
    stored = encrypt(value) if secret else value
    if row is None:
        db.add(SettingKV(key=key, value=stored, encrypted=secret, updated_at=time.time()))
    else:
        row.value, row.encrypted, row.updated_at = stored, secret, time.time()
    db.flush()


def get_setting(db: Session, key: str, default: str | None = None) -> str | None:
    row = db.get(SettingKV, key)
    if row is None:
        return default
    return decrypt(row.value) if row.encrypted else row.value


def delete_setting(db: Session, key: str) -> None:
    row = db.get(SettingKV, key)
    if row is not None:
        db.delete(row)
        db.flush()


# ---------------------------------------------------------------- tokens
def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue_token(db: Session, name: str, scope: str = "user") -> str:
    token = secrets.token_urlsafe(32)
    db.add(ApiToken(id=f"TOK-{secrets.token_hex(6)}", token_hash=hash_token(token), name=name[:80], scope=scope))
    db.flush()
    return token


def create_pairing_code(db: Session) -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no ambiguous chars
    code = "".join(secrets.choice(alphabet) for _ in range(8))
    set_setting(db, _PAIR_KEY, hash_token(code))
    set_setting(db, _PAIR_EXP, str(time.time() + PAIRING_TTL_SECONDS))
    return code


def consume_pairing_code(db: Session, code: str) -> bool:
    stored = get_setting(db, _PAIR_KEY)
    exp = float(get_setting(db, _PAIR_EXP, "0") or 0)
    if not stored or time.time() > exp:
        return False
    ok = hmac.compare_digest(stored, hash_token(code.strip().upper()))
    if ok:  # one-time use
        delete_setting(db, _PAIR_KEY)
        delete_setting(db, _PAIR_EXP)
    return ok


# ---------------------------------------------------------------- rate limit
class AttemptLimiter:
    def __init__(self, max_failures: int = 5, window_s: float = 300.0):
        self.max_failures = max_failures
        self.window_s = window_s
        self._fails: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str) -> None:
        with self._lock:
            q = self._fails[key]
            now = time.time()
            while q and now - q[0] > self.window_s:
                q.popleft()
            if len(q) >= self.max_failures:
                raise RateLimited("Too many failed attempts. Try again later.")

    def fail(self, key: str) -> None:
        with self._lock:
            self._fails[key].append(time.time())

    def reset(self) -> None:
        with self._lock:
            self._fails.clear()


auth_limiter = AttemptLimiter()


def _client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def verify_token(db: Session, token: str | None) -> ApiToken | None:
    if not token:
        return None
    row = db.execute(select(ApiToken).where(ApiToken.token_hash == hash_token(token))).scalar_one_or_none()
    if row is None or row.revoked:
        return None
    row.last_used_at = time.time()
    return row


def require_token(request: Request, authorization: str | None = Header(default=None),
                  db: Session = Depends(get_db)) -> ApiToken:
    key = _client_key(request)
    auth_limiter.check(key)
    token = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    row = verify_token(db, token)
    if row is None:
        auth_limiter.fail(key)
        raise AuthError("Missing or invalid token. Pair the app with ./scripts/pair.sh")
    return row


def require_admin(x_admin_key: str | None = Header(default=None), token: ApiToken = Depends(require_token)) -> ApiToken:
    """Admin = an admin-scoped token, or a user token plus the QF_ADMIN_KEY header."""
    if token.scope == "admin":
        return token
    admin_key = get_settings().admin_key
    if admin_key and x_admin_key and hmac.compare_digest(admin_key, x_admin_key):
        return token
    raise ForbiddenError("Administrator confirmation required (X-Admin-Key).")
