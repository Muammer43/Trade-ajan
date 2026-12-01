"""Strategy families, parameter spaces, causal signal generation and Strategy DNA.

A strategy = (family, params). ``generate_signals`` returns an int8 array:
signal[t] in {-1, 0, +1} is the decision taken at the CLOSE of bar t using
only data up to t. The backtester executes it at the OPEN of bar t+latency.

Exits are expressed as ATR multiples measured at the decision bar:
stop distance = stop_atr * ATR[t], target = rr * stop distance, plus a
maximum holding time in bars.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from app.engine import features as F
from app.providers.base import CandleSeries
from app.utils.instruments import timeframe_seconds


@dataclass(frozen=True)
class Param:
    name: str
    kind: str  # int | float | choice
    low: float = 0
    high: float = 1
    choices: tuple = ()

    def sample(self, rng: random.Random):
        if self.kind == "int":
            return rng.randint(int(self.low), int(self.high))
        if self.kind == "float":
            return round(rng.uniform(self.low, self.high), 4)
        return rng.choice(self.choices)

    def normalize(self, v) -> float:
        if self.kind == "choice":
            return self.choices.index(v) / max(1, len(self.choices) - 1) if v in self.choices else 0.0
        return (float(v) - self.low) / (self.high - self.low) if self.high > self.low else 0.0

    def clip(self, v):
        if self.kind == "choice":
            return v if v in self.choices else self.choices[0]
        v = min(self.high, max(self.low, v))
        return int(round(v)) if self.kind == "int" else round(float(v), 4)

    def mutate(self, v, rng: random.Random, strength: float = 0.2):
        if self.kind == "choice":
            return rng.choice(self.choices) if rng.random() < strength * 2 else v
        span = (self.high - self.low) * strength
        return self.clip(float(v) + rng.gauss(0, span))


EXIT_PARAMS = (
    Param("stop_atr", "float", 0.75, 4.0),
    Param("rr", "float", 0.8, 4.0),
    Param("max_hold", "int", 4, 96),
)


@dataclass
class Family:
    name: str
    title: str
    description: str
    params: tuple[Param, ...]
    fn: Callable[[CandleSeries, dict, dict], np.ndarray] | None
    needs_aux: bool = False
    available: bool = True
    unavailable_reason: str | None = None
    hypothesis_kinds: tuple[str, ...] = field(default_factory=tuple)

    @property
    def all_params(self) -> tuple[Param, ...]:
        return self.params + EXIT_PARAMS

    def sample(self, rng: random.Random) -> dict:
        return {p.name: p.sample(rng) for p in self.all_params}

    def defaults(self) -> dict:
        out = {}
        for p in self.all_params:
            out[p.name] = p.choices[0] if p.kind == "choice" else p.clip((p.low + p.high) / 2)
        return out


def _sig(cond_long: np.ndarray, cond_short: np.ndarray) -> np.ndarray:
    s = np.zeros(cond_long.shape, dtype=np.int8)
    s[np.nan_to_num(cond_long, nan=0).astype(bool)] = 1
    s[np.nan_to_num(cond_short, nan=0).astype(bool)] = -1
    return s


def _volatility_expansion(s: CandleSeries, p: dict, ctx: dict) -> np.ndarray:
    vr = F.vol_ratio(s.close, int(p["comp_short"]), int(p["comp_long"]))
    prev_vr = np.concatenate([[np.nan], vr[:-1]])
    ph, pl = F.prior_high(s.high, int(p["break_n"])), F.prior_low(s.low, int(p["break_n"]))
    with np.errstate(invalid="ignore"):
        comp = prev_vr < p["comp_thr"]
        return _sig(comp & (s.close > ph), comp & (s.close < pl))


def _mean_reversion(s: CandleSeries, p: dict, ctx: dict) -> np.ndarray:
    z = F.zscore(s.close, int(p["z_n"]))
    tt = np.abs(F.trend_tstat(s.close, int(p["trend_n"])))
    with np.errstate(invalid="ignore"):
        calm = tt < p["max_trend_t"]
        return _sig(calm & (z < -p["z_entry"]), calm & (z > p["z_entry"]))


def _momentum(s: CandleSeries, p: dict, ctx: dict) -> np.ndarray:
    n = int(p["mom_n"])
    t = F.trend_tstat(s.close, n)
    er = F.efficiency_ratio(s.close, n)
    with np.errstate(invalid="ignore"):
        ok = er > p["er_min"]
        return _sig(ok & (t > p["t_entry"]), ok & (t < -p["t_entry"]))


def _liquidity_sweep(s: CandleSeries, p: dict, ctx: dict) -> np.ndarray:
    bear, bull = F.sweep_signals(s.high, s.low, s.close, int(p["sweep_n"]))
    if p["confirm"] == "body":
        bull = bull & (s.close > s.open)
        bear = bear & (s.close < s.open)
    return _sig(bull, bear)


def _time_anomaly(s: CandleSeries, p: dict, ctx: dict) -> np.ndarray:
    step = timeframe_seconds(s.timeframe)
    next_hour = F.hour_of_day(s.ts + step)  # decision at close of t, entry at bar t+1
    hit = next_hour == int(p["hour"])
    vr = F.percentile_rank(F.realized_vol(s.close, 24), 200)
    with np.errstate(invalid="ignore"):
        hit = hit & (np.nan_to_num(vr, nan=0) >= p["min_vol_pct"])
    d = int(p["direction"])
    return _sig(hit & (d > 0), hit & (d < 0))


def _regime_dependent(s: CandleSeries, p: dict, ctx: dict) -> np.ndarray:
    t = F.trend_tstat(s.close, int(p["trend_n"]))
    z = F.zscore(s.close, int(p["z_n"]))
    with np.errstate(invalid="ignore"):
        trending = np.abs(t) > p["t_entry"]
        ranging = np.abs(t) < p["t_entry"] / 2
        long = (trending & (t > 0) & (z < 0)) | (ranging & (z < -p["z_entry"]))
        short = (trending & (t < 0) & (z > 0)) | (ranging & (z > p["z_entry"]))
        return _sig(long, short)


def _multi_timeframe(s: CandleSeries, p: dict, ctx: dict) -> np.ndarray:
    step = timeframe_seconds(s.timeframe)
    htf = F.htf_trend(s.ts, s.close, step, int(p["factor"]), int(p["htf_lookback"]))
    z = F.zscore(s.close, int(p["pull_n"]))
    with np.errstate(invalid="ignore"):
        return _sig((htf > 0) & (z < -p["pull_z"]), (htf < 0) & (z > p["pull_z"]))


def _distribution_tail(s: CandleSeries, p: dict, ctx: dict) -> np.ndarray:
    r = F.log_returns(s.close)
    n = int(p["tail_n"])
    absr = np.abs(np.nan_to_num(r))
    thr = np.full(r.shape, np.nan)
    if len(r) > n:
        w = np.lib.stride_tricks.sliding_window_view(absr[:-1], n)  # excludes bar t
        thr[n:] = np.quantile(w, p["q"], axis=1)
    mode = int(p["mode"])
    with np.errstate(invalid="ignore"):
        ext = absr > thr
        long = ext & (np.sign(r) * mode > 0)
        short = ext & (np.sign(r) * mode < 0)
        return _sig(long, short)


def _align_aux(s: CandleSeries, aux: CandleSeries) -> np.ndarray:
    """Aux close as of each bar of s (last aux bar with ts <= s.ts). NaN before first."""
    idx = np.searchsorted(aux.ts, s.ts, side="right") - 1
    out = np.where(idx >= 0, aux.close[np.clip(idx, 0, None)], np.nan)
    return out


def _lead_lag(s: CandleSeries, p: dict, ctx: dict) -> np.ndarray:
    aux: CandleSeries | None = ctx.get("aux")
    if aux is None or len(aux) == 0:
        return np.zeros(len(s), dtype=np.int8)
    lead = _align_aux(s, aux)
    lr = F.log_returns(lead)
    z = F.zscore(np.nan_to_num(lr), int(p["z_n"]))
    d = int(p["direction"])
    with np.errstate(invalid="ignore"):
        up = z > p["z_entry"]
        dn = z < -p["z_entry"]
        return _sig((up & (d > 0)) | (dn & (d < 0)), (dn & (d > 0)) | (up & (d < 0)))


def _stat_arb(s: CandleSeries, p: dict, ctx: dict) -> np.ndarray:
    aux: CandleSeries | None = ctx.get("aux")
    if aux is None or len(aux) == 0:
        return np.zeros(len(s), dtype=np.int8)
    a = np.log(np.maximum(s.close, 1e-12))
    b = np.log(np.maximum(_align_aux(s, aux), 1e-12))
    n = int(p["beta_n"])
    spread = np.full(len(s), np.nan)
    for t in range(n, len(s)):  # rolling OLS hedge ratio, causal
        x, y = b[t - n:t + 1], a[t - n:t + 1]
        if not np.isfinite(x).all():
            continue
        vx = np.var(x)
        beta = np.cov(x, y, ddof=0)[0, 1] / vx if vx > 0 else 0.0
        spread[t] = y[-1] - beta * x[-1]
    z = F.zscore(spread, int(p["z_n"]))
    with np.errstate(invalid="ignore"):
        return _sig(z < -p["z_entry"], z > p["z_entry"])


FAMILIES: dict[str, Family] = {f.name: f for f in [
    Family("volatility_expansion", "Volatility compression → expansion",
           "Trades the breakout of an N-bar range only after realised volatility was compressed.",
           (Param("comp_short", "int", 6, 24), Param("comp_long", "int", 48, 200),
            Param("comp_thr", "float", 0.4, 0.9), Param("break_n", "int", 10, 60)),
           _volatility_expansion, hypothesis_kinds=("volatility_clustering", "compression_breakout")),
    Family("mean_reversion", "Statistical mean reversion",
           "Fades z-score extremes only when the trend t-statistic is small.",
           (Param("z_n", "int", 10, 100), Param("z_entry", "float", 1.5, 3.5),
            Param("trend_n", "int", 24, 96), Param("max_trend_t", "float", 0.5, 3.0)),
           _mean_reversion, hypothesis_kinds=("negative_autocorrelation", "variance_ratio_reversion")),
    Family("momentum_persistence", "Momentum persistence",
           "Follows statistically significant directional drift with path efficiency filter.",
           (Param("mom_n", "int", 6, 96), Param("t_entry", "float", 1.5, 6.0), Param("er_min", "float", 0.15, 0.7)),
           _momentum, hypothesis_kinds=("positive_autocorrelation", "variance_ratio_trend")),
    Family("liquidity_sweep", "Liquidity sweep reversal",
           "Reverses after price runs a prior N-bar extreme and closes back inside the range.",
           (Param("sweep_n", "int", 10, 80), Param("confirm", "choice", choices=("none", "body"))),
           _liquidity_sweep, hypothesis_kinds=("sweep_reversal",)),
    Family("time_anomaly", "Time-of-day anomaly",
           "Trades a specific hour with a historically significant mean return (found on training data only).",
           (Param("hour", "int", 0, 23), Param("direction", "choice", choices=(1, -1)),
            Param("min_vol_pct", "float", 0.0, 0.5)),
           _time_anomaly, hypothesis_kinds=("hour_of_day_drift",)),
    Family("regime_dependent", "Regime-switching",
           "Trend-follows on pullbacks in trending regimes, fades extremes in ranging regimes.",
           (Param("trend_n", "int", 24, 120), Param("t_entry", "float", 1.5, 5.0),
            Param("z_n", "int", 10, 60), Param("z_entry", "float", 1.5, 3.0)),
           _regime_dependent, hypothesis_kinds=("regime_persistence",)),
    Family("multi_timeframe", "Multi-timeframe pullback",
           "Buys pullbacks in the direction of the completed higher-timeframe trend.",
           (Param("factor", "choice", choices=(4, 6, 24)), Param("htf_lookback", "int", 2, 10),
            Param("pull_n", "int", 5, 30), Param("pull_z", "float", 0.5, 2.5)),
           _multi_timeframe, hypothesis_kinds=("htf_dependency",)),
    Family("distribution_tail", "Return-distribution tail",
           "Acts after returns beyond the trailing q-quantile (follow or fade, tested both ways).",
           (Param("tail_n", "int", 100, 500), Param("q", "float", 0.9, 0.995), Param("mode", "choice", choices=(1, -1))),
           _distribution_tail, hypothesis_kinds=("tail_continuation", "tail_reversal")),
    Family("lead_lag", "Cross-market lead-lag",
           "Trades the follower after a large standardised move of a leader market.",
           (Param("z_n", "int", 20, 200), Param("z_entry", "float", 1.5, 3.5), Param("direction", "choice", choices=(1, -1))),
           _lead_lag, needs_aux=True, hypothesis_kinds=("lead_lag",)),
    Family("stat_arb", "Statistical arbitrage (single-leg)",
           "Fades the z-score of a rolling-hedge spread vs a related market. Only the primary leg is traded; "
           "this is a single-leg approximation, not a market-neutral pair.",
           (Param("beta_n", "int", 50, 300), Param("z_n", "int", 20, 150), Param("z_entry", "float", 1.5, 3.5)),
           _stat_arb, needs_aux=True, hypothesis_kinds=("cointegration_like",)),
    Family("event_driven", "Event-driven",
           "Reaction to scheduled macro events.", (), None, available=False,
           unavailable_reason="No economic-calendar data provider is integrated in V1; this family is disabled "
                              "rather than simulated with invented events."),
]}


def get_family(name: str) -> Family:
    fam = FAMILIES.get(name)
    if fam is None:
        raise ValueError(f"unknown strategy family {name}")
    if not fam.available:
        raise ValueError(f"family {name} unavailable: {fam.unavailable_reason}")
    return fam


def sanitize_params(family: str, params: dict) -> dict:
    fam = get_family(family)
    out = {}
    for p in fam.all_params:
        v = params.get(p.name)
        out[p.name] = p.clip(v) if v is not None else fam.defaults()[p.name]
    for k in ("aux_symbol",):
        if k in params:
            out[k] = params[k]
    return out


def generate_signals(series: CandleSeries, family: str, params: dict, ctx: dict | None = None) -> np.ndarray:
    fam = get_family(family)
    sig = fam.fn(series, params, ctx or {})
    # The last element is the live decision; the backtester cannot execute it (no next bar).
    return sig.astype(np.int8)


def exit_distances(series: CandleSeries, params: dict) -> tuple[np.ndarray, np.ndarray]:
    a = F.atr(series.high, series.low, series.close, 14)
    stop = a * float(params["stop_atr"])
    return stop, stop * float(params["rr"])


# ----------------------------------------------------------------- Strategy DNA
def dna_vector(family: str, params: dict) -> list[float]:
    fam = FAMILIES[family]
    return [round(p.normalize(params.get(p.name, fam.defaults()[p.name])), 4) for p in fam.all_params]


def dna_hash(family: str, params: dict, buckets: int = 5) -> str:
    """Structural identity: family + quantised normalised parameters."""
    vec = dna_vector(family, params)
    q = [min(buckets - 1, int(v * buckets)) for v in vec]
    blob = json.dumps({"f": family, "q": q, "aux": params.get("aux_symbol")}, sort_keys=True)
    return hashlib.sha1(blob.encode()).hexdigest()[:16]


def dna_similarity(fam_a: str, vec_a: list[float], fam_b: str, vec_b: list[float]) -> float:
    if fam_a != fam_b or len(vec_a) != len(vec_b) or not vec_a:
        return 0.0
    d = sum(abs(x - y) for x, y in zip(vec_a, vec_b)) / len(vec_a)
    return round(1.0 - d, 4)


def describe(family: str, params: dict) -> str:
    fam = FAMILIES[family]
    core = ", ".join(f"{p.name}={params.get(p.name)}" for p in fam.params)
    ex = f"stop {params.get('stop_atr')}×ATR, target {params.get('rr')}R, max {params.get('max_hold')} bars"
    aux = f", vs {params['aux_symbol']}" if params.get("aux_symbol") else ""
    return f"{fam.title} ({core}{aux}; {ex})"


def is_finite_params(params: dict) -> bool:
    return all(not (isinstance(v, float) and (math.isnan(v) or math.isinf(v))) for v in params.values())
