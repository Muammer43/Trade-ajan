"""Job handlers for calendar tasks and ad-hoc jobs.

Each handler receives (db, job, progress, should_stop) and returns a JSON-able
result dict. Handlers never fabricate results: when data is missing they raise
DataUnavailableError and the job is marked failed with that message.
"""
from __future__ import annotations

import time
from typing import Callable

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.backtesting.engine import BacktestConfig
from app.core.exceptions import DataUnavailableError, ValidationFailed
from app.engine import adaptive_engine, backtest_service, data_engine, discovery_engine, regime_engine
from app.engine.strategy_engine import FAMILIES
from app.models.entities import (BacktestRun, CalendarTask, JobRun, PaperAccount, ResearchRun, Strategy,
                                 StrategyVersion)
from app.paper.account import account_summary
from app.research import monte_carlo
from app.research.parameter_optimizer import optimize
from app.research.validation import evaluate_segment, fitness
from app.research.walk_forward import anchored_reoptimization, fixed_params_consistency
from app.utils.events import new_id

Progress = Callable[[float, str], None]
Stop = Callable[[], bool]

TASK_TYPES = {
    "daily_backtest": "Daily automated backtest",
    "weekly_strategy_test": "Weekly strategy test",
    "monthly_report": "Monthly performance report",
    "strategy_discovery": "New strategy discovery",
    "walk_forward": "Walk-forward validation",
    "monte_carlo": "Monte Carlo test",
    "parameter_optimization": "Parameter optimisation",
    "regime_analysis": "Market regime analysis",
    "performance_check": "Strategy performance check",
    "data_update": "Data update",
    "backtest": "Ad-hoc backtest",
    "research": "Research autopilot",
}
HEAVY = {"strategy_discovery", "walk_forward", "parameter_optimization", "research", "monte_carlo"}


def _strategies(db: Session, job: JobRun) -> list[Strategy]:
    ids = job.params.get("strategy_ids") or []
    if ids:
        out = [db.get(Strategy, i) for i in ids]
        return [s for s in out if s is not None]
    q = select(Strategy).where(Strategy.status.in_(["validated", "paper", "review", "demo"]))
    syms = job.params.get("symbols") or []
    if syms:
        q = q.where(Strategy.symbol.in_(syms))
    return db.execute(q).scalars().all()


def _start_ts(job: JobRun) -> int | None:
    days = job.params.get("data_range_days")
    return int(time.time() - days * 86400) if days else None


def h_data_update(db, job, progress, stop):
    syms = job.params.get("symbols") or ["XAUUSD", "EURUSD", "BTCUSDT"]
    tf = job.params.get("timeframe", "1h")
    res, errors = [], []
    for i, sym in enumerate(syms):
        progress(i / len(syms), f"syncing {sym} {tf}")
        try:
            r = data_engine.sync_symbol(db, sym, tf, bars=int(job.params.get("bars", 1000)))
            res.append({k: r[k] for k in ("symbol", "provider", "stored", "latency_ms")} | {"quality": r["quality"]["score"]})
        except DataUnavailableError as exc:
            errors.append({"symbol": sym, "error": exc.message})
        db.commit()
    if errors and not res:
        raise DataUnavailableError("; ".join(e["error"] for e in errors))
    return {"synced": res, "errors": errors}


def h_backtest(db, job, progress, stop):
    p = job.params
    if p.get("strategy_id") or p.get("family"):
        progress(0.1, "running backtest")
        r = backtest_service.run(db, strategy_id=p.get("strategy_id"), family=p.get("family"), params=p.get("params"),
                                 symbol=p.get("symbol"), timeframe=p.get("timeframe"), start_ts=p.get("start_ts"),
                                 end_ts=p.get("end_ts"), capital=float(p.get("capital", 10_000)),
                                 risk_per_trade=float(p.get("risk_per_trade", 0.005)), cost=p.get("cost"),
                                 job_id=job.id)
        return {"backtest_id": r["id"], "metrics": {k: r["metrics"].get(k) for k in
                                                    ("total_trades", "net_return", "profit_factor", "max_drawdown",
                                                     "expectancy_r", "reliable")}}
    strategies = _strategies(db, job)
    if not strategies:
        raise ValidationFailed("no strategies selected for this backtest task")
    out = []
    for i, s in enumerate(strategies):
        if stop():
            break
        progress(i / len(strategies), f"backtesting {s.name}")
        try:
            r = backtest_service.run(db, strategy_id=s.id, start_ts=_start_ts(job), job_id=job.id,
                                     capital=float(p.get("capital", 10_000)),
                                     risk_per_trade=float(p.get("risk_per_trade", 0.005)))
            out.append({"strategy_id": s.id, "backtest_id": r["id"], "net_return": r["metrics"]["net_return"],
                        "trades": r["metrics"]["total_trades"], "reliable": r["metrics"]["reliable"]})
        except DataUnavailableError as exc:
            out.append({"strategy_id": s.id, "error": exc.message})
        db.commit()
    return {"backtests": out}


