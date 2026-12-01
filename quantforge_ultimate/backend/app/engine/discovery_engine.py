"""Strategy Discovery Engine: the automated research lifecycle.

  data -> quality gate -> regime model (train-calibrated) -> hypotheses (train)
  -> feature discovery (train) -> genetic search (train) -> validation segment
  -> out-of-sample test -> walk-forward -> Monte Carlo -> overfitting checks
  -> cost stress -> score + gate -> persist (validated / rejected / inconclusive)
  -> autopsy for failures

Every candidate is stored, including failures, so the memory (Strategy DNA)
keeps the search from regenerating known-bad ideas.
"""
from __future__ import annotations

import secrets
import time
from typing import Callable

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.backtesting.engine import BacktestConfig
from app.backtesting.reports import regime_breakdown
from app.core.exceptions import DataUnavailableError
from app.core.logging import get_logger
from app.engine import data_engine, regime_engine
from app.engine.strategy_engine import FAMILIES, describe, dna_hash, dna_similarity, dna_vector
from app.models.entities import Hypothesis, ResearchRun, Strategy, StrategyVersion
from app.providers.base import CandleSeries
from app.research import autopsy as AU
from app.research import feature_discovery, genetic_search, hypothesis_generator, monte_carlo
from app.research import overfitting_detector as OD
from app.research import scoring
from app.research.validation import chrono_split, evaluate_segment, fitness
from app.research.walk_forward import anchored_reoptimization, fixed_params_consistency
from app.utils.events import emit
from app.utils.instruments import get_instrument

log = get_logger("discovery")

DEFAULT_BUDGET = {"max_evaluations": 240, "max_seconds": 240, "candidates": 4, "wf_budget": 10, "wf_folds": 3,
                  "bars": 5000, "population": 20, "generations": 8, "mc_runs": 600}

AUX_CANDIDATES = {"metal": ["EURUSD", "USDJPY", "BTCUSDT"], "forex": ["XAUUSD", "EURUSD", "USDJPY", "GBPUSD"],
                  "crypto": ["BTCUSDT", "ETHUSDT", "XAUUSD"]}


def _load_aux(db: Session, series: CandleSeries) -> dict[str, CandleSeries]:
    inst = get_instrument(series.symbol)
    out = {}
    for sym in AUX_CANDIDATES.get(inst.asset_class, []):
        if sym == series.symbol:
            continue
        try:
            s = data_engine.load_series(db, sym, series.timeframe, allow_demo=series.is_demo,
                                        start_ts=int(series.ts[0]), end_ts=int(series.ts[-1]))
        except DataUnavailableError:
            continue
        if s.is_demo == series.is_demo and len(s) > 300:
            out[sym] = s
    return out


def _seeds_from_hypotheses(hyps: list[hypothesis_generator.HypothesisResult], aux: dict, rng_seed: int,
                           allowed_families: set[str] | None) -> list[tuple[genetic_search.Genome, str | None, bool]]:
    import random

    rng = random.Random(rng_seed)
    seeds: list[tuple[genetic_search.Genome, str | None, bool]] = []
    for h in hyps:
        if not h.significant:
            continue
        for fam_name in h.families:
            fam = FAMILIES.get(fam_name)
            if fam is None or not fam.available or (allowed_families and fam_name not in allowed_families):
                continue
            params = fam.sample(rng)
            for k, v in h.param_hints.items():
                if isinstance(v, list) and len(v) == 2:
                    prm = next((p for p in fam.all_params if p.name == k), None)
                    if prm:
                        params[k] = prm.clip(rng.uniform(min(v), max(v)))
                elif k == "aux_symbol" or any(p.name == k for p in fam.all_params):
                    params[k] = v
            if fam.needs_aux and params.get("aux_symbol") not in aux:
                continue
            seeds.append((genetic_search.Genome(fam_name, params), h.id, False))
    families_seeded = {g.family for g, _, _ in seeds}
    if len(families_seeded) < 2:
        # Exploratory seeds: no significant hypothesis backs them; they face the same
        # gates and every evaluation counts as a trial in the deflated Sharpe.
        for fam in FAMILIES.values():
            if not fam.available or fam.name in families_seeded:
                continue
            if allowed_families and fam.name not in allowed_families:
                continue
            params = fam.sample(rng)
            if fam.needs_aux:
                if not aux:
                    continue
                params["aux_symbol"] = sorted(aux)[0]
            seeds.append((genetic_search.Genome(fam.name, params), None, True))
    return seeds


