"""Portfolio, analytics, adaptive and history endpoints."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone

import numpy as np
from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import AUTH, DB, row_dict
from app.engine import adaptive_engine, portfolio_engine
from app.models.entities import AdaptiveDecision, EquitySnapshot, PaperAccount, PaperPosition, Strategy, SystemEvent

router = APIRouter(prefix="/api/v1", tags=["portfolio"], dependencies=[AUTH])


@router.get("/portfolio")
def portfolio(account_id: str | None = None, db: Session = DB):
    return portfolio_engine.portfolio(db, account_id)


class AllocationIn(BaseModel):
    capital: float = Field(ge=100)
    weights: dict[str, float]
    risk_per_trade: float = Field(default=0.005, gt=0, le=0.05)


@router.post("/portfolio/allocation")
def allocation(body: AllocationIn):
    return portfolio_engine.allocation_simulation(body.capital, body.weights, body.risk_per_trade)


# ----------------------------------------------------------------- analytics
@router.get("/analytics")
def analytics(account_id: str | None = None, db: Session = DB):
    accs = db.execute(select(PaperAccount)).scalars().all()
    if account_id:
        accs = [a for a in accs if a.id == account_id]
    ids = [a.id for a in accs]
    snaps = db.execute(select(EquitySnapshot).where(EquitySnapshot.account_id.in_(ids))
                       .order_by(EquitySnapshot.ts)).scalars().all()
    # Aggregate equity across accounts (forward-filled per account)
    last: dict[str, float] = {}
    curve = []
    for s in snaps:
        last[s.account_id] = s.equity
        curve.append([s.ts, round(sum(last.values()), 2)])
    eq = np.array([c[1] for c in curve]) if curve else np.array([])
    dd = []
    if eq.size:
        peak = np.maximum.accumulate(eq)
        dd = [[curve[i][0], round(float((eq[i] - peak[i]) / peak[i] * 100), 4)] for i in range(len(curve))]
    closed = db.execute(select(PaperPosition).where(PaperPosition.account_id.in_(ids),
                                                    PaperPosition.status == "closed")).scalars().all()
    monthly: dict[str, float] = defaultdict(float)
    by_strategy: dict[str, dict] = defaultdict(lambda: {"trades": 0, "pnl": 0.0, "wins": 0})
    by_asset: dict[str, dict] = defaultdict(lambda: {"trades": 0, "pnl": 0.0, "wins": 0})
    rs = []
    for p in closed:
        m = datetime.fromtimestamp(p.closed_at, tz=timezone.utc).strftime("%Y-%m")
        monthly[m] += p.realized_pnl
        for d, k in ((by_strategy, p.strategy_id or "manual"), (by_asset, p.symbol)):
            d[k]["trades"] += 1
            d[k]["pnl"] += p.realized_pnl
            d[k]["wins"] += int(p.realized_pnl > 0)
        if p.risk_amount:
            rs.append(p.realized_pnl / p.risk_amount)
    hist = {"bins": [], "counts": []}
    if rs:
        arr = np.array(rs)
        lo, hi = float(np.floor(arr.min())), float(np.ceil(arr.max()))
        counts, edges = np.histogram(arr, bins=12, range=(lo, hi if hi > lo else lo + 1))
        hist = {"bins": [round(float(e), 3) for e in edges], "counts": counts.tolist()}
    names = {s.id: s.name for s in db.execute(select(Strategy)).scalars()}
    return {
        "equity_curve": curve[-1500:], "drawdown_curve": dd[-1500:],
        "monthly_pnl": {k: round(v, 2) for k, v in sorted(monthly.items())},
        "by_strategy": {k: {**v, "pnl": round(v["pnl"], 2), "name": names.get(k, "Manual")} for k, v in by_strategy.items()},
        "by_asset": {k: {**v, "pnl": round(v["pnl"], 2)} for k, v in by_asset.items()},
        "r_distribution": hist, "trades": len(closed),
        "risk_return": {"mean_r": round(float(np.mean(rs)), 4) if rs else None,
                        "std_r": round(float(np.std(rs, ddof=1)), 4) if len(rs) > 1 else None,
                        "reliable": len(rs) >= 30},
    }


# ----------------------------------------------------------------- adaptive
@router.get("/adaptive/status")
def adaptive_status(db: Session = DB):
    decisions = db.execute(select(AdaptiveDecision).order_by(AdaptiveDecision.ts.desc()).limit(30)).scalars().all()
    review = db.execute(select(Strategy).where(Strategy.status == "review")).scalars().all()
    return {"learning": adaptive_engine.learning_status(db),
            "decisions": [row_dict(d) for d in decisions],
            "in_review": [row_dict(s, ("id", "name", "symbol", "timeframe", "updated_at")) for s in review]}


class SelectIn(BaseModel):
    symbol: str
    timeframe: str = "1h"


@router.post("/adaptive/select")
def adaptive_select(body: SelectIn, db: Session = DB):
    return adaptive_engine.select_strategy(db, body.symbol.upper(), body.timeframe)


@router.post("/adaptive/monitor")
def adaptive_monitor(db: Session = DB):
    return {"results": adaptive_engine.run_monitor(db)}


@router.post("/adaptive/drift")
def adaptive_drift(body: SelectIn, db: Session = DB):
    return adaptive_engine.check_model_drift(db, body.symbol.upper(), body.timeframe)


@router.post("/adaptive/rollback")
def adaptive_rollback(body: SelectIn, db: Session = DB):
    m = adaptive_engine.rollback_model(db, body.symbol.upper(), body.timeframe)
    return {"active_version": m.version, "accuracy": m.accuracy}


# ----------------------------------------------------------------- history
@router.get("/history/events")
def events(category: str | None = None, severity: str | None = None, since: float | None = None, limit: int = 200,
           db: Session = DB):
    q = select(SystemEvent)
    if category:
        q = q.where(SystemEvent.category.in_(category.split(",")))
    if severity:
        q = q.where(SystemEvent.severity.in_(severity.split(",")))
    if since:
        q = q.where(SystemEvent.ts > since)
    rows = db.execute(q.order_by(SystemEvent.ts.desc()).limit(min(limit, 1000))).scalars().all()
    return {"events": [row_dict(e) for e in rows]}


@router.get("/history/notifications")
def notifications(since: float = 0, db: Session = DB):
    """Polled by the Android WorkManager worker when the WebSocket is not connected."""
    rows = db.execute(select(SystemEvent).where(SystemEvent.notify.is_(True), SystemEvent.ts > since)
                      .order_by(SystemEvent.ts.asc()).limit(50)).scalars().all()
    return {"notifications": [row_dict(e, ("id", "ts", "category", "severity", "title", "message")) for e in rows]}
