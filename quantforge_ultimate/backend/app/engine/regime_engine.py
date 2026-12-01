"""Market regime detection with calibrated thresholds, confidence and measured accuracy.

The "model" is a set of quantile thresholds calibrated on a past window.
Labels are assigned causally. Accuracy is measured *out-of-sample* by checking
whether the label at t is consistent with what actually happened over the
next ``horizon`` bars (trend labels -> higher forward efficiency, volatility
labels -> forward volatility on the predicted side of the median) and is
compared to a label-permutation baseline, so a meaningless classifier scores
~0 skill.
"""
from __future__ import annotations

import hashlib
import json
import time

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine import features as F
from app.models.entities import RegimeModel
from app.providers.base import CandleSeries

REGIMES = [
    "strong_trend", "weak_trend", "sideways", "high_volatility", "low_volatility",
    "volatility_expansion", "volatility_contraction", "unstable", "transition",
]
TREND_LABELS = {"strong_trend", "weak_trend"}
HIGHVOL_LABELS = {"high_volatility", "unstable", "volatility_expansion"}
LOWVOL_LABELS = {"low_volatility", "volatility_contraction"}

TREND_N, ER_N, VOL_N, DV_SHORT, DV_LONG = 48, 24, 24, 12, 48


def _raw_features(series: CandleSeries) -> dict[str, np.ndarray]:
    c = series.close
    return {
        "t": np.abs(F.trend_tstat(c, TREND_N)),
        "dir": np.sign(F.trend_tstat(c, TREND_N)),
        "er": F.efficiency_ratio(c, ER_N),
        "v": F.realized_vol(c, VOL_N),
        "dv": F.vol_ratio(c, DV_SHORT, DV_LONG),
    }


def calibrate(series: CandleSeries) -> dict:
    f = _raw_features(series)

    def q(name: str, p: float) -> float:
        arr = f[name][np.isfinite(f[name])]
        if arr.size < 50:
            raise ValueError("not enough data to calibrate regime model (need >= ~100 bars)")
        return float(np.quantile(arr, p))

    params = {
        "t50": q("t", 0.5), "t80": q("t", 0.8), "er60": q("er", 0.6), "er50": q("er", 0.5),
        "v20": q("v", 0.2), "v50": q("v", 0.5), "v80": q("v", 0.8), "v95": q("v", 0.95),
        "dv15": q("dv", 0.15), "dv85": q("dv", 0.85),
        "t_iqr": q("t", 0.75) - q("t", 0.25) + 1e-9, "v_iqr": q("v", 0.75) - q("v", 0.25) + 1e-12,
        "dv_iqr": q("dv", 0.75) - q("dv", 0.25) + 1e-9,
        "calibrated_on": {"symbol": series.symbol, "timeframe": series.timeframe, "bars": len(series),
                          "first_ts": int(series.ts[0]), "last_ts": int(series.ts[-1])},
    }
    return params


def model_version(params: dict) -> str:
    blob = json.dumps({k: round(v, 10) for k, v in params.items() if isinstance(v, float)}, sort_keys=True)
    return "RM-" + hashlib.sha1(blob.encode()).hexdigest()[:10]


def _squash(x: float) -> float:
    return float(1 - np.exp(-max(0.0, x)))