def _failed_memory(db: Session, symbol: str, timeframe: str) -> list[Strategy]:
    return db.execute(select(Strategy).where(Strategy.symbol == symbol, Strategy.timeframe == timeframe,
                                             Strategy.status.in_(["rejected", "retired"]))).scalars().all()


def evaluate_candidate(series: CandleSeries, family: str, params: dict, split, ctx: dict, regimes: np.ndarray,
                       config: BacktestConfig, budget: dict, n_trials: int) -> dict:
    """Full validation battery for one parameter set. Pure computation (no DB)."""
    fam = FAMILIES[family]
    tr = evaluate_segment(series, family, params, split.train, ctx=ctx, config=config, regimes=regimes)
    va = evaluate_segment(series, family, params, split.validation, ctx=ctx, config=config, regimes=regimes)
    te = evaluate_segment(series, family, params, split.test, ctx=ctx, config=config, regimes=regimes)
    oos_trades = va.trades + te.trades
    wf = anchored_reoptimization(series, fam, 0, len(series), n_windows=budget["wf_folds"], budget=budget["wf_budget"],
                                 ctx=ctx, config=config, fixed={"aux_symbol": params["aux_symbol"]} if "aux_symbol" in params else None)
    consistency = fixed_params_consistency(series, family, params, split.validation[0], len(series), 4, ctx, config)
    mc = monte_carlo.simulate([t["r_multiple"] for t in oos_trades], config.risk_per_trade, runs=budget["mc_runs"])
    dsr = OD.deflated_sharpe([t["r_multiple"] for t in te.trades + va.trades], n_trials)
    oos_seg = (split.validation[0], len(series))

    def eval_oos(p):
        return evaluate_segment(series, family, p, oos_seg, ctx=ctx, config=config).metrics

    sens = OD.parameter_sensitivity(eval_oos, fam.all_params, params, n_neighbours=8)
    stress = evaluate_segment(series, family, params, oos_seg, ctx=ctx, config=config,
                              cost_overrides={"spread_multiplier": 2.0,
                                              "slippage_ticks": (config.cost.slippage_ticks if config.cost else 1.0) * 2,
                                              "slippage_atr_frac": (config.cost.slippage_atr_frac if config.cost else 0.02) * 2})
    oos_full = evaluate_segment(series, family, params, oos_seg, ctx=ctx, config=config, regimes=regimes)
    reg = regime_breakdown(oos_trades)
    eligible = [v for v in reg.values() if v["trades"] >= 5]
    breadth = sum(1 for v in eligible if v["expectancy_r"] > 0) / len(eligible) if eligible else 0.0
    ev = {
        "is": tr.metrics, "validation": va.metrics, "test": te.metrics, "oos": oos_full.metrics,
        "walk_forward": wf, "wf_consistency": consistency, "monte_carlo": mc, "deflated_sharpe": dsr,
        "sensitivity": sens, "cost_stress": stress.metrics, "regime_performance": reg,
        "regime_breadth": round(breadth, 4), "degradation": OD.degradation(tr.metrics, oos_full.metrics),
    }
    ev["_trades_oos"] = oos_full.trades
    ev["_trades_is"] = tr.trades
    return ev


def _compact(m: dict) -> dict:
    keep = ("total_trades", "net_profit", "net_return", "win_rate", "profit_factor", "expectancy", "expectancy_r",
            "max_drawdown", "sharpe", "sortino", "calmar", "recovery_factor", "reliable", "ambiguous_share",
            "total_commission", "total_spread_cost", "avg_holding_hours", "max_consecutive_losses", "long", "short")
    return {k: m.get(k) for k in keep}


