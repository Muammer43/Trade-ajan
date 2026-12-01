"""Strategy Autopsy: why did a strategy fail? Every statement is computed from its trades."""
from __future__ import annotations

import random
from collections import Counter, defaultdict

import numpy as np

from app.engine.strategy_engine import FAMILIES


def _by(trades: list[dict], key) -> dict:
    g: dict = defaultdict(list)
    for t in trades:
        g[key(t)].append(t["r_multiple"])
    return {k: {"trades": len(v), "expectancy_r": round(float(np.mean(v)), 4)} for k, v in g.items()}


def per_param_fragility(evaluate, family: str, params: dict, seed: int = 5) -> list[dict]:
    rng = random.Random(seed)
    base = evaluate(params)
    base_er = base.get("expectancy_r") or 0.0
    out = []
    for prm in FAMILIES[family].all_params:
        ers = []
        for _ in range(2):
            p2 = dict(params)
            p2[prm.name] = prm.mutate(params[prm.name], rng, 0.15)
            m = evaluate(p2)
            if m.get("total_trades", 0) >= 5:
                ers.append(m.get("expectancy_r") or 0.0)
        if ers:
            delta = float(np.mean(ers)) - base_er
            out.append({"param": prm.name, "value": params[prm.name], "expectancy_change_r": round(delta, 4),
                        "sign_flip": any(np.sign(e) != np.sign(base_er) for e in ers)})
    out.sort(key=lambda r: abs(r["expectancy_change_r"]), reverse=True)
    return out


def autopsy(ev: dict, trades_oos: list[dict], trades_is: list[dict], data_quality: dict | None,
            fragility: list[dict] | None, is_demo: bool) -> dict:
    report: dict = {}
    trades = trades_oos or trades_is
    regimes = _by(trades, lambda t: t.get("regime") or "unknown")
    worst = [(k, v) for k, v in regimes.items() if v["trades"] >= 5]
    report["regime_performance"] = regimes
    report["worst_regime"] = min(worst, key=lambda kv: kv[1]["expectancy_r"])[0] if worst else None
    stops = [t for t in trades if t["exit_reason"] in ("stop", "stop_gap")]
    report["stop_exit_share"] = round(len(stops) / len(trades), 4) if trades else None
    report["stop_losses_by_hour_utc"] = dict(Counter(t["hour"] for t in stops).most_common(5))
    report["stop_losses_by_side"] = dict(Counter(t["side"] for t in stops))
    report["gap_stop_share"] = round(sum(1 for t in stops if t["exit_reason"] == "stop_gap") / len(stops), 4) if stops else 0.0
    gross = sum(t["gross_pnl"] for t in trades)
    costs = sum(t["commission"] + t.get("spread_cost", 0.0) for t in trades)
    report["costs_total"] = round(costs, 2)
    report["gross_pnl_before_costs"] = round(gross + sum(t.get("spread_cost", 0.0) for t in trades), 2)
    report["net_pnl"] = round(sum(t["pnl"] for t in trades), 2)
    report["cost_killed_edge"] = bool(report["gross_pnl_before_costs"] > 0 and report["net_pnl"] <= 0)
    wf = ev.get("walk_forward", {}).get("folds") or []
    first_bad = next((f for f in wf if (f.get("oos_expectancy_r") or 0) <= 0), None)
    report["first_failing_period"] = first_bad
    report["fragile_parameters"] = [f for f in (fragility or []) if f["sign_flip"]][:5]
    stat_reasons, data_reasons = [], []
    deg = ev.get("degradation", {}).get("ratio")
    if deg is not None and deg < 0.3:
        stat_reasons.append(f"in-sample edge did not carry out-of-sample (OOS/IS expectancy ratio {deg})")
    dsr = ev.get("deflated_sharpe", {}).get("dsr")
    if dsr is not None and dsr < 0.8:
        stat_reasons.append(f"deflated Sharpe {dsr}: result is consistent with selection luck across trials")
    if (ev.get("oos", {}).get("total_trades") or 0) < 30:
        stat_reasons.append("too few out-of-sample trades")
    if is_demo:
        data_reasons.append("evaluated on synthetic DEMO data")
    if data_quality and data_quality.get("score", 100) < 80:
        data_reasons.append(f"data quality score {data_quality.get('score')}: {', '.join(data_quality.get('issues', [])[:3])}")
    amb = ev.get("oos", {}).get("ambiguous_share") or 0
    if amb > 0.15:
        data_reasons.append(f"{amb:.0%} of trades had stop and target in the same bar (needs intrabar data)")
    report["statistical_causes"] = stat_reasons
    report["data_causes"] = data_reasons
    report["primary_cause"] = ("data" if data_reasons and not stat_reasons else
                               "costs" if report["cost_killed_edge"] else
                               "statistical" if stat_reasons else "performance")
    return report
