"""Shared API dependencies."""
from __future__ import annotations

from fastapi import Depends

from app.core.security import require_admin, require_token
from app.database.session import get_db

DB = Depends(get_db)
AUTH = Depends(require_token)
ADMIN = Depends(require_admin)


def row_dict(obj, fields: tuple[str, ...] | None = None) -> dict:
    cols = fields or tuple(c.name for c in obj.__table__.columns)
    return {c: getattr(obj, c) for c in cols}
