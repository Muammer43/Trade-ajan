"""Monte Carlo robustness: resampling the realised trade sequence.

Two procedures over R-multiples (independent of position size):
* shuffle   – same trades, random order -> distribution of max drawdown;
* bootstrap – trades drawn with replacement -> distribution of total return.
Returns are compounded at the configured risk per trade.
"""
from __future__ import annotations

import numpy as np


def simulate(r_multiples: list[float], risk_per_trade: float = 0.005, runs: int = 1000, seed: int = 42,
             ruin_drawdown: float = 0.10) -> dict:
    rs = np.asarray(r_multiples, dtype=float)
    n = rs.size
    if n < 10:
        return {"runs": 0, "reliable": False, "note": f"only {n} trades; Monte Carlo needs >= 10"}
    rng = np.random.default_rng(seed)
    final = np.empty(runs)
    mdd = np.empty(runs)
    for k in range(runs):
        sample = rng.choice(rs, size=n, replace=True) if k % 2 else rng.permutation(rs)
        eq = np.cumprod(1 + sample * risk_per_trade)
        peak = np.maximum.accumulate(np.concatenate([[1.0], eq]))[1:]
        mdd[k] = float(((peak - eq) / peak).max())
        final[k] = eq[-1] - 1
    return {
        "runs": runs, "trades": int(n), "reliable": n >= 30,
        "return_p05": round(float(np.quantile(final, 0.05)), 6),
        "return_median": round(float(np.median(final)), 6),
        "return_p95": round(float(np.quantile(final, 0.95)), 6),
        "prob_loss": round(float((final < 0).mean()), 4),
        "max_dd_median": round(float(np.median(mdd)), 6),
        "max_dd_p95": round(float(np.quantile(mdd, 0.95)), 6),
        "prob_dd_exceeds_limit": round(float((mdd > ruin_drawdown).mean()), 4),
        "dd_limit": ruin_drawdown,
    }
