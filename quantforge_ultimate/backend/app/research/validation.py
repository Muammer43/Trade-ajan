"""Segment evaluation and chronological splits (train / validation / test with embargo).

Signals are always computed on all bars up to the END of the evaluated
segment (causal features need warm-up history), then only the segment's bars
are traded. Nothing after the segment end is ever visible.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from app.backtesting.cost_model import CostModel
from app.backtesting.engine import BacktestConfig, BacktestResult, run_backtest
from app.engine import features as F
from app.engine.strategy_engine import exit_distances, generate_signals
from app.providers.base import CandleSeries
from app.utils.instruments import get_instrument


@dataclass(frozen=True)
class Split:
    train: tuple[int, int]
    validation: tuple[int, int]
    test: tuple[int, int]

    def to_dict(self, series: CandleSeries) -> dict:
        def rng(a: tuple[int, int]) -> dict:
            return {"start": int(series.ts[a[0]]), "end": int(series.ts[a[1] - 1]), "bars": a[1] - a[0]}
        return {"train": rng(self.train), "validation": rng(self.validation), "test": rng(self.test)}


def chrono_split(n: int, train: float = 0.6, validation: float = 0.2, embargo: int = 24) -> Split:
    """Chronological split with an embargo gap so no trade can straddle two segments."""
    a = int(n * train)
    b = int(n * (train + validation))
    return Split((0, a), (min(a + embargo, b), b), (min(b + embargo, n), n))


def _aux_ctx(ctx: dict | None, end_ts: int) -> dict:
    if not ctx or ctx.get("aux") is None:
        return ctx or {}
    aux: CandleSeries = ctx["aux"]
    cut = int(np.searchsorted(aux.ts, end_ts, side="right"))
    return {**ctx, "aux": aux.slice(0, cut)}


def evaluate_segment(series: CandleSeries, family: str, params: dict, segment: tuple[int, int], *,
                     ctx: dict | None = None, config: BacktestConfig | None = None,
                     cost_overrides: dict | None = None, regimes: np.ndarray | None = None) -> BacktestResult:
    start, end = segment
    hist = series.slice(0, end)  # nothing beyond the segment end is visible
    sig = generate_signals(hist, family, params, _aux_ctx(ctx, int(hist.ts[-1])))
    stop, tgt = exit_distances(hist, params)
    atr = F.atr(hist.high, hist.low, hist.close, 14)
    seg = hist.slice(start, end)
    inst = get_instrument(series.symbol)
    cfg = config or BacktestConfig()
    if cost_overrides:
        base = cfg.cost or CostModel.for_instrument(inst)
        cfg = BacktestConfig(**{**cfg.__dict__, "cost": CostModel(**{**base.to_dict(), **cost_overrides})})
    return run_backtest(seg, sig[start:end], stop[start:end], tgt[start:end], int(params["max_hold"]), cfg,
                        regimes=None if regimes is None else regimes[start:end], inst=inst, atr_values=atr[start:end])


def fitness(metrics: dict, min_trades: int = 20) -> float:
    """Risk-adjusted in-sample objective used by the optimisers.

    Expectancy in R scaled by sqrt(trades) (a t-like statistic) minus a
    drawdown penalty. Too few trades -> strongly penalised, so the search
    cannot "win" by trading twice.
    """
    n = metrics.get("total_trades", 0)
    if n == 0:
        return -10.0
    er = metrics.get("expectancy_r") or 0.0
    sd = metrics.get("r_std") or 1.0
    t_like = er / max(sd, 1e-6) * np.sqrt(n)
    penalty = 0.0 if n >= min_trades else (min_trades - n) / min_trades * 3.0
    dd = metrics.get("max_drawdown") or 0.0
    return float(t_like - penalty - 5.0 * max(0.0, dd - 0.10))
