"""Pairing and token endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import AUTH, DB
from app.core.exceptions import AuthError
from app.core.security import auth_limiter, consume_pairing_code, issue_token
from app.models.entities import ApiToken
from app.utils.events import emit

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


class PairRequest(BaseModel):
    code: str = Field(min_length=6, max_length=16)
    device_name: str = Field(default="Android", max_length=80)


@router.post("/pair")
def pair(body: PairRequest, request: Request, db: Session = DB):
    key = f"pair:{request.client.host if request.client else 'unknown'}"
    auth_limiter.check(key)
    if not consume_pairing_code(db, body.code):
        auth_limiter.fail(key)
        raise AuthError("Invalid or expired pairing code. Run ./scripts/pair.sh in Termux for a new one.")
    token = issue_token(db, body.device_name)
    emit(db, "security", "New device paired", body.device_name, notify=False)
    return {"token": token, "token_type": "bearer"}


@router.get("/check")
def check(token: ApiToken = AUTH):
    return {"ok": True, "token_name": token.name, "scope": token.scope}


@router.get("/tokens")
def tokens(db: Session = DB, _=AUTH):
    rows = db.execute(select(ApiToken)).scalars().all()
    return [{"id": t.id, "name": t.name, "scope": t.scope, "created_at": t.created_at,
             "last_used_at": t.last_used_at, "revoked": t.revoked} for t in rows]


@router.post("/tokens/{token_id}/revoke")
def revoke(token_id: str, db: Session = DB, _=AUTH):
    t = db.get(ApiToken, token_id)
    if t:
        t.revoked = True
    return {"revoked": bool(t)}
