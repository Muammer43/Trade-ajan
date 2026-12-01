"""Backtest service: stored-strategy backtests, comparison, Competition Arena and What-If."""
from __future__ import annotations

import time

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.backtesting.cost_model import CostModel
from app.backtesting.engine import BacktestConfig
from app.backtesting.reports import downsample, max_drawdown, regime_breakdown, trade_distribution
from app.core.exceptions import DataUnavailableError, NotFoundError, ValidationFailed
from app.engine import data_engine, regime_engine
from app.engine.strategy_engine import FAMILIES, sanitize_params
from app.models.entities import BacktestRun, Strategy, StrategyVersion
from app.research.validation import evaluate_segment
from app.utils.events import new_id
from app.utils.instruments import get_instrument


def _strategy(db: Session, sid: str) -> tuple[Strategy, StrategyVersion]:
    s = db.get(Strategy, sid)
    if s is None:
        raise NotFoundError(f"strategy {sid} not found")
    v = db.execute(select(StrategyVersion).where(StrategyVersion.strategy_id == sid,
                                                 StrategyVersion.version == s.current_version)).scalar_one()
    return s, v


def run(db: Session, *, strategy_id: str | None = None, family: str | None = None, params: dict | None = None,
        symbol: str | None = None, timeframe: str | None = None, start_ts: int | None = None,
        end_ts: int | None = None, capital: float = 10_000.0, risk_per_trade: float = 0.005,
        cost: dict | None = None, label: str | None = None, persist: bool = True, job_id: str | None = None,
        max_trades_stored: int = 500) -> dict:
    if strategy_id:
        s, v = _strategy(db, strategy_id)
        family, params = s.family, dict(v.params)
        symbol, timeframe = symbol or s.symbol, timeframe or s.timeframe
    if not (family and symbol and timeframe):
        raise ValidationFailed("strategy_id or (family, params, symbol, timeframe) required")
    params = sanitize_params(family, {**(params or {})})
    if not 0 < risk_per_trade <= 0.05:
        raise ValidationFailed("risk_per_trade must be in (0, 5%]")
    inst = get_instrument(symbol)
    # warm-up history before start_ts is loaded so causal features are defined at the start
    series = data_engine.load_series(db, symbol, timeframe, end_ts=end_ts, limit=20000)
    start_idx = int(np.searchsorted(series.ts, start_ts)) if start_ts else 0
    if len(series) - start_idx < 100:
        raise DataUnavailableError("fewer than 100 bars in the requested range")
    ctx = {}
    if FAMILIES[family].needs_aux:
        aux_sym = params.get("aux_symbol")
        if not aux_sym:
            raise ValidationFailed(f"{family} needs params.aux_symbol")
        ctx["aux"] = data_engine.load_series(db, aux_sym, timeframe, allow_demo=series.is_demo)
    costm = CostModel.for_instrument(inst, **(cost or {}))
    cfg = BacktestConfig(initial_capital=capital, risk_per_trade=risk_per_trade, cost=costm)
    model = regime_engine.active_model(db, symbol, timeframe)
    regimes = None
    if model is not None:
        regimes, _, _ = regime_engine.classify(series, model.params)
    res = evaluate_segment(series, family, params, (start_idx, len(series)), ctx=ctx, config=cfg, regimes=regimes)
    ts = res.equity_ts
    _, _, dd = max_drawdown(res.equity)
    result = {
        "equity_curve": downsample(ts, res.equity), "drawdown_curve": downsample(ts, dd * 100),
        "monthly_returns": res.metrics.get("monthly_returns", {}), "trade_distribution": trade_distribution(res.trades),
        "regime_performance": regime_breakdown(res.trades),
        "trades": res.trades[-max_trades_stored:], "trades_truncated": len(res.trades) > max_trades_stored,
        "diagnostics": res.diagnostics,
        "data": {"provider": series.provider, "is_demo": series.is_demo, "bars": len(series) - start_idx,
                 "first_ts": int(series.ts[start_idx]), "last_ts": int(series.ts[-1])},
        "assumptions": {
            "fills": "market orders at next bar open + half spread + slippage; candles treated as mid prices",
            "intrabar": "stop assumed first when stop and target touch the same bar (flagged as ambiguous)",
            "latency_bars": costm.latency_bars,
        },
    }
    metrics = {k: v for k, v in res.metrics.items() if k != "monthly_returns"}
    out = {"label": label or (strategy_id or family), "symbol": symbol, "timeframe": timeframe, "family": family,
           "params": params, "metrics": metrics, "result": result, "cost_model": costm.to_dict(),
           "capital": capital, "risk_per_trade": risk_per_trade}
    if persist:
        row = BacktestRun(id=new_id("BT"), strategy_id=strategy_id, label=out["label"], symbol=symbol,
                          timeframe=timeframe, start_ts=int(series.ts[start_idx]), end_ts=int(series.ts[-1]),
                          config={"capital": capital, "risk_per_trade": risk_per_trade, "cost": costm.to_dict(),
                                  "family": family, "params": params},
                          status="completed", metrics=metrics, result=result, job_id=job_id, finished_at=time.time())
        db.add(row)
        db.flush()
        out["id"] = row.id
    return out


