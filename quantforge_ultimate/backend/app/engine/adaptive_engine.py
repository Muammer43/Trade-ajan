"""Adaptive engine: regime-aware strategy selection, degradation and drift monitoring.

Selection is a conservative (lower-confidence-bound) bandit:
  * evidence per (strategy, regime) = out-of-sample backtest trades + live paper trades;
  * expectancy is shrunk toward ZERO with a skeptical prior of ``PRIOR_STRENGTH``
    pseudo-trades, so a handful of lucky trades cannot promote a strategy;
  * only strategies whose status is ``validated`` or ``paper`` are eligible —
    unvalidated or demo strategies are never promoted automatically;
  * the engine never touches risk limits (it has no write access to them).
Every decision is stored with a machine-generated explanation built from the
numbers that produced it.
"""
from __future__ import annotations

import math
import time

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.engine import data_engine, regime_engine
from app.models.entities import AdaptiveDecision, PaperPosition, RegimeModel, Strategy, StrategyVersion
from app.research import stats as S
from app.utils.events import emit

PRIOR_STRENGTH = 20.0
MIN_REGIME_SAMPLES = 10
MIN_CONFIDENCE = 0.6
ELIGIBLE = ("validated", "paper")


def _live_trades(db: Session, strategy_id: str) -> list[PaperPosition]:
    return db.execute(select(PaperPosition).where(PaperPosition.strategy_id == strategy_id,
                                                  PaperPosition.status == "closed")).scalars().all()


def _latest_version(db: Session, s: Strategy) -> StrategyVersion | None:
    return db.execute(select(StrategyVersion).where(StrategyVersion.strategy_id == s.id,
                                                    StrategyVersion.version == s.current_version)).scalar_one_or_none()


def regime_evidence(db: Session, s: Strategy, regime: str) -> dict:
    v = _latest_version(db, s)
    bt = (v.regime_performance or {}).get(regime, {}) if v else {}
    n_bt = int(bt.get("trades", 0))
    mean_bt = float(bt.get("expectancy_r") or 0.0)
    live = [p for p in _live_trades(db, s.id) if p.regime_at_entry == regime and p.risk_amount]
    live_r = [p.realized_pnl / p.risk_amount for p in live]
    n = n_bt + len(live_r)
    mean = (mean_bt * n_bt + sum(live_r)) / n if n else 0.0
    sd = 1.0
    if live_r and len(live_r) > 2:
        sd = max(0.5, float(np.std(live_r, ddof=1)))
    post_mean = n * mean / (n + PRIOR_STRENGTH)
    post_se = sd / math.sqrt(n + PRIOR_STRENGTH)
    prob_pos = S.norm_cdf(post_mean / post_se) if post_se > 0 else 0.5
    return {"strategy_id": s.id, "regime": regime, "backtest_trades": n_bt, "live_trades": len(live_r),
            "raw_expectancy_r": round(mean, 4), "posterior_expectancy_r": round(post_mean, 4),
            "lower_bound_r": round(post_mean - post_se, 4), "prob_positive": round(prob_pos, 4), "samples": n}


def select_strategy(db: Session, symbol: str, timeframe: str, *, persist: bool = True) -> dict:
    series = data_engine.load_series(db, symbol, timeframe, limit=1500)
    reg = regime_engine.current_regime(db, series)
    allow_demo = data_engine.demo_mode(db)
    cands = db.execute(select(Strategy).where(Strategy.symbol == symbol, Strategy.timeframe == timeframe,
                                              Strategy.status.in_(ELIGIBLE))).scalars().all()
    if not allow_demo:
        cands = [c for c in cands if not c.is_demo]
    evid = [regime_evidence(db, c, reg["regime"]) for c in cands]
    rejected = []
    eligible = []
    for c, e in zip(cands, evid):
        why = []
        if e["samples"] < MIN_REGIME_SAMPLES:
            why.append(f"only {e['samples']} trades in regime '{reg['regime']}' (min {MIN_REGIME_SAMPLES})")
        if e["prob_positive"] < MIN_CONFIDENCE:
            why.append(f"P(expectancy>0)={e['prob_positive']:.2f} < {MIN_CONFIDENCE}")
        if e["lower_bound_r"] <= 0:
            why.append(f"lower confidence bound {e['lower_bound_r']}R ≤ 0")
        (rejected if why else eligible).append({**e, "name": c.name, "family": c.family, "reasons": why})
    chosen = max(eligible, key=lambda e: e["lower_bound_r"]) if eligible else None
    confidence = 0.0
    if chosen:
        confidence = round(chosen["prob_positive"] * reg["confidence"], 3)
    explanation = {
        "summary": (f"Selected {chosen['name']} for regime '{reg['regime']}'" if chosen else
                    f"No strategy selected for regime '{reg['regime']}' – no candidate has enough evidence."),
        "regime": {k: reg[k] for k in ("regime", "confidence", "model_version", "model_accuracy", "low_confidence")},
        "data_used": {"symbol": symbol, "timeframe": timeframe, "provider": series.provider, "bars": len(series),
                      "last_bar_ts": int(series.ts[-1]), "is_demo": series.is_demo},
        "chosen": chosen,
        "alternatives_not_chosen": rejected + [e for e in eligible if e is not chosen],
        "method": (f"Lower-confidence-bound bandit with a skeptical prior of {PRIOR_STRENGTH:.0f} zero-expectancy "
                   f"pseudo-trades; expectancies are in R after modelled costs."),
        "risks": ([f"regime confidence is low ({reg['confidence']})"] if reg["low_confidence"] else [])
        + (["evidence is mostly from backtests (few live paper trades)"] if chosen and chosen["live_trades"] < 20 else [])
        + (["DEMO data"] if series.is_demo else []),
        "candidates_considered": len(cands),
    }
    if persist:
        db.add(AdaptiveDecision(symbol=symbol, timeframe=timeframe, regime=reg["regime"],
                                regime_confidence=reg["confidence"], chosen_strategy_id=chosen["strategy_id"] if chosen else None,
                                confidence=confidence, explanation=explanation, model_version=reg["model_version"]))
        db.flush()
    return {"regime": reg, "chosen_strategy_id": chosen["strategy_id"] if chosen else None,
            "confidence": confidence, "explanation": explanation}