def classify(series: CandleSeries, params: dict) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Returns (labels[str], confidence[0..1], trend_direction[-1,0,1]) per bar."""
    f = _raw_features(series)
    n = len(series)
    labels = np.array(["unknown"] * n, dtype=object)
    conf = np.zeros(n)
    p = params
    for i in range(n):
        t, er, v, dv = f["t"][i], f["er"][i], f["v"][i], f["dv"][i]
        if not (np.isfinite(t) and np.isfinite(er) and np.isfinite(v) and np.isfinite(dv)):
            continue
        if v > p["v95"] and er < p["er50"]:
            lab, m = "unstable", (v - p["v95"]) / p["v_iqr"]
        elif t > p["t80"] and er > p["er60"]:
            lab, m = "strong_trend", (t - p["t80"]) / p["t_iqr"]
        elif dv > p["dv85"]:
            lab, m = "volatility_expansion", (dv - p["dv85"]) / p["dv_iqr"]
        elif v > p["v80"]:
            lab, m = "high_volatility", (v - p["v80"]) / p["v_iqr"]
        elif t > p["t50"]:
            lab, m = "weak_trend", min(t - p["t50"], p["t80"] - t) / p["t_iqr"]
        elif dv < p["dv15"]:
            lab, m = "volatility_contraction", (p["dv15"] - dv) / p["dv_iqr"]
        elif v < p["v20"]:
            lab, m = "low_volatility", (p["v20"] - v) / p["v_iqr"]
        else:
            lab, m = "sideways", (p["t50"] - t) / p["t_iqr"]
        labels[i] = lab
        conf[i] = 0.35 + 0.6 * _squash(2.0 * m)
    # Transition: the label flipped at least twice in the last 4 bars.
    for i in range(4, n):
        window = labels[i - 3:i + 1]
        flips = sum(1 for a, b in zip(window[:-1], window[1:]) if a != b)
        if flips >= 2 and labels[i] != "unknown":
            labels[i] = "transition"
            conf[i] = min(conf[i], 0.3)
    return labels, conf, np.nan_to_num(f["dir"])


def _forward_truth(series: CandleSeries, params: dict, horizon: int) -> tuple[np.ndarray, np.ndarray]:
    c = series.close
    n = len(c)
    fwd_er = np.full(n, np.nan)
    fwd_v = np.full(n, np.nan)
    r = F.log_returns(c)
    for i in range(n - horizon):
        seg = c[i:i + horizon + 1]
        path = np.abs(np.diff(seg)).sum()
        fwd_er[i] = abs(seg[-1] - seg[0]) / path if path > 0 else np.nan
        fwd_v[i] = np.std(r[i + 1:i + horizon + 1], ddof=1)
    return fwd_er, fwd_v


def _correct(labels: np.ndarray, fwd_er: np.ndarray, fwd_v: np.ndarray, params: dict) -> tuple[int, int]:
    ok = tot = 0
    for lab, e, v in zip(labels, fwd_er, fwd_v):
        if not (np.isfinite(e) and np.isfinite(v)) or lab in ("unknown", "transition"):
            continue
        if lab in TREND_LABELS:
            hit = e > params["er50"]
        elif lab == "sideways":
            hit = e <= params["er50"]
        elif lab in HIGHVOL_LABELS:
            hit = v > params["v50"]
        elif lab in LOWVOL_LABELS:
            hit = v <= params["v50"]
        else:
            continue
        tot += 1
        ok += int(hit)
    return ok, tot


def evaluate_accuracy(series: CandleSeries, params: dict, horizon: int = 24, seed: int = 1) -> dict:
    labels, conf, _ = classify(series, params)
    fwd_er, fwd_v = _forward_truth(series, params, horizon)
    ok, tot = _correct(labels, fwd_er, fwd_v, params)
    if tot < 30:
        return {"accuracy": None, "samples": tot, "reliable": False, "note": "too few labelled bars"}
    rng = np.random.default_rng(seed)
    base = []
    valid = np.array([lab not in ("unknown", "transition") for lab in labels])
    for _ in range(20):
        perm = labels.copy()
        idx = np.where(valid)[0]
        perm[idx] = rng.permutation(perm[idx])
        b_ok, b_tot = _correct(perm, fwd_er, fwd_v, params)
        base.append(b_ok / max(b_tot, 1))
    acc = ok / tot
    baseline = float(np.mean(base))
    counts = {lab: int(np.sum(labels == lab)) for lab in REGIMES}
    return {"accuracy": round(acc, 4), "baseline": round(baseline, 4), "skill": round(acc - baseline, 4),
            "samples": tot, "reliable": tot >= 200, "horizon_bars": horizon, "label_counts": counts}


# ----------------------------------------------------------------- persistence
def active_model(db: Session, symbol: str, timeframe: str) -> RegimeModel | None:
    return db.execute(select(RegimeModel).where(RegimeModel.symbol == symbol, RegimeModel.timeframe == timeframe,
                                                RegimeModel.active.is_(True))
                      .order_by(RegimeModel.created_at.desc()).limit(1)).scalar_one_or_none()


def fit_and_store(db: Session, series: CandleSeries, calib_fraction: float = 0.6) -> RegimeModel:
    """Calibrate on the first part, measure accuracy on the unseen remainder."""
    n = len(series)
    cut = int(n * calib_fraction)
    params = calibrate(series.slice(0, cut))
    acc = evaluate_accuracy(series.slice(max(0, cut - 100), n), params)
    version = model_version(params)
    for old in db.execute(select(RegimeModel).where(RegimeModel.symbol == series.symbol,
                                                    RegimeModel.timeframe == series.timeframe)).scalars():
        old.active = False
    row = RegimeModel(symbol=series.symbol, timeframe=series.timeframe, version=version, params=params,
                      accuracy=acc.get("accuracy"), accuracy_history=[{"ts": time.time(), **acc}],
                      trust=1.0 if (acc.get("skill") or 0) > 0 else 0.5, active=True)
    db.add(row)
    db.flush()
    return row


def current_regime(db: Session, series: CandleSeries) -> dict:
    model = active_model(db, series.symbol, series.timeframe)
    if model is None:
        model = fit_and_store(db, series)
    labels, conf, direction = classify(series, model.params)
    i = len(series) - 1
    label = str(labels[i])
    confidence = float(conf[i]) * float(model.trust)
    hist_start = max(0, i - 200)
    timeline = []
    prev = None
    for j in range(hist_start, i + 1):
        if labels[j] != prev:
            timeline.append({"ts": int(series.ts[j]), "regime": str(labels[j]), "confidence": round(float(conf[j]), 3)})
            prev = labels[j]
    return {
        "symbol": series.symbol, "timeframe": series.timeframe, "regime": label,
        "confidence": round(confidence, 3), "raw_confidence": round(float(conf[i]), 3),
        "trend_direction": int(direction[i]), "model_version": model.version, "model_trust": model.trust,
        "model_accuracy": model.accuracy, "as_of_ts": int(series.ts[i]), "timeline": timeline,
        "low_confidence": confidence < 0.5, "is_demo": series.is_demo,
    }