def h_discovery(db, job, progress, stop):
    p = job.params
    syms = p.get("symbols") or [p.get("symbol", "XAUUSD")]
    results = []
    for sym in syms:
        run = ResearchRun(id=new_id("RUN"), kind=p.get("kind", "discovery"), goal=p.get("goal"), symbol=sym,
                          timeframe=p.get("timeframe", "1h"), status="running", budget=p.get("budget", {}),
                          parsed_goal=p.get("parsed_goal", {}))
        db.add(run)
        db.commit()
        try:
            summary = discovery_engine.run_discovery(db, run, progress=progress, should_stop=stop)
            run.status = "completed"
            results.append({"run_id": run.id, "counts": summary["counts"]})
        except Exception as exc:
            run.status = "failed"
            run.summary = {"error": getattr(exc, "message", str(exc))[:500]}
            raise
        finally:
            run.finished_at = time.time()
            db.commit()
    return {"research_runs": results}


def h_walk_forward(db, job, progress, stop):
    out = []
    strategies = _strategies(db, job)
    for i, s in enumerate(strategies):
        if stop():
            break
        progress(i / max(1, len(strategies)), f"walk-forward {s.name}")
        v = db.execute(select(StrategyVersion).where(StrategyVersion.strategy_id == s.id,
                                                     StrategyVersion.version == s.current_version)).scalar_one()
        series = data_engine.load_series(db, s.symbol, s.timeframe, limit=6000)
        ctx = {"aux": data_engine.load_series(db, v.params["aux_symbol"], s.timeframe)} if v.params.get("aux_symbol") else {}
        cons = fixed_params_consistency(series, s.family, v.params, 0, len(series), 6, ctx)
        reopt = anchored_reoptimization(series, FAMILIES[s.family], 0, len(series), 4, 15, ctx,
                                        fixed={"aux_symbol": v.params["aux_symbol"]} if v.params.get("aux_symbol") else None)
        out.append({"strategy_id": s.id, "fixed_params": cons, "reoptimized": reopt})
        db.commit()
    return {"walk_forward": out}


def h_monte_carlo(db, job, progress, stop):
    out = []
    strategies = _strategies(db, job)
    for i, s in enumerate(strategies):
        progress(i / max(1, len(strategies)), f"Monte Carlo {s.name}")
        r = backtest_service.run(db, strategy_id=s.id, start_ts=_start_ts(job), persist=False, max_trades_stored=100000)
        rs = [t["r_multiple"] for t in r["result"]["trades"]]
        out.append({"strategy_id": s.id, "monte_carlo": monte_carlo.simulate(rs, r["risk_per_trade"],
                                                                             runs=int(job.params.get("runs", 1000)))})
    return {"monte_carlo": out}


