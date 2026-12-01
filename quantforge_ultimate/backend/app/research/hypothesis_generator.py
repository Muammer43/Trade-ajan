"""Automatic hypothesis generation from TRAINING data only.

Each test measures a market behaviour and turns it into a falsifiable
statement. P-values are corrected for multiple testing (Benjamini-Hochberg)
across the whole batch, and forward-window event tests use non-overlapping
events so the t-statistics are not inflated by overlap.

A significant hypothesis is NOT a profitable strategy: it only seeds the
strategy search, which must then survive out-of-sample validation.
"""
from __future__ import annotations

import math
import secrets
from dataclasses import dataclass, field

import numpy as np

from app.engine import features as F
from app.providers.base import CandleSeries
from app.research import stats as S
from app.utils.instruments import timeframe_seconds


@dataclass
class HypothesisResult:
    kind: str
    statement: str
    statistic: float
    p_value: float
    effect: float
    n: int
    families: list[str]
    param_hints: dict = field(default_factory=dict)
    significant: bool = False
    id: str = field(default_factory=lambda: f"HYP-{secrets.token_hex(5)}")

    def to_dict(self) -> dict:
        return {"id": self.id, "kind": self.kind, "statement": self.statement, "statistic": round(self.statistic, 4),
                "p_value": round(self.p_value, 6), "effect": round(self.effect, 8), "n": self.n,
                "families": self.families, "param_hints": self.param_hints, "significant": self.significant}


def _fwd_return(c: np.ndarray, i: np.ndarray, h: int) -> np.ndarray:
    ok = i + h < len(c)
    i = i[ok]
    return np.log(c[i + h] / c[i])


