"""Command-line utilities used by the Termux scripts.

  python -m app.cli migrate            # create/upgrade the database
  python -m app.cli pair               # print a one-time pairing code (10 min)
  python -m app.cli admin-token        # issue an admin-scoped token
  python -m app.cli backup [label]     # online backup
  python -m app.cli restore <file>     # restore (backend must be stopped)
  python -m app.cli healthcheck        # checks DB, providers, disk; exit 1 on failure
  python -m app.cli sync SYMBOL TF     # fetch data now
  python -m app.cli set-key            # store the Twelve Data key encrypted (reads stdin)
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path


def _init():
    from app.core.config import get_settings
    from app.core.logging import configure_logging
    from app.database.migrate import upgrade_database
    from app.database.session import init_engine

    s = get_settings()
    configure_logging(s.log_dir)
    upgrade_database(s.database_url)
    init_engine(s.database_url)
    return s


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 1
    cmd = argv[0]
    if cmd == "restore":
        from app.utils.backup import backup_dir, restore_backup

        p = Path(argv[1])
        if not p.exists():
            p = backup_dir() / argv[1]
        print(json.dumps(restore_backup(p)))
        return 0
    s = _init()
    from app.database.session import session_scope

    if cmd == "migrate":
        print("database ready:", s.database_url)
    elif cmd == "pair":
        from app.core.security import create_pairing_code

        with session_scope() as db:
            code = create_pairing_code(db)
        print(f"Pairing code: {code}  (valid 10 minutes, single use)")
    elif cmd == "admin-token":
        from app.core.security import issue_token

        with session_scope() as db:
            print(issue_token(db, "admin-cli", scope="admin"))
    elif cmd == "backup":
        from app.utils.backup import create_backup

        print(json.dumps(create_backup(argv[1] if len(argv) > 1 else "cli")))
    elif cmd == "set-key":
        from app.core.security import set_setting

        key = sys.stdin.readline().strip()
        if len(key) < 8:
            print("key too short")
            return 1
        with session_scope() as db:
            set_setting(db, "twelve_data_api_key", key, secret=True)
        print("Twelve Data key stored (encrypted).")
    elif cmd == "sync":
        from app.engine.data_engine import sync_symbol

        with session_scope() as db:
            r = sync_symbol(db, argv[1].upper(), argv[2] if len(argv) > 2 else "1h", bars=int(argv[3]) if len(argv) > 3 else 1000)
        print(json.dumps({k: r[k] for k in ("symbol", "provider", "stored", "latency_ms")} | {"quality": r["quality"]["score"]}))
    elif cmd == "healthcheck":
        from sqlalchemy import text

        from app.engine.data_engine import all_providers

        ok = True
        with session_scope() as db:
            integrity = db.execute(text("PRAGMA integrity_check")).scalar()
            provs = {n: p.configured() for n, p in all_providers(db).items()}
        disk = shutil.disk_usage(s.data_dir)
        report = {"database_integrity": integrity, "providers_configured": provs,
                  "disk_free_mb": round(disk.free / 1e6), "data_dir": str(s.data_dir)}
        ok = integrity == "ok" and disk.free > 100e6
        print(json.dumps(report, indent=1))
        return 0 if ok else 1
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
