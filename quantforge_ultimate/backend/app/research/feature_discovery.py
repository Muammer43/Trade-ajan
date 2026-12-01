"""Feature discovery: which causal features carry information about forward returns
(direction) or forward volatility (magnitude) on the TRAINING segment."""
from __future__ import annotations

import numpy as np

from app.engine import features as F
from app.providers.base import CandleSeries
from app.research import stats as S


def candidate_features(series: CandleSeries) -> dict[str, np.ndarray]:
    c = series.close
    bear, bull = F.sweep_signals(series.high, series.low, c, 20)
    feats = {
        "zscore_20": F.zscore(c, 20),
        "zscore_60": F.zscore(c, 60),
        "trend_t_24": F.trend_tstat(c, 24),
        "trend_t_96": F.trend_tstat(c, 96),
        "efficiency_24": F.efficiency_ratio(c, 24),
        "vol_ratio_12_96": F.vol_ratio(c, 12, 96),
        "vol_pct_200": F.percentile_rank(F.realized_vol(c, 24), 200),
        "sweep_bias_20": bull.astype(float) - bear.astype(float),
        "ret_1": F.log_returns(c),
    }
    if series.has_volume:
        feats["volume_z_48"] = F.volume_z(series.volume, 48)
    return feats


def discover(series: CandleSeries, horizon: int = 6) -> list[dict]:
    c = series.close
    fwd = np.full(len(c), np.nan)
    fwd[:-horizon] = np.log(c[horizon:] / c[:-horizon])
    idx = S.thin_events(np.arange(len(c) - horizon), horizon)  # non-overlapping samples
    rows = []
    for name, x in candidate_features(series).items():
        for target, y in (("direction", fwd), ("magnitude", np.abs(fwd))):
            rho, p, n = S.spearman(x[idx], y[idx])
            rows.append({"feature": name, "target": target, "spearman": round(rho, 4), "p_value": round(p, 6), "n": n})
    passed = S.benjamini_hochberg([r["p_value"] for r in rows])
    for r, ok in zip(rows, passed):
        r["significant"] = bool(ok)
    rows.sort(key=lambda r: r["p_value"])
    return rows