def compare(runs: list[dict]) -> dict:
    keys = ("net_return", "profit_factor", "expectancy_r", "max_drawdown", "sharpe", "sortino", "calmar",
            "win_rate", "total_trades", "reliable")
    rows = [{"label": r["label"], **{k: r["metrics"].get(k) for k in keys}} for r in runs]
    return {"table": rows, "equity_curves": {r["label"]: r["result"]["equity_curve"] for r in runs}}


def arena(db: Session, strategy_ids: list[str], *, start_ts: int | None, end_ts: int | None, capital: float,
          risk_per_trade: float, cost: dict | None = None) -> dict:
    """Same period, same capital, same risk and the same cost overrides for every contender."""
    if len(strategy_ids) < 2:
        raise ValidationFailed("the arena needs at least two strategies")
    runs = []
    for sid in strategy_ids:
        try:
            runs.append(run(db, strategy_id=sid, start_ts=start_ts, end_ts=end_ts, capital=capital,
                            risk_per_trade=risk_per_trade, cost=cost, persist=False))
        except DataUnavailableError as exc:
            runs.append({"label": sid, "error": exc.message, "metrics": {}, "result": {"equity_curve": []}})
    ok = [r for r in runs if "error" not in r]

    def rank_key(r):
        m = r["metrics"]
        # risk-adjusted: return per unit of drawdown; unreliable samples rank below reliable ones
        rr = (m.get("net_return") or 0) / max(m.get("max_drawdown") or 0.01, 0.01)
        return (bool(m.get("reliable")), rr)

    ranked = sorted(ok, key=rank_key, reverse=True)
    table = []
    for i, r in enumerate(ranked, 1):
        m = r["metrics"]
        table.append({"rank": i, "strategy": r["label"], "symbol": r["symbol"], "net_return": m.get("net_return"),
                      "max_drawdown": m.get("max_drawdown"), "expectancy_r": m.get("expectancy_r"),
                      "profit_factor": m.get("profit_factor"), "trades": m.get("total_trades"),
                      "reliable": m.get("reliable"),
                      "return_over_drawdown": round((m.get("net_return") or 0) / max(m.get("max_drawdown") or 0.01, 0.01), 4)})
    return {"ranking": table, "errors": [r for r in runs if "error" in r],
            "equity_curves": {r["label"]: r["result"]["equity_curve"] for r in ok},
            "rules": {"capital": capital, "risk_per_trade": risk_per_trade, "cost_overrides": cost or {},
                      "ranking": "reliable samples first, then net return / max drawdown"}}


def what_if(db: Session, strategy_id: str, scenarios: list[dict], *, capital: float = 10_000.0,
            base_risk: float = 0.005, start_ts: int | None = None) -> dict:
    """Each scenario may override: risk_per_trade, stop_atr, rr, spread_multiplier, timeframe, strategy_id."""
    base = run(db, strategy_id=strategy_id, capital=capital, risk_per_trade=base_risk, start_ts=start_ts,
               persist=False, label="baseline")
    s, v = _strategy(db, strategy_id)
    out = [base]
    for i, sc in enumerate(scenarios):
        label = sc.get("label") or f"scenario {i + 1}"
        try:
            if sc.get("strategy_id"):
                r = run(db, strategy_id=sc["strategy_id"], capital=capital,
                        risk_per_trade=sc.get("risk_per_trade", base_risk), start_ts=start_ts, persist=False, label=label)
            else:
                params = dict(v.params)
                for k in ("stop_atr", "rr", "max_hold"):
                    if k in sc:
                        params[k] = sc[k]
                cost = {"spread_multiplier": sc["spread_multiplier"]} if "spread_multiplier" in sc else None
                r = run(db, family=s.family, params=params, symbol=s.symbol, timeframe=sc.get("timeframe", s.timeframe),
                        capital=capital, risk_per_trade=sc.get("risk_per_trade", base_risk), cost=cost,
                        start_ts=start_ts, persist=False, label=label)
            out.append(r)
        except (DataUnavailableError, ValidationFailed, NotFoundError) as exc:
            out.append({"label": label, "error": exc.message, "metrics": {}, "result": {"equity_curve": []}})
    comp = compare([r for r in out if "error" not in r])
    return {**comp, "errors": [r for r in out if "error" in r], "scenarios": scenarios}
