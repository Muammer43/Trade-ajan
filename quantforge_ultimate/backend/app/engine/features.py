"""Causal feature library (numpy only).

Every function returns an array aligned with the input where element ``t``
only depends on data at indices ``<= t`` (verified by
``tests/test_lookahead.py``). Warm-up positions are NaN.
"""
from __future__ import annotations

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view


def log_returns(close: np.ndarray) -> np.ndarray:
    r = np.full(close.shape, np.nan)
    r[1:] = np.diff(np.log(np.maximum(close, 1e-12)))
    return r


def rolling_mean(x: np.ndarray, n: int) -> np.ndarray:
    out = np.full(x.shape, np.nan)
    if n <= 0 or len(x) < n:
        return out
    v = sliding_window_view(x, n)
    out[n - 1:] = v.mean(axis=1)
    return out


def rolling_std(x: np.ndarray, n: int) -> np.ndarray:
    out = np.full(x.shape, np.nan)
    if n <= 1 or len(x) < n:
        return out
    v = sliding_window_view(x, n)
    out[n - 1:] = v.std(axis=1, ddof=1)
    return out


def rolling_sum(x: np.ndarray, n: int) -> np.ndarray:
    out = np.full(x.shape, np.nan)
    if len(x) < n:
        return out
    out[n - 1:] = sliding_window_view(x, n).sum(axis=1)
    return out


def prior_high(high: np.ndarray, n: int) -> np.ndarray:
    """Highest high of the n bars BEFORE t (excludes bar t)."""
    out = np.full(high.shape, np.nan)
    if len(high) <= n:
        return out
    out[n:] = sliding_window_view(high[:-1], n).max(axis=1)
    return out


def prior_low(low: np.ndarray, n: int) -> np.ndarray:
    out = np.full(low.shape, np.nan)
    if len(low) <= n:
        return out
    out[n:] = sliding_window_view(low[:-1], n).min(axis=1)
    return out


def true_range(high: np.ndarray, low: np.ndarray, close: np.ndarray) -> np.ndarray:
    prev = np.concatenate([[close[0]], close[:-1]])
    return np.maximum(high - low, np.maximum(np.abs(high - prev), np.abs(low - prev)))


def atr(high: np.ndarray, low: np.ndarray, close: np.ndarray, n: int = 14) -> np.ndarray:
    return rolling_mean(true_range(high, low, close), n)


def realized_vol(close: np.ndarray, n: int) -> np.ndarray:
    r = log_returns(close)
    r[0] = 0.0
    out = rolling_std(r, n)
    out[:n] = np.nan
    return out


def vol_ratio(close: np.ndarray, short: int, long: int) -> np.ndarray:
    s = realized_vol(close, short)
    lv = realized_vol(close, long)
    with np.errstate(invalid="ignore", divide="ignore"):
        return s / lv


def zscore(x: np.ndarray, n: int) -> np.ndarray:
    m = rolling_mean(x, n)
    s = rolling_std(x, n)
    with np.errstate(invalid="ignore", divide="ignore"):
        return (x - m) / s


def efficiency_ratio(close: np.ndarray, n: int) -> np.ndarray:
    out = np.full(close.shape, np.nan)
    if len(close) <= n:
        return out
    net = np.abs(close[n:] - close[:-n])
    path = rolling_sum(np.abs(np.diff(close, prepend=close[0])), n)[n:]
    with np.errstate(invalid="ignore", divide="ignore"):
        out[n:] = net / path
    return out


def trend_tstat(close: np.ndarray, n: int) -> np.ndarray:
    """t-statistic of the OLS slope of log(price) on time over the last n bars."""
    out = np.full(close.shape, np.nan)
    if len(close) < n or n < 5:
        return out
    y = sliding_window_view(np.log(np.maximum(close, 1e-12)), n)
    x = np.arange(n, dtype=float)
    xm = x - x.mean()
    sxx = (xm ** 2).sum()
    ym = y - y.mean(axis=1, keepdims=True)
    slope = (ym * xm).sum(axis=1) / sxx
    resid = ym - slope[:, None] * xm
    s2 = (resid ** 2).sum(axis=1) / (n - 2)
    se = np.sqrt(s2 / sxx)
    with np.errstate(invalid="ignore", divide="ignore"):
        out[n - 1:] = slope / se
    return out


def percentile_rank(x: np.ndarray, n: int) -> np.ndarray:
    """Rank of x[t] within the trailing window x[t-n+1..t] (0..1)."""
    out = np.full(x.shape, np.nan)
    if len(x) < n:
        return out
    w = sliding_window_view(x, n)
    last = w[:, -1:]
    valid = np.isfinite(w)
    with np.errstate(invalid="ignore"):
        cnt = (w <= last) & valid
        out[n - 1:] = cnt.sum(axis=1) / np.maximum(valid.sum(axis=1), 1)
    out[~np.isfinite(x)] = np.nan
    return out


def hour_of_day(ts: np.ndarray) -> np.ndarray:
    return ((ts // 3600) % 24).astype(int)


def day_of_week(ts: np.ndarray) -> np.ndarray:
    return ((ts // 86400 + 3) % 7).astype(int)  # 1970-01-01 was a Thursday -> Monday=0


def sweep_signals(high: np.ndarray, low: np.ndarray, close: np.ndarray, n: int) -> tuple[np.ndarray, np.ndarray]:
    """Liquidity sweeps: bar trades through the prior n-bar extreme but closes back inside.

    Returns (bearish_sweep, bullish_sweep) booleans: a sweep of highs that closes
    back below the prior high is a *bearish* rejection, and vice versa.
    """
    ph, pl = prior_high(high, n), prior_low(low, n)
    with np.errstate(invalid="ignore"):
        bear = (high > ph) & (close < ph)
        bull = (low < pl) & (close > pl)
    return np.nan_to_num(bear, nan=0).astype(bool), np.nan_to_num(bull, nan=0).astype(bool)


def htf_trend(ts: np.ndarray, close: np.ndarray, base_step: int, factor: int, lookback: int) -> np.ndarray:
    """Higher-timeframe trend sign using only COMPLETED higher-timeframe bars.

    Buckets bars into ``factor``x larger periods; for bar t the trend is the sign
    of (last close of the previous completed bucket) - (close ``lookback`` buckets
    before that).
    """
    period = base_step * factor
    bucket = ts // period
    out = np.full(close.shape, np.nan)
    uniq, last_idx = np.unique(bucket[::-1], return_index=True)
    last_idx = len(bucket) - 1 - last_idx  # index of last bar in each bucket
    bucket_close = dict(zip(uniq.tolist(), close[last_idx].tolist()))
    ordered = sorted(bucket_close)
    pos = {b: i for i, b in enumerate(ordered)}
    closes = np.array([bucket_close[b] for b in ordered])
    for t in range(len(close)):
        i = pos[int(bucket[t])] - 1  # previous (completed) bucket
        if i - lookback < 0:
            continue
        out[t] = np.sign(closes[i] - closes[i - lookback])
    return out


def volume_z(volume: np.ndarray, n: int) -> np.ndarray:
    if not np.isfinite(volume).any():
        return np.full(volume.shape, np.nan)
    return zscore(np.nan_to_num(volume, nan=0.0), n)
