"""Backup / restore.

A backup is a gzip'ed tar containing a consistent SQLite snapshot (online
backup API, safe while the server runs) and ``secret.key`` (needed to decrypt
stored API keys). Archives are written with mode 0600 into ``data/backups``
(mode 0700). Restore must run while the backend is STOPPED (scripts/backup.sh
restore) and keeps a safety copy of the current database first.
"""
from __future__ import annotations

import io
import os
import sqlite3
import tarfile
import time
from pathlib import Path

from app.core.config import get_settings


def backup_dir() -> Path:
    d = get_settings().data_dir / "backups"
    d.mkdir(parents=True, exist_ok=True)
    os.chmod(d, 0o700)
    return d


def create_backup(label: str = "manual") -> dict:
    s = get_settings()
    db_path = s.db_path
    if db_path is None or not db_path.exists():
        raise FileNotFoundError("database file not found")
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    safe_label = "".join(ch for ch in label if ch.isalnum() or ch in "-_")[:24] or "manual"
    out = backup_dir() / f"quantforge-{stamp}-{safe_label}.tar.gz"
    tmp_db = backup_dir() / f".snapshot-{stamp}.db"
    src = sqlite3.connect(str(db_path))
    dst = sqlite3.connect(str(tmp_db))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    integrity = sqlite3.connect(str(tmp_db)).execute("PRAGMA integrity_check").fetchone()[0]
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh, tarfile.open(fileobj=fh, mode="w:gz") as tar:
        tar.add(tmp_db, arcname="quantforge.db")
        key = s.data_dir / "secret.key"
        if key.exists():
            tar.add(key, arcname="secret.key")
        meta = f"created={stamp}\nlabel={safe_label}\nintegrity={integrity}\n".encode()
        info = tarfile.TarInfo("BACKUP_INFO")
        info.size = len(meta)
        tar.addfile(info, io.BytesIO(meta))
    tmp_db.unlink(missing_ok=True)
    return {"file": out.name, "path": str(out), "size_bytes": out.stat().st_size, "integrity": integrity}


def list_backups() -> list[dict]:
    return [{"file": p.name, "size_bytes": p.stat().st_size, "created_at": p.stat().st_mtime}
            for p in sorted(backup_dir().glob("quantforge-*.tar.gz"), reverse=True)]


def restore_backup(archive: Path) -> dict:
    """Run only while the backend is stopped."""
    s = get_settings()
    db_path = s.db_path
    if db_path is None:
        raise RuntimeError("restore supports SQLite only")
    with tarfile.open(archive, "r:gz") as tar:
        names = tar.getnames()
        if "quantforge.db" not in names:
            raise ValueError("archive does not contain quantforge.db")
        for m in tar.getmembers():  # path-traversal guard
            if m.name not in ("quantforge.db", "secret.key", "BACKUP_INFO") or not m.isfile():
                raise ValueError(f"unexpected member {m.name}")
        staging = backup_dir() / ".restore"
        staging.mkdir(exist_ok=True)
        tar.extractall(staging, filter="data") if hasattr(tarfile, "data_filter") else tar.extractall(staging)
    check = sqlite3.connect(str(staging / "quantforge.db")).execute("PRAGMA integrity_check").fetchone()[0]
    if check != "ok":
        raise ValueError(f"backup database failed integrity check: {check}")
    if db_path.exists():
        safety = backup_dir() / f"pre-restore-{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}.db"
        db_path.replace(safety)
    for suffix in ("-wal", "-shm"):
        Path(str(db_path) + suffix).unlink(missing_ok=True)
    (staging / "quantforge.db").replace(db_path)
    if (staging / "secret.key").exists():
        key = s.data_dir / "secret.key"
        (staging / "secret.key").replace(key)
        os.chmod(key, 0o600)
    return {"restored_from": archive.name, "integrity": check}
