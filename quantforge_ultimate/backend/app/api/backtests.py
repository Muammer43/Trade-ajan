"""Backtest Laboratory endpoints."""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import AUTH, DB, row_dict
from app.core.exceptions import NotFoundError
from app.engine import backtest_service
from app.models.entities import BacktestRun
from app.scheduler.service import enqueue

router = APIRouter(prefix="/api/v1/backtests", tags=["backtests"], dependencies=[AUTH])


class CostOverrides(BaseModel):
    spread: float | None = Field(default=None, ge=0)
    spread_multiplier: float | None = Field(default=None, ge=0.5, le=10)
    commission_rate: float | None = Field(default=None, ge=0, le=0.01)
    commission_per_lot: float | None = Field(default=None, ge=0, le=100)
    slippage_ticks: float | None = Field(default=None, ge=0, le=1000)
    slippage_atr_frac: float | None = Field(default=None, ge=0, le=1)
    latency_bars: int | None = Field(default=None, ge=1, le=10)


class BacktestRequest(BaseModel):
    strategy_id: str | None = None
    family: str | None = None
    params: dict | None = None
    symbol: str | None = None
    timeframe: str | None = None
    start_ts: int | None = None
    end_ts: int | None = None
    capital: float = Field(default=10_000, ge=100, le=10_000_000)
    risk_per_trade: float = Field(default=0.005, gt=0, le=0.05)
    cost: CostOverrides | None = None
    run_now: bool = False


@router.post("")
def create(body: BacktestRequest, db: Session = DB):
    cost = body.cost.model_dump(exclude_none=True) if body.cost else None
    params = body.model_dump(exclude={"run_now", "cost"})
    if body.run_now:
        r = backtest_service.run(db, **{k: v for k, v in params.items()}, cost=cost)
        return {"mode": "sync", "backtest_id": r["id"], "metrics": r["metrics"]}
    job = enqueue(db, "backtest", {**params, "cost": cost}, priority=3)
    return {"mode": "queued", "job_id": job.id}


@router.get("")
def list_runs(strategy_id: str | None = None, limit: int = 50, db: Session = DB):
    q = select(BacktestRun)
    if strategy_id:
        q = q.where(BacktestRun.strategy_id == strategy_id)
    rows = db.execute(q.order_by(BacktestRun.created_at.desc()).limit(min(limit, 200))).scalars().all()
    return {"backtests": [row_dict(r, ("id", "strategy_id", "label", "symbol", "timeframe", "start_ts", "end_ts",
                                       "status", "metrics", "created_at", "config")) for r in rows]}


@router.get("/{bt_id}")
def get_run(bt_id: str, db: Session = DB):
    r = db.get(BacktestRun, bt_id)
    if r is None:
        raise NotFoundError("backtest not found")
    return row_dict(r)


class CompareStored(BaseModel):
    ids: list[str] = Field(min_length=2, max_length=8)


@router.post("/compare")
def compare(body: CompareStored, db: Session = DB):
    runs = []
    for i in body.ids:
        r = db.get(BacktestRun, i)
        if r is None:
            raise NotFoundError(f"backtest {i} not found")
        runs.append({"label": f"{r.label} ({r.id[-8:]})", "metrics": r.metrics, "result": r.result})
    out = backtest_service.compare(runs)
    out["drawdown_curves"] = {r["label"]: r["result"].get("drawdown_curve", []) for r in runs}
    out["monthly_returns"] = {r["label"]: r["result"].get("monthly_returns", {}) for r in runs}
    out["regime_performance"] = {r["label"]: r["result"].get("regime_performance", {}) for r in runs}
    return out


class ArenaRequest(BaseModel):
    strategy_ids: list[str] = Field(min_length=2, max_length=10)
    start_ts: int | None = None
    end_ts: int | None = None
    capital: float = Field(default=10_000, ge=100, le=10_000_000)
    risk_per_trade: float = Field(default=0.005, gt=0, le=0.05)
    cost: CostOverrides | None = None


@router.post("/arena")
def arena(body: ArenaRequest, db: Session = DB):
    return backtest_service.arena(db, body.strategy_ids, start_ts=body.start_ts, end_ts=body.end_ts,
                                  capital=body.capital, risk_per_trade=body.risk_per_trade,
                                  cost=body.cost.model_dump(exclude_none=True) if body.cost else None)


class WhatIfRequest(BaseModel):
    strategy_id: str
    scenarios: list[dict] = Field(min_length=1, max_length=8)
    capital: float = Field(default=10_000, ge=100, le=10_000_000)
    base_risk: float = Field(default=0.005, gt=0, le=0.05)
    start_ts: int | None = None


@router.post("/what-if")
def what_if(body: WhatIfRequest, db: Session = DB):
    return backtest_service.what_if(db, body.strategy_id, body.scenarios, capital=body.capital,
                                    base_risk=body.base_risk, start_ts=body.start_ts)
