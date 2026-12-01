"""Risk Center endpoints."""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import ADMIN, AUTH, DB, row_dict
from app.engine import risk_engine
from app.models.entities import PaperAccount, RiskEvent
from app.paper.account import account_summary
from app.utils.events import emit

router = APIRouter(prefix="/api/v1/risk", tags=["risk"], dependencies=[AUTH])


@router.get("")
def overview(db: Session = DB):
    cfg = risk_engine.load_config(db)
    accounts = []
    for a in db.execute(select(PaperAccount).where(PaperAccount.active.is_(True))).scalars():
        s = account_summary(db, a)
        st = risk_engine.account_state(db, a, s["equity"])
        accounts.append({"account_id": a.id, "name": a.name, "equity": s["equity"],
                         "daily_pnl_pct": st["daily_pnl_pct"], "weekly_pnl_pct": st["weekly_pnl_pct"],
                         "drawdown_pct": st["drawdown_pct"], "consecutive_losses": st["consecutive_losses"],
                         "open_positions": len(st["open_positions"]),
                         "utilisation": {"daily_loss": max(0.0, -st["daily_pnl_pct"]) / cfg.max_daily_loss,
                                         "weekly_loss": max(0.0, -st["weekly_pnl_pct"]) / cfg.max_weekly_loss,
                                         "drawdown": st["drawdown_pct"] / cfg.max_drawdown}})
    events = db.execute(select(RiskEvent).order_by(RiskEvent.ts.desc()).limit(50)).scalars().all()
    return {"config": cfg.to_dict(), "bounds": {k: {"min": a, "safe_max": b, "admin_max": c}
                                                for k, (a, b, c) in risk_engine.BOUNDS.items()},
            "accounts": accounts, "events": [row_dict(e) for e in events]}


@router.put("/config")
def update(changes: dict, db: Session = DB):
    return risk_engine.update_config(db, changes, actor="user").to_dict()


@router.put("/config/admin")
def update_admin(changes: dict, db: Session = DB, _=ADMIN):
    return risk_engine.update_config(db, changes, actor="admin").to_dict()


class EmergencyStop(BaseModel):
    on: bool


@router.post("/emergency-stop")
def emergency(body: EmergencyStop, db: Session = DB):
    cfg = risk_engine.update_config(db, {"emergency_stop": body.on}, actor="user")
    emit(db, "risk", "EMERGENCY STOP " + ("ON" if body.on else "off"),
         "No new paper orders will be accepted." if body.on else "Trading allowed again.",
         severity="critical" if body.on else "info", notify=True)
    return cfg.to_dict()
