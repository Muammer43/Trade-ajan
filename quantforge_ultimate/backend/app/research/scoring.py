"""Multi-dimensional strategy score and acceptance gate.

A strategy is VALIDATED only when every hard gate passes on data it was not
optimised on. Insufficient evidence -> INCONCLUSIVE (not rejected, not
accepted). The score ranks validated candidates; win rate is deliberately not
a component.
"""
from __future__ import annotations

import math

DEFAULT_WEIGHTS = {
    "oos_expectancy": 0.20, "profit_factor": 0.10, "drawdown": 0.12, "sharpe": 0.08, "sortino": 0.05,
    "trade_count": 0.08, "walk_forward": 0.12, "monte_carlo": 0.10, "parameter_stability": 0.07,
    "regime_breadth": 0.04, "cost_robustness": 0.04,
}

DEFAULT_GATES = {
    "min_oos_trades": 30,
    "min_oos_expectancy_r": 0.05,
    "min_oos_profit_factor": 1.1,
    "max_oos_drawdown": 0.15,
    "min_walk_forward_positive_share": 0.5,
    "max_mc_prob_loss": 0.35,
    "min_parameter_stable_share": 0.5,
    "min_deflated_sharpe": 0.80,
    "cost_stress_must_stay_positive": True,
}


def _clip01(x: float | None) -> float:
    if x is None or not math.isfinite(x):
        return 0.0
    return max(0.0, min(1.0, x))


def score(ev: dict, weights: dict | None = None) -> tuple[float, dict]:
    w = {**DEFAULT_WEIGHTS, **(weights or {})}
    oos = ev.get("oos", {})
    comps = {
        "oos_expectancy": _clip01(((oos.get("expectancy_r") or 0) + 0.1) / 0.5),
        "profit_factor": _clip01(((oos.get("profit_factor") or 0) - 0.8) / 1.2),
        "drawdown": _clip01(1 - (oos.get("max_drawdown") or 1) / 0.2),
        "sharpe": _clip01(((oos.get("sharpe") or 0) + 0.5) / 2.5),
        "sortino": _clip01(((oos.get("sortino") or 0) + 0.5) / 3.5),
        "trade_count": _clip01((oos.get("total_trades") or 0) / 100),
        "walk_forward": _clip01(ev.get("walk_forward", {}).get("positive_folds_share")),
        "monte_carlo": _clip01(1 - (ev.get("monte_carlo", {}).get("prob_loss") or 1)),
        "parameter_stability": _clip01(ev.get("sensitivity", {}).get("stable_share")),
        "regime_breadth": _clip01(ev.get("regime_breadth")),
        "cost_robustness": _clip01(((ev.get("cost_stress", {}).get("expectancy_r") or -1) + 0.1) / 0.4),
    }
    total = sum(w[k] * comps[k] for k in comps) / sum(w.values())
    return round(total * 100, 2), {k: round(v, 4) for k, v in comps.items()}


def gate(ev: dict, gates: dict | None = None) -> tuple[str, list[str]]:
    """Returns (status, reasons). status in validated | rejected | inconclusive."""
    g = {**DEFAULT_GATES, **(gates or {})}
    oos = ev.get("oos", {})
    reasons: list[str] = []
    inconclusive: list[str] = []
    n = oos.get("total_trades") or 0
    if n < g["min_oos_trades"]:
        inconclusive.append(f"only {n} out-of-sample trades (< {g['min_oos_trades']})")
    er = oos.get("expectancy_r")
    if er is None or er < g["min_oos_expectancy_r"]:
        reasons.append(f"OOS expectancy {er}R below {g['min_oos_expectancy_r']}R after costs")
    pf = oos.get("profit_factor")
    if pf is not None and pf < g["min_oos_profit_factor"]:
        reasons.append(f"OOS profit factor {pf} < {g['min_oos_profit_factor']}")
    dd = oos.get("max_drawdown")
    if dd is not None and dd > g["max_oos_drawdown"]:
        reasons.append(f"OOS max drawdown {dd:.1%} > {g['max_oos_drawdown']:.0%}")
    wf = ev.get("walk_forward", {}).get("positive_folds_share")
    if wf is not None and wf < g["min_walk_forward_positive_share"]:
        reasons.append(f"walk-forward: only {wf:.0%} of folds profitable")
    mc = ev.get("monte_carlo", {}).get("prob_loss")
    if mc is not None and mc > g["max_mc_prob_loss"]:
        reasons.append(f"Monte Carlo probability of loss {mc:.0%} > {g['max_mc_prob_loss']:.0%}")
    st = ev.get("sensitivity", {}).get("stable_share")
    if st is not None and st < g["min_parameter_stable_share"]:
        reasons.append(f"fragile parameters: only {st:.0%} of neighbours profitable")
    dsr = ev.get("deflated_sharpe", {}).get("dsr")
    if dsr is not None and dsr < g["min_deflated_sharpe"]:
        reasons.append(f"deflated Sharpe {dsr} < {g['min_deflated_sharpe']} given the number of trials")
    if g["cost_stress_must_stay_positive"]:
        cs = ev.get("cost_stress", {}).get("expectancy_r")
        if cs is not None and cs <= 0:
            reasons.append(f"edge disappears with doubled spread/slippage (expectancy {cs}R)")
    if ev.get("is", {}).get("total_trades", 0) and (ev.get("validation", {}).get("expectancy_r") or 0) <= 0:
        reasons.append("validation segment expectancy not positive")
    if inconclusive:
        # Too little out-of-sample evidence to accept OR reject: report what was seen.
        return "inconclusive", inconclusive + [f"observed (not conclusive): {r}" for r in reasons]
    if reasons:
        return "rejected", reasons
    return "validated", []