# ----------------------------------------------------------------- degradation
def ks_statistic(a: np.ndarray, b: np.ndarray) -> float:
    a, b = np.sort(a[np.isfinite(a)]), np.sort(b[np.isfinite(b)])
    if a.size < 10 or b.size < 10:
        return 0.0
    allv = np.concatenate([a, b])
    cdf_a = np.searchsorted(a, allv, side="right") / a.size
    cdf_b = np.searchsorted(b, allv, side="right") / b.size
    return float(np.max(np.abs(cdf_a - cdf_b)))


def check_degradation(db: Session, s: Strategy, min_live: int = 20) -> dict:
    v = _latest_version(db, s)
    if v is None:
        return {"strategy_id": s.id, "evaluated": False, "reason": "no version"}
    live = [p for p in _live_trades(db, s.id) if p.risk_amount]
    out: dict = {"strategy_id": s.id, "live_trades": len(live), "evaluated": False, "flags": []}
    base_er = (v.metrics.get("oos") or {}).get("expectancy_r")
    base_pf = (v.metrics.get("oos") or {}).get("profit_factor")
    base_dd = (v.metrics.get("oos") or {}).get("max_drawdown")
    # Distribution shift of market returns: training window vs most recent bars.
    try:
        series = data_engine.load_series(db, s.symbol, s.timeframe, limit=3000)
        r = np.diff(np.log(series.close))
        ks = ks_statistic(r[: len(r) // 2] / np.std(r[: len(r) // 2]), r[-300:] / np.std(r[-300:]))
        crit = 1.36 * math.sqrt((len(r) // 2 + 300) / ((len(r) // 2) * 300))
        out["return_distribution_ks"] = round(ks, 4)
        if ks > crit:
            out["flags"].append(f"return distribution shifted (KS {ks:.3f} > {crit:.3f})")
        reg = regime_engine.current_regime(db, series)
        rp = (v.regime_performance or {}).get(reg["regime"])
        if rp and rp.get("trades", 0) >= MIN_REGIME_SAMPLES and (rp.get("expectancy_r") or 0) < 0:
            out["flags"].append(f"current regime '{reg['regime']}' historically unprofitable for this strategy")
    except Exception as exc:  # data missing -> cannot assess
        out["data_note"] = str(exc)[:160]
    if len(live) < min_live:
        out["reason"] = f"needs {min_live} live trades for statistical comparison (has {len(live)})"
        return out
    out["evaluated"] = True
    rs = np.array([p.realized_pnl / p.risk_amount for p in live])
    out["live_expectancy_r"] = round(float(rs.mean()), 4)
    if base_er is not None:
        t = (rs.mean() - base_er) / (rs.std(ddof=1) / math.sqrt(rs.size)) if rs.std(ddof=1) > 0 else 0.0
        out["expectancy_t_vs_backtest"] = round(float(t), 3)
        if t < -2.0:
            out["flags"].append(f"live expectancy {rs.mean():.3f}R significantly below OOS {base_er}R (t={t:.2f})")
    gp, gl = rs[rs > 0].sum(), -rs[rs <= 0].sum()
    live_pf = gp / gl if gl > 0 else None
    out["live_profit_factor"] = None if live_pf is None else round(float(live_pf), 3)
    if base_pf and live_pf is not None and live_pf < 0.7 * base_pf and live_pf < 1.0:
        out["flags"].append(f"profit factor fell from {base_pf} to {live_pf:.2f}")
    eq = np.cumsum(rs)
    dd_r = float((np.maximum.accumulate(eq) - eq).max())
    out["live_max_dd_r"] = round(dd_r, 3)
    if base_dd is not None and dd_r * 0.005 > 1.5 * base_dd:
        out["flags"].append("drawdown materially larger than in out-of-sample testing")
    return out


def run_monitor(db: Session) -> list[dict]:
    """Degradation check for every live strategy; flagged ones go to REVIEW (never deleted)."""
    results = []
    for s in db.execute(select(Strategy).where(Strategy.status.in_(ELIGIBLE))).scalars().all():
        r = check_degradation(db, s)
        results.append(r)
        severe = r.get("evaluated") and len(r["flags"]) >= 1 and any("significantly" in f or "profit factor" in f
                                                                     for f in r["flags"])
        if severe:
            s.status = "review"
            s.active = False
            s.updated_at = time.time()
            db.add(AdaptiveDecision(symbol=s.symbol, timeframe=s.timeframe, regime="n/a", regime_confidence=0.0,
                                    chosen_strategy_id=s.id, confidence=0.0,
                                    explanation={"summary": f"{s.name} moved to REVIEW", "flags": r["flags"],
                                                 "monitor": r}))
            emit(db, "adaptive", f"Strategy moved to review: {s.name}", "; ".join(r["flags"]), severity="warning",
                 notify=True, details={"strategy_id": s.id})
    db.flush()
    return results


# ----------------------------------------------------------------- model drift
def check_model_drift(db: Session, symbol: str, timeframe: str) -> dict:
    model = regime_engine.active_model(db, symbol, timeframe)
    if model is None:
        return {"available": False, "reason": "no regime model yet"}
    series = data_engine.load_series(db, symbol, timeframe, limit=800)
    cal_last = (model.params.get("calibrated_on") or {}).get("last_ts", 0)
    recent = series.slice(int(np.searchsorted(series.ts, cal_last, side="right")), len(series))
    if len(recent) < 150:
        return {"available": False, "reason": "not enough bars after calibration"}
    acc = regime_engine.evaluate_accuracy(recent, model.params)
    hist = list(model.accuracy_history or [])
    hist.append({"ts": time.time(), **acc})
    model.accuracy_history = hist[-50:]
    first = next((h for h in hist if h.get("skill") is not None), None)
    drift = False
    if acc.get("skill") is not None and first is not None:
        drift = acc["skill"] < 0 or (first["accuracy"] - acc["accuracy"]) > 0.10
    if drift:
        model.trust = round(max(0.2, model.trust * 0.7), 3)
        emit(db, "adaptive", f"Regime model drift: {symbol} {timeframe}",
             f"accuracy {acc.get('accuracy')} (skill {acc.get('skill')}); trust reduced to {model.trust}",
             severity="warning", notify=True)
    elif acc.get("skill") is not None and acc["skill"] > 0.02:
        model.trust = round(min(1.0, model.trust + 0.05), 3)
    db.flush()
    return {"available": True, "model_version": model.version, "current": acc, "trust": model.trust, "drift": drift}


def rollback_model(db: Session, symbol: str, timeframe: str) -> RegimeModel:
    models = db.execute(select(RegimeModel).where(RegimeModel.symbol == symbol, RegimeModel.timeframe == timeframe)
                        .order_by(RegimeModel.created_at.desc())).scalars().all()
    if len(models) < 2:
        raise NotFoundError("no previous regime model version to roll back to")
    current = next((m for m in models if m.active), models[0])
    previous = next(m for m in models if m.created_at < current.created_at) if any(
        m.created_at < current.created_at for m in models) else None
    if previous is None:
        raise NotFoundError("no older version available")
    for m in models:
        m.active = False
    previous.active = True
    emit(db, "adaptive", f"Regime model rolled back to {previous.version}", f"{symbol} {timeframe}", notify=False)
    db.flush()
    return previous


def learning_status(db: Session) -> dict:
    n_dec = db.execute(select(AdaptiveDecision)).scalars().all()
    models = db.execute(select(RegimeModel).where(RegimeModel.active.is_(True))).scalars().all()
    last = max((d.ts for d in n_dec), default=None)
    return {"decisions": len(n_dec), "last_decision_at": last,
            "models": [{"symbol": m.symbol, "timeframe": m.timeframe, "version": m.version, "accuracy": m.accuracy,
                        "trust": m.trust, "created_at": m.created_at,
                        "accuracy_history": (m.accuracy_history or [])[-10:]} for m in models],
            "prior_strength": PRIOR_STRENGTH, "min_regime_samples": MIN_REGIME_SAMPLES,
            "min_confidence": MIN_CONFIDENCE}