def run_discovery(db: Session, run: ResearchRun, *, progress: Callable[[float, str], None] | None = None,
                  should_stop: Callable[[], bool] | None = None) -> dict:
    t0 = time.time()
    budget = {**DEFAULT_BUDGET, **(run.budget or {})}
    goal = run.parsed_goal or {}
    allowed = set(goal.get("families") or []) or None
    prog = progress or (lambda p, m: None)

    prog(0.02, "loading data")
    series = data_engine.load_series(db, run.symbol, run.timeframe, limit=int(budget["bars"]))
    if len(series) < 800:
        raise DataUnavailableError(f"Only {len(series)} bars of {run.symbol} {run.timeframe}; research needs >= 800.")
    qc = data_engine.quality_check(series)
    data_engine.save_quality_report(db, series, qc)
    run.data_source = {"provider": series.provider, "bars": len(series), "first_ts": int(series.ts[0]),
                       "last_ts": int(series.ts[-1]), "is_demo": series.is_demo, "quality_score": qc["score"]}
    if qc["blocking"]:
        raise DataUnavailableError(f"Data Integrity Monitor blocked research: quality {qc['score']} – {qc['issues']}")

    split = chrono_split(len(series))
    train_series = series.slice(*split.train)
    prog(0.06, "calibrating regime model on training data")
    regime_params = regime_engine.calibrate(train_series)
    regimes, _, _ = regime_engine.classify(series, regime_params)
    if goal.get("regimes"):
        # Autopilot: restrict trading to requested regimes (labels are causal).
        allowed_regimes = set(goal["regimes"])
    else:
        allowed_regimes = None

    prog(0.10, "testing hypotheses on training data")
    aux = _load_aux(db, series)
    aux_train = {k: v.slice(0, int(np.searchsorted(v.ts, train_series.ts[-1], side="right"))) for k, v in aux.items()}
    hyps = hypothesis_generator.generate(train_series, aux_train)
    for h in hyps:
        db.add(Hypothesis(id=h.id, research_run_id=run.id, kind=h.kind, symbol=series.symbol, timeframe=series.timeframe,
                          statement=h.statement, statistic=h.statistic, p_value=h.p_value, effect=h.effect,
                          significant=h.significant, status="significant" if h.significant else "rejected_statistically",
                          details=h.to_dict()))
    db.flush()
    feats = feature_discovery.discover(train_series)

    cfg = BacktestConfig(initial_capital=float(goal.get("capital", 10_000)),
                         risk_per_trade=float(goal.get("risk_per_trade", 0.005)))
    seeds = _seeds_from_hypotheses(hyps, aux, rng_seed=int(secrets.token_hex(2), 16) if not run.id else sum(map(ord, run.id)) % 10_000, allowed_families=allowed)
    if not seeds:
        raise DataUnavailableError("No testable families for this goal/data (cross-market families need stored data "
                                   "for a related symbol).")
    seed_meta = {g.dna: (hid, explo) for g, hid, explo in seeds}

    def ctx_for(params: dict) -> dict:
        sym = params.get("aux_symbol")
        return {"aux": aux.get(sym)} if sym else {}

    regime_mask = None
    if allowed_regimes:
        regime_mask = np.array([lab in allowed_regimes for lab in regimes])

    objective = goal.get("objective", "balanced")

    def evaluate(g: genetic_search.Genome):
        res = evaluate_segment(series, g.family, g.params, split.train, ctx=ctx_for(g.params), config=cfg,
                               regimes=regimes)
        trades = res.trades
        m = res.metrics
        if regime_mask is not None:
            trades = [t for t in trades if regime_mask[split.train[0] + t["signal_bar"]]]
            rs = np.array([t["r_multiple"] for t in trades]) if trades else np.array([])
            m = {**m, "total_trades": len(trades), "expectancy_r": float(rs.mean()) if rs.size else None,
                 "r_std": float(rs.std(ddof=1)) if rs.size > 1 else None}
        f = fitness(m)
        if objective == "low_drawdown":
            f -= 10.0 * (m.get("max_drawdown") or 0)
        return f, {"total_trades": m.get("total_trades"), "expectancy_r": m.get("expectancy_r"),
                   "max_drawdown": m.get("max_drawdown")}

    ga_cfg = genetic_search.GAConfig(population=int(budget["population"]), generations=int(budget["generations"]),
                                     max_evaluations=int(budget["max_evaluations"]),
                                     max_seconds=float(budget["max_seconds"]) * 0.6, seed=sum(map(ord, run.id)) % 1000)
    failed = _failed_memory(db, series.symbol, series.timeframe)
    failed_dna = {s.dna_hash for s in failed}
    prog(0.15, f"genetic search over {len({g.family for g, _, _ in seeds})} families")
    ga = genetic_search.run([g for g, _, _ in seeds], evaluate, ga_cfg, failed_dna,
                            progress=lambda p, m: prog(0.15 + 0.45 * p, m), should_stop=should_stop)
    n_trials = max(1, ga["evaluations"])

    # Pick diverse candidates, skipping ideas that match known failures.
    picked: list[genetic_search.Genome] = []
    skipped_known_failures = 0
    for g in ga["ranked"]:
        if len(picked) >= int(budget["candidates"]):
            break
        if (g.raw_fitness or -1) <= 0:
            continue
        vec = g.vector
        if any(dna_similarity(g.family, vec, f.family, f.dna_vector) > 0.95 for f in failed):
            skipped_known_failures += 1
            continue
        if any(dna_similarity(g.family, vec, p.family, p.vector) > 0.85 for p in picked):
            continue
        picked.append(g)

    results = []
    for i, g in enumerate(picked):
        if should_stop and should_stop():
            break
        prog(0.62 + 0.35 * i / max(1, len(picked)), f"validating candidate {i + 1}/{len(picked)} ({g.family})")
        ev = evaluate_candidate(series, g.family, g.params, split, ctx_for(g.params), regimes, cfg, budget, n_trials)
        status, reasons = scoring.gate(ev)
        total, breakdown = scoring.score(ev)
        sid = f"STR-{secrets.token_hex(4).upper()}"
        hyp_id, exploratory = seed_meta.get(g.dna, (None, True))
        aut = None
        if status != "validated":
            def eval_oos(p, g=g):
                return evaluate_segment(series, g.family, p, (split.validation[0], len(series)),
                                        ctx=ctx_for(g.params), config=cfg).metrics
            frag = AU.per_param_fragility(eval_oos, g.family, g.params) if status == "rejected" else None
            aut = AU.autopsy(ev, ev["_trades_oos"], ev["_trades_is"], qc, frag, series.is_demo)
        strat = Strategy(id=sid, name=f"{FAMILIES[g.family].title} · {series.symbol} {series.timeframe}",
                         family=g.family, symbol=series.symbol, timeframe=series.timeframe, status=status,
                         is_demo=series.is_demo, dna_hash=dna_hash(g.family, g.params),
                         dna_vector=dna_vector(g.family, g.params), hypothesis_id=hyp_id, research_run_id=run.id,
                         current_version=1, score=total,
                         risk_score=round(min(100.0, (ev["oos"].get("max_drawdown") or 0) * 500
                                              + (ev["monte_carlo"].get("max_dd_p95") or 0) * 300), 1))
        db.add(strat)
        db.flush()
        metrics = {k: (_compact(v) if k in ("is", "validation", "test", "oos", "cost_stress") else v)
                   for k, v in ev.items() if not k.startswith("_")}
        metrics["exploratory"] = exploratory
        metrics["description"] = describe(g.family, g.params)
        db.add(StrategyVersion(strategy_id=sid, version=1, params=g.params, data_range=split.to_dict(series),
                               metrics=metrics, score_breakdown=breakdown, failure_reasons=reasons, autopsy=aut,
                               regime_performance=ev["regime_performance"]))
        db.flush()
        results.append({"strategy_id": sid, "family": g.family, "status": status, "score": total, "reasons": reasons})
        notify = status == "validated"
        emit(db, "research", f"Strategy {status}: {strat.name}", "; ".join(reasons[:2]) if reasons else
             f"score {total}", severity="info" if notify else "warning", notify=True,
             details={"strategy_id": sid, "status": status})

    summary = {
        "hypotheses_tested": len(hyps), "hypotheses_significant": sum(h.significant for h in hyps),
        "feature_discovery": feats[:12], "ga": {k: v for k, v in ga.items() if k != "ranked"},
        "candidates_validated": len(results), "skipped_known_failures": skipped_known_failures,
        "results": results, "split": split.to_dict(series), "regime_model": regime_engine.model_version(regime_params),
        "counts": {s: sum(1 for r in results if r["status"] == s) for s in ("validated", "rejected", "inconclusive")},
        "honesty_note": ("Significant hypotheses are statistical observations on training data; only strategies "
                         "that pass every out-of-sample gate are marked validated."),
    }
    run.evaluations = ga["evaluations"]
    run.summary = summary
    run.duration_s = round(time.time() - t0, 2)
    return summary