def generate(series: CandleSeries, aux: dict[str, CandleSeries] | None = None, alpha: float = 0.05) -> list[HypothesisResult]:
    c = series.close
    r = F.log_returns(c)
    rr = r[1:]
    out: list[HypothesisResult] = []
    n = rr.size
    if n < 300:
        return out

    # 1. return autocorrelation (momentum vs reversal at the bar scale)
    rho = S.autocorr(rr, 1)
    z = rho * math.sqrt(n)
    out.append(HypothesisResult(
        "positive_autocorrelation" if rho > 0 else "negative_autocorrelation",
        f"Lag-1 return autocorrelation is {'positive' if rho > 0 else 'negative'} (rho={rho:.4f})",
        z, 2 * (1 - S.norm_cdf(abs(z))), rho, n,
        ["momentum_persistence"] if rho > 0 else ["mean_reversion", "liquidity_sweep"]))

    # 2. variance ratios (multi-bar persistence)
    for q in (4, 16):
        vr, zq = S.variance_ratio(rr, q)
        out.append(HypothesisResult(
            "variance_ratio_trend" if vr > 1 else "variance_ratio_reversion",
            f"Variance ratio VR({q})={vr:.3f}: {'trending' if vr > 1 else 'mean-reverting'} at {q}-bar horizon",
            zq, 2 * (1 - S.norm_cdf(abs(zq))), vr - 1, n,
            ["momentum_persistence", "regime_dependent"] if vr > 1 else ["mean_reversion", "regime_dependent"],
            {"mom_n": [max(6, q), max(12, q * 4)]} if vr > 1 else {"z_n": [max(10, q), max(20, q * 4)]}))

    # 3. volatility clustering
    rho_abs = S.autocorr(np.abs(rr), 1)
    z = rho_abs * math.sqrt(n)
    out.append(HypothesisResult("volatility_clustering",
                                f"Absolute returns are autocorrelated (rho={rho_abs:.3f}): volatility clusters",
                                z, 2 * (1 - S.norm_cdf(abs(z))), rho_abs, n, ["volatility_expansion"]))

    # 4. compression -> expansion: larger forward range after low vol-ratio bars
    h = 12
    vr_ = F.vol_ratio(c, 12, 96)
    finite = np.isfinite(vr_)
    if finite.sum() > 200:
        thr = np.quantile(vr_[finite], 0.2)
        ev = S.thin_events(np.flatnonzero(finite & (vr_ < thr)), h)
        base = S.thin_events(np.flatnonzero(finite & (vr_ >= thr)), h)
        a, b = np.abs(_fwd_return(c, ev, h)), np.abs(_fwd_return(c, base, h))
        t, p = S.welch_t(a, b)
        eff = float(a.mean() / b.mean() - 1) if a.size and b.size and b.mean() > 0 else 0.0
        out.append(HypothesisResult("compression_breakout",
                                    f"After volatility compression the next {h}-bar absolute move differs ({eff:+.1%})",
                                    t, p, eff, int(a.size), ["volatility_expansion"],
                                    {"comp_thr": [0.4, float(min(0.9, max(0.45, thr)))]}))

    # 5. liquidity sweeps
    for n_sweep in (20, 50):
        bear, bull = F.sweep_signals(series.high, series.low, c, n_sweep)
        h2 = 6
        fb = _fwd_return(c, S.thin_events(np.flatnonzero(bull), h2), h2)
        fs = _fwd_return(c, S.thin_events(np.flatnonzero(bear), h2), h2)
        combined = np.concatenate([fb, -fs])  # reversal => both positive
        t, p, k = S.one_sample_t(combined)
        out.append(HypothesisResult("sweep_reversal",
                                    f"{n_sweep}-bar liquidity sweeps are followed by {'reversal' if t > 0 else 'continuation'} "
                                    f"over {h2} bars", t, p, float(np.mean(combined)) if k else 0.0, k,
                                    ["liquidity_sweep"], {"sweep_n": [max(10, n_sweep - 10), n_sweep + 10]}))

    # 6. hour-of-day drift (each hour is one test; BH correction applies batch-wide)
    if timeframe_seconds(series.timeframe) <= 3600:
        step = timeframe_seconds(series.timeframe)
        hours = F.hour_of_day(series.ts[1:])
        for hr in range(24):
            x = rr[hours == hr]
            if step < 3600:
                # aggregate intrahour returns into one return per (day, hour)
                days = (series.ts[1:][hours == hr]) // 3600
                if x.size:
                    _, inv = np.unique(days, return_inverse=True)
                    x = np.bincount(inv, weights=x)
            t, p, k = S.one_sample_t(x)
            if k < 40:
                continue
            out.append(HypothesisResult("hour_of_day_drift",
                                        f"Returns during {hr:02d}:00 UTC have mean {np.mean(x):+.6f} (t={t:.2f})",
                                        t, p, float(np.mean(x)), k, ["time_anomaly"],
                                        {"hour": hr, "direction": 1 if t > 0 else -1}))

    # 7. return-distribution tails
    absr = np.abs(rr)
    q95 = np.quantile(absr, 0.95)
    ev = S.thin_events(np.flatnonzero(absr > q95) + 1, 3)
    fr = _fwd_return(c, ev, 3)
    signs = np.sign(r[ev[ev + 3 < len(c)]])
    cont = fr * signs
    t, p, k = S.one_sample_t(cont)
    out.append(HypothesisResult("tail_continuation" if t > 0 else "tail_reversal",
                                f"After >95th-percentile moves, the next 3 bars {'continue' if t > 0 else 'reverse'}",
                                t, p, float(np.mean(cont)) if k else 0.0, k, ["distribution_tail"],
                                {"mode": 1 if t > 0 else -1}))

    # 8. higher-timeframe dependency
    step = timeframe_seconds(series.timeframe)
    htf = F.htf_trend(series.ts, c, step, 4, 3)
    ev = S.thin_events(np.flatnonzero(np.isfinite(htf) & (htf != 0)), 4)
    fr = _fwd_return(c, ev, 4)
    aligned = fr * htf[ev[ev + 4 < len(c)]]
    t, p, k = S.one_sample_t(aligned)
    out.append(HypothesisResult("htf_dependency",
                                f"Forward 4-bar returns {'align with' if t > 0 else 'oppose'} the completed 4x-timeframe trend",
                                t, p, float(np.mean(aligned)) if k else 0.0, k, ["multi_timeframe"]))

    # 9. regime persistence: does trend t-stat predict the next 12-bar return?
    tt = F.trend_tstat(c, 48)
    ev = S.thin_events(np.flatnonzero(np.isfinite(tt)), 12)
    fr = _fwd_return(c, ev, 12)
    rho, p, k = S.spearman(tt[ev[: fr.size]], fr)
    out.append(HypothesisResult("regime_persistence",
                                f"48-bar trend strength {'predicts' if rho > 0 else 'inversely predicts'} 12-bar forward returns "
                                f"(spearman {rho:.3f})", rho * math.sqrt(max(k, 1)), p, rho, k, ["regime_dependent"]))

    # 10/11. cross-market relationships
    for sym, other in (aux or {}).items():
        if other is None or len(other) < 300:
            continue
        idx = np.searchsorted(other.ts, series.ts, side="right") - 1
        lead = np.where(idx >= 0, other.close[np.clip(idx, 0, None)], np.nan)
        lr = F.log_returns(lead)
        x, y = lr[1:-1], r[2:]
        mask = np.isfinite(x) & np.isfinite(y)
        if mask.sum() > 200:
            rho = float(np.corrcoef(x[mask], y[mask])[0, 1])
            z = rho * math.sqrt(mask.sum())
            out.append(HypothesisResult("lead_lag", f"{sym} returns lead {series.symbol} by one bar (rho={rho:.4f})",
                                        z, 2 * (1 - S.norm_cdf(abs(z))), rho, int(mask.sum()), ["lead_lag"],
                                        {"aux_symbol": sym, "direction": 1 if rho > 0 else -1}))
        la, lb = np.log(c), np.log(lead)
        m2 = np.isfinite(lb)
        if m2.sum() > 300:
            beta = np.polyfit(lb[m2], la[m2], 1)[0]
            spread = la[m2] - beta * lb[m2]
            ds = np.diff(spread)
            lag = spread[:-1] - spread[:-1].mean()
            phi = float((lag * ds).sum() / (lag ** 2).sum()) if (lag ** 2).sum() > 0 else 0.0
            resid = ds - phi * lag
            se = math.sqrt(resid.var(ddof=1) / (lag ** 2).sum()) if (lag ** 2).sum() > 0 else 1.0
            tstat = phi / se if se > 0 else 0.0
            # Dickey-Fuller 5% critical value ~ -2.86 (no trend). Converted to a rough p for ranking only.
            p = 0.01 if tstat < -3.43 else 0.05 if tstat < -2.86 else 0.5
            out.append(HypothesisResult("cointegration_like",
                                        f"Spread {series.symbol} - {beta:.2f}x{sym} mean-reverts (DF t={tstat:.2f}; "
                                        f"crit -2.86)", tstat, p, phi, int(m2.sum()), ["stat_arb"],
                                        {"aux_symbol": sym}))

    passed = S.benjamini_hochberg([h.p_value for h in out], alpha)
    for h, ok in zip(out, passed):
        h.significant = bool(ok)
    return out
