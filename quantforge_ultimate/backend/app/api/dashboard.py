"""Dashboard aggregate: answers "is it running / is data fresh / what is the AI doing / risk / jobs / positions"."""
from __future__ import annotations

import time

from fastapi import APIRouter
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import AUTH, DB, row_dict
from app.core.config import API_VERSION, TRADING_MODE
from app.engine import data_engine, market_engine, risk_engine
from app.models.entities import (AdaptiveDecision, CalendarTask, EquitySnapshot, JobRun, PaperAccount, PaperPosition,
                                 ResearchRun, Strategy)
from app.paper.account import account_summary
from app.paper.positions import position_dict
from app.scheduler.service import system_resources, worker

router = APIRouter(prefix="/api/v1/dashboard", tags=["dashboard"], dependencies=[AUTH])
STARTED_AT = time.time()


def _period_pnl(db: Session, ids: list[str], seconds: float, equity_now: float) -> dict:
    since = time.time() - seconds
    total_then = 0.0
    for aid in ids:
        row = db.execute(select(EquitySnapshot).where(EquitySnapshot.account_id == aid, EquitySnapshot.ts <= since)
                         .order_by(EquitySnapshot.ts.desc()).limit(1)).scalar_one_or_none()
        if row is None:
            row = db.execute(select(EquitySnapshot).where(EquitySnapshot.account_id == aid)
                             .order_by(EquitySnapshot.ts.asc()).limit(1)).scalar_one_or_none()
        total_then += row.equity if row else 0.0
    if total_then <= 0:
        return {"pnl": None, "pct": None}
    return {"pnl": round(equity_now - total_then, 2), "pct": round((equity_now / total_then - 1) * 100, 4)}


@router.get("")
def dashboard(db: Session = DB):
    accounts = db.execute(select(PaperAccount).where(PaperAccount.active.is_(True))).scalars().all()
    sums = [account_summary(db, a) for a in accounts]
    ids = [a.id for a in accounts]
    equity = sum(s["equity"] for s in sums)
    cfg = risk_engine.load_config(db)
    risk_rows = []
    for a, s in zip(accounts, sums):
        st = risk_engine.account_state(db, a, s["equity"])
        risk_rows.append({"account": a.name, "daily_loss_use": max(0.0, -st["daily_pnl_pct"]) / cfg.max_daily_loss,
                          "drawdown_use": st["drawdown_pct"] / cfg.max_drawdown, "drawdown_pct": st["drawdown_pct"]})
    worst = max((max(r["daily_loss_use"], r["drawdown_use"]) for r in risk_rows), default=0.0)
    risk_level = "halted" if cfg.emergency_stop else "high" if worst >= 0.8 else "elevated" if worst >= 0.5 else "normal"
    markets = market_engine.market_overview(db)
    data_fresh = [m for m in markets if m.get("price") is not None]
    last_decision = db.execute(select(AdaptiveDecision).order_by(AdaptiveDecision.ts.desc()).limit(1)).scalar_one_or_none()
    running = db.execute(select(JobRun).where(JobRun.status == "running")).scalars().all()
    queued = db.execute(select(func.count()).select_from(JobRun).where(JobRun.status == "queued")).scalar() or 0
    failed_24h = db.execute(select(func.count()).select_from(JobRun).where(
        JobRun.status == "failed", JobRun.finished_at > time.time() - 86400)).scalar() or 0
    next_task = db.execute(select(CalendarTask).where(CalendarTask.enabled.is_(True), CalendarTask.next_run_at.is_not(None))
                           .order_by(CalendarTask.next_run_at).limit(1)).scalar_one_or_none()
    research = db.execute(select(ResearchRun).order_by(ResearchRun.created_at.desc()).limit(5)).scalars().all()
    active = db.execute(select(Strategy).where(Strategy.status.in_(["paper", "validated"]))
                        .order_by(Strategy.score.desc()).limit(10)).scalars().all()
    open_pos = db.execute(select(PaperPosition).where(PaperPosition.status == "open")).scalars().all()
    recent_trades = db.execute(select(PaperPosition).where(PaperPosition.status == "closed")
                               .order_by(PaperPosition.closed_at.desc()).limit(10)).scalars().all()
    return {
        "generated_at": time.time(),
        "system": {"status": "running", "uptime_s": round(time.time() - STARTED_AT), "api_version": API_VERSION,
                   "trading_mode": TRADING_MODE, "resources": system_resources(),
                   "worker": {"current_job": worker.current_job, "waiting_reason": worker.waiting_reason},
                   "demo_mode": data_engine.demo_mode(db)},
        "data": {"markets_with_data": len(data_fresh), "markets_total": len(markets),
                 "stale": [m["symbol"] for m in markets if m.get("data_status") == "stale"],
                 "items": [{k: m.get(k) for k in ("symbol", "price", "age_minutes", "data_status", "is_demo",
                                                  "change_24h_pct", "provider", "quality_score")} for m in data_fresh]},
        "ai": {"last_decision": row_dict(last_decision) if last_decision else None,
               "research": [{"id": r.id, "symbol": r.symbol, "timeframe": r.timeframe, "status": r.status,
                             "kind": r.kind, "counts": (r.summary or {}).get("counts"), "created_at": r.created_at}
                            for r in research]},
        "strategies": [{"id": s.id, "name": s.name, "status": s.status, "score": s.score, "symbol": s.symbol}
                       for s in active],
        "paper": {"equity": round(equity, 2), "balance": round(sum(s["balance"] for s in sums), 2),
                  "accounts": len(accounts), "open_positions": len(open_pos),
                  "day": _period_pnl(db, ids, 86400, equity), "week": _period_pnl(db, ids, 7 * 86400, equity),
                  "month": _period_pnl(db, ids, 30 * 86400, equity),
                  "max_drawdown_pct": max((r["drawdown_pct"] for r in risk_rows), default=0.0)},
        "risk": {"level": risk_level, "emergency_stop": cfg.emergency_stop, "accounts": risk_rows},
        "jobs": {"running": [row_dict(j, ("id", "job_type", "progress", "message", "started_at")) for j in running],
                 "queued": queued, "failed_24h": failed_24h,
                 "next_task": {"title": next_task.title, "at": next_task.next_run_at} if next_task else None},
        "positions": [position_dict(p) for p in open_pos],
        "recent_trades": [position_dict(p) for p in recent_trades],
    }
