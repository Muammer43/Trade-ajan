"""Walk-forward analysis.

Two variants:
* ``anchored_reoptimization`` – rolling windows: optimise on window k, trade
  window k+1 with those parameters (pure out-of-sample concatenation).
* ``fixed_params_consistency`` – the final candidate's parameters evaluated on
  consecutive windows: share of profitable windows and dispersion.
"""
from __future__ import annotations

import numpy as np

from app.engine.strategy_engine import Family
from app.providers.base import CandleSeries
from app.research.parameter_optimizer import optimize
from app.research.validation import evaluate_segment, fitness


def windows(start: int, end: int, n_windows: int) -> list[tuple[int, int]]:
    size = (end - start) // n_windows
    return [(start + i * size, start + (i + 1) * size if i < n_windows - 1 else end) for i in range(n_windows)]


def fixed_params_consistency(series: CandleSeries, family: str, params: dict, start: int, end: int,
                             n_windows: int = 5, ctx: dict | None = None, config=None) -> dict:
    res = []
    for a, b in windows(start, end, n_windows):
        m = evaluate_segment(series, family, params, (a, b), ctx=ctx, config=config).metrics
        res.append({"start": int(series.ts[a]), "end": int(series.ts[b - 1]), "trades": m["total_trades"],
                    "expectancy_r": m["expectancy_r"], "net_return": m["net_return"]})
    traded = [w for w in res if w["trades"] > 0]
    prof = [w for w in traded if (w["expectancy_r"] or 0) > 0]
    ers = [w["expectancy_r"] for w in traded]
    return {"windows": res, "profitable_share": round(len(prof) / n_windows, 4),
            "expectancy_r_std": round(float(np.std(ers)), 4) if len(ers) > 1 else None}


def anchored_reoptimization(series: CandleSeries, family: Family, start: int, end: int, n_windows: int = 4,
                            budget: int = 25, ctx: dict | None = None, config=None, fixed: dict | None = None,
                            seed: int = 11) -> dict:
    ws = windows(start, end, n_windows + 1)
    folds = []
    all_r: list[float] = []
    evals = 0
    for k in range(n_windows):
        train, test = ws[k], ws[k + 1]

        def obj(p, train=train):
            return fitness(evaluate_segment(series, family.name, p, train, ctx=ctx, config=config).metrics)

        best, score, ne = optimize(family, obj, budget=budget, seed=seed + k, fixed=fixed)
        evals += ne
        oos = evaluate_segment(series, family.name, best, test, ctx=ctx, config=config)
        all_r.extend(t["r_multiple"] for t in oos.trades)
        folds.append({"train_end": int(series.ts[train[1] - 1]), "test_start": int(series.ts[test[0]]),
                      "test_end": int(series.ts[test[1] - 1]), "is_score": round(score, 4),
                      "oos_trades": oos.metrics["total_trades"], "oos_expectancy_r": oos.metrics["expectancy_r"]})
    pos = sum(1 for f in folds if (f["oos_expectancy_r"] or 0) > 0)
    return {"folds": folds, "oos_trades": len(all_r),
            "oos_expectancy_r": round(float(np.mean(all_r)), 4) if all_r else None,
            "positive_folds_share": round(pos / n_windows, 4), "evaluations": evals}