def h_parameter_optimization(db, job, progress, stop):
    """Proposes a new version; never activates it automatically."""
    out = []
    for s in _strategies(db, job):
        if stop():
            break
        progress(0.1, f"optimising {s.name}")
        v = db.execute(select(StrategyVersion).where(StrategyVersion.strategy_id == s.id,
                                                     StrategyVersion.version == s.current_version)).scalar_one()
        series = data_engine.load_series(db, s.symbol, s.timeframe, limit=6000)
        n = len(series)
        train, test = (0, int(n * 0.7)), (int(n * 0.7) + 24, n)
        ctx = {"aux": data_engine.load_series(db, v.params["aux_symbol"], s.timeframe)} if v.params.get("aux_symbol") else {}
        cfg = BacktestConfig()
        fam = FAMILIES[s.family]
        fixed = {"aux_symbol": v.params["aux_symbol"]} if v.params.get("aux_symbol") else None
        best, score, evals = optimize(fam, lambda p: fitness(evaluate_segment(series, s.family, p, train, ctx=ctx,
                                                                                config=cfg).metrics),
                                      budget=int(job.params.get("budget", 40)), fixed=fixed)
        new_oos = evaluate_segment(series, s.family, best, test, ctx=ctx, config=cfg).metrics
        cur_oos = evaluate_segment(series, s.family, v.params, test, ctx=ctx, config=cfg).metrics
        improved = (new_oos["total_trades"] >= 30 and (new_oos["expectancy_r"] or -1) > (cur_oos["expectancy_r"] or -1)
                    and (new_oos["expectancy_r"] or 0) > 0)
        rec = {"strategy_id": s.id, "evaluations": evals, "current_oos_expectancy_r": cur_oos["expectancy_r"],
               "candidate_oos_expectancy_r": new_oos["expectancy_r"], "candidate_oos_trades": new_oos["total_trades"],
               "proposed_version": None}
        if improved:
            nv = (db.execute(select(StrategyVersion.version).where(StrategyVersion.strategy_id == s.id)
                             .order_by(StrategyVersion.version.desc()).limit(1)).scalar() or 1) + 1
            db.add(StrategyVersion(strategy_id=s.id, version=nv, params=best,
                                   metrics={"oos": new_oos, "proposed_by": "parameter_optimization",
                                            "note": "Proposed only. Not active until the user promotes it."},
                                   failure_reasons=[]))
            rec["proposed_version"] = nv
        out.append(rec)
        db.commit()
    return {"optimizations": out}


def h_regime_analysis(db, job, progress, stop):
    syms = job.params.get("symbols") or ["XAUUSD"]
    tf = job.params.get("timeframe", "1h")
    out = []
    for sym in syms:
        series = data_engine.load_series(db, sym, tf, limit=5000)
        if job.params.get("refit", False) or regime_engine.active_model(db, sym, tf) is None:
            regime_engine.fit_and_store(db, series)
        cur = regime_engine.current_regime(db, series)
        drift = adaptive_engine.check_model_drift(db, sym, tf)
        out.append({"symbol": sym, "regime": cur["regime"], "confidence": cur["confidence"], "drift": drift})
        db.commit()
    return {"regimes": out}


def h_performance_check(db, job, progress, stop):
    res = adaptive_engine.run_monitor(db)
    return {"checked": len(res), "flagged": [r for r in res if r.get("flags")]}


def h_monthly_report(db, job, progress, stop):
    since = time.time() - 30 * 86400
    accounts = [account_summary(db, a) for a in db.execute(select(PaperAccount)).scalars().all()]
    bts = db.execute(select(BacktestRun).where(BacktestRun.created_at >= since)).scalars().all()
    strategies = db.execute(select(Strategy)).scalars().all()
    by_status: dict[str, int] = {}
    for s in strategies:
        by_status[s.status] = by_status.get(s.status, 0) + 1
    returns = [b.metrics.get("net_return") for b in bts if b.metrics.get("net_return") is not None]
    return {"period_start": since, "accounts": accounts, "strategies_by_status": by_status,
            "backtests_run": len(bts), "median_backtest_return": float(np.median(returns)) if returns else None}


HANDLERS = {
    "daily_backtest": h_backtest, "weekly_strategy_test": h_backtest, "backtest": h_backtest,
    "monthly_report": h_monthly_report, "strategy_discovery": h_discovery, "research": h_discovery,
    "walk_forward": h_walk_forward, "monte_carlo": h_monte_carlo, "parameter_optimization": h_parameter_optimization,
    "regime_analysis": h_regime_analysis, "performance_check": h_performance_check, "data_update": h_data_update,
}


def job_params_from_task(task: CalendarTask) -> dict:
    return {**(task.params or {}), "symbols": task.symbols, "timeframe": task.timeframe,
            "strategy_ids": task.strategy_ids, "data_range_days": task.data_range_days, "market": task.market}
