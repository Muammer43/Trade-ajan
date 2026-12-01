"""Overfitting diagnostics.

* Deflated Sharpe Ratio (Bailey & Lopez de Prado, 2014): probability that the
  observed per-trade Sharpe exceeds the maximum expected from ``n_trials``
  unskilled strategies.
* In-sample -> out-of-sample degradation of expectancy.
* Parameter sensitivity: share of perturbed neighbours that stay profitable.
* Cost sensitivity: does the edge survive doubled spread and slippage?
"""
from __future__ import annotations

import math
import random

import numpy as np

from app.research import stats as S

EULER = 0.5772156649


def deflated_sharpe(r_multiples: list[float], n_trials: int) -> dict:
    rs = np.asarray(r_multiples, dtype=float)
    n = rs.size
    if n < 10 or rs.std(ddof=1) == 0:
        return {"dsr": None, "note": "insufficient trades"}
    sr = rs.mean() / rs.std(ddof=1)
    skew = float(((rs - rs.mean()) ** 3).mean() / rs.std() ** 3)
    kurt = float(((rs - rs.mean()) ** 4).mean() / rs.std() ** 4)
    n_trials = max(1, n_trials)
    var_sr = 1.0 / (n - 1)  # variance of SR estimates across trials under the null
    if n_trials > 1:
        sr0 = math.sqrt(var_sr) * ((1 - EULER) * S.norm_ppf(1 - 1 / n_trials)
                                    + EULER * S.norm_ppf(1 - 1 / (n_trials * math.e)))
    else:
        sr0 = 0.0
    denom = math.sqrt(max(1e-12, 1 - skew * sr + (kurt - 1) / 4 * sr ** 2))
    z = (sr - sr0) * math.sqrt(n - 1) / denom
    return {"dsr": round(S.norm_cdf(z), 4), "sharpe_per_trade": round(float(sr), 4),
            "expected_max_sharpe_null": round(sr0, 4), "trials": n_trials}


def degradation(is_metrics: dict, oos_metrics: dict) -> dict:
    a = is_metrics.get("expectancy_r")
    b = oos_metrics.get("expectancy_r")
    if a is None or b is None:
        return {"ratio": None, "note": "missing trades"}
    if a <= 0:
        return {"ratio": None, "is_expectancy_r": a, "oos_expectancy_r": b, "note": "in-sample not positive"}
    return {"ratio": round(b / a, 4), "is_expectancy_r": a, "oos_expectancy_r": b}


def parameter_sensitivity(evaluate, family_params, params: dict, n_neighbours: int = 12, strength: float = 0.1,
                          seed: int = 3) -> dict:
    """``evaluate(params) -> metrics``. Perturbs every parameter by ~10% of its range."""
    rng = random.Random(seed)
    results = []
    for _ in range(n_neighbours):
        p2 = dict(params)
        for prm in family_params:
            p2[prm.name] = prm.mutate(params[prm.name], rng, strength)
        m = evaluate(p2)
        results.append(m.get("expectancy_r") if m.get("total_trades", 0) >= 5 else None)
    valid = [x for x in results if x is not None]
    if not valid:
        return {"stable_share": 0.0, "neighbours": n_neighbours, "note": "neighbours produce too few trades"}
    return {"stable_share": round(sum(x > 0 for x in valid) / n_neighbours, 4), "neighbours": n_neighbours,
            "median_expectancy_r": round(float(np.median(valid)), 4),
            "fragile": sum(x > 0 for x in valid) / n_neighbours < 0.5}
