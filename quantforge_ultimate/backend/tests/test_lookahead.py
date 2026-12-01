"""Look-ahead bias tests: nothing computed at bar t may change when future bars are removed."""
import random

import numpy as np
import pytest

from app.engine import features as F
from app.engine.strategy_engine import FAMILIES, exit_distances, generate_signals


def _same(a, b):
    return np.array_equal(np.nan_to_num(a, nan=-999.0), np.nan_to_num(b, nan=-999.0))


@pytest.mark.parametrize("fn", [
    lambda s: F.zscore(s.close, 20), lambda s: F.trend_tstat(s.close, 30), lambda s: F.efficiency_ratio(s.close, 24),
    lambda s: F.vol_ratio(s.close, 12, 96), lambda s: F.atr(s.high, s.low, s.close, 14),
    lambda s: F.prior_high(s.high, 20), lambda s: F.prior_low(s.low, 20),
    lambda s: F.percentile_rank(F.realized_vol(s.close, 24), 100),
    lambda s: F.htf_trend(s.ts, s.close, 3600, 4, 3), lambda s: F.sweep_signals(s.high, s.low, s.close, 20)[0],
])
def test_features_are_causal(demo_series, fn):
    s = demo_series(n=1200)
    full = fn(s)
    for cut in (300, 777, 1100):
        part = fn(s.slice(0, cut))
        assert _same(full[:cut], part), "feature value changed when future bars were removed"


@pytest.mark.parametrize("family", [f for f, fam in FAMILIES.items() if fam.available and not fam.needs_aux])
def test_signals_are_causal(demo_series, family):
    s = demo_series(n=1500, seed=9)
    rng = random.Random(4)
    for _ in range(3):
        p = FAMILIES[family].sample(rng)
        full = generate_signals(s, family, p)
        stop_full, _ = exit_distances(s, p)
        for cut in (500, 1200):
            part = generate_signals(s.slice(0, cut), family, p)
            assert np.array_equal(full[:cut], part)
            stop_part, _ = exit_distances(s.slice(0, cut), p)
            assert _same(stop_full[:cut], stop_part)


def test_aux_family_uses_only_past_leader_bars(demo_series):
    s = demo_series("EURUSD", n=1000, seed=2)
    aux = demo_series("XAUUSD", n=1000, seed=3)
    p = {**FAMILIES["lead_lag"].defaults(), "aux_symbol": "XAUUSD"}
    full = generate_signals(s, "lead_lag", p, {"aux": aux})
    part = generate_signals(s.slice(0, 600), "lead_lag", p, {"aux": aux.slice(0, 600)})
    assert np.array_equal(full[:600], part)


def test_backtest_never_trades_on_signal_bar(demo_series):
    from app.backtesting.engine import run_backtest

    s = demo_series(n=800)
    sig = np.zeros(len(s), dtype=np.int8)
    sig[100] = 1
    stop = np.full(len(s), 5.0)
    res = run_backtest(s, sig, stop, stop * 2, 10)
    assert res.trades[0]["entry_bar"] == 101  # latency >= 1 bar
    assert res.trades[0]["entry_ts"] == int(s.ts[101])
