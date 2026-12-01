"""Backtester financial-correctness tests on hand-built candles."""
import math

import numpy as np
import pytest

from app.backtesting.cost_model import CostModel
from app.backtesting.engine import BacktestConfig, run_backtest
from app.backtesting.order_simulator import check_exit
from app.backtesting.portfolio_simulator import size_position
from app.backtesting.reports import compute_metrics, max_drawdown
from app.core.exceptions import UnknownInstrument
from app.providers.base import Candle, CandleSeries
from app.utils.instruments import get_instrument


def series(prices, symbol="XAUUSD", step=3600, start=1_700_000_000 // 3600 * 3600):
    cs = [Candle(start + i * step, o, h, lo, c, None) for i, (o, h, lo, c) in enumerate(prices)]
    return CandleSeries.from_candles(symbol, "1h", "test", cs)


def zero_cost(inst):
    return CostModel(spread=0.0, commission_rate=0.0, commission_per_lot=0.0, slippage_ticks=0.0, slippage_atr_frac=0.0)


def flat(n, px=2000.0):
    return [(px, px + 1, px - 1, px)] * n


def test_long_trade_target_pnl_exact():
    bars = flat(20) + [(2000, 2012, 1999, 2010)] + flat(5, 2010)
    s = series(bars)
    sig = np.zeros(len(s), dtype=np.int8)
    sig[18] = 1  # enter at open of bar 19 (2000)
    stop = np.full(len(s), 5.0)
    tgt = np.full(len(s), 10.0)
    inst = get_instrument("XAUUSD")
    res = run_backtest(s, sig, stop, tgt, 50, BacktestConfig(initial_capital=10_000, risk_per_trade=0.01,
                                                              cost=zero_cost(inst)))
    t = res.trades[0]
    assert t["entry"] == 2000 and t["exit"] == 2010 and t["exit_reason"] == "target"
    # risk 100 USD / (5 USD * 100 oz) = 0.2 lots -> 20 oz * 10 USD = 200 USD
    assert t["lots"] == pytest.approx(0.2)
    assert t["pnl"] == pytest.approx(200.0)
    assert t["r_multiple"] == pytest.approx(2.0)
    assert res.metrics["final_equity"] == pytest.approx(10_200.0)


def test_spread_and_commission_are_charged():
    bars = flat(20) + [(2000, 2012, 1999, 2010)] + flat(5, 2010)
    s = series(bars)
    sig = np.zeros(len(s), dtype=np.int8)
    sig[18] = 1
    cost = CostModel(spread=0.4, commission_rate=0.0, commission_per_lot=5.0, slippage_ticks=0, slippage_atr_frac=0)
    res = run_backtest(s, sig, np.full(len(s), 5.0), np.full(len(s), 10.0), 50,
                       BacktestConfig(initial_capital=10_000, risk_per_trade=0.01, cost=cost))
    t = res.trades[0]
    assert t["entry"] == pytest.approx(2000.2)  # ask = mid + half spread
    lots = t["lots"]
    gross = (t["exit"] - t["entry"]) * lots * 100
    assert t["commission"] == pytest.approx(2 * 5.0 * lots)
    assert t["pnl"] == pytest.approx(gross - 2 * 5.0 * lots)
    # risk budget includes spread + commission -> size smaller than the zero-cost 0.2 lots
    assert lots < 0.2


def test_same_bar_stop_and_target_is_conservative_and_flagged():
    bars = flat(20) + [(2000, 2020, 1980, 2001)] + flat(5, 2001)
    s = series(bars)
    sig = np.zeros(len(s), dtype=np.int8)
    sig[19] = 1  # enter at open of bar 20, which touches both stop and target
    inst = get_instrument("XAUUSD")
    res = run_backtest(s, sig, np.full(len(s), 5.0), np.full(len(s), 10.0), 50,
                       BacktestConfig(cost=zero_cost(inst)))
    t = res.trades[0]
    assert t["exit_reason"] == "stop" and t["ambiguous"] is True
    assert t["pnl"] < 0
    assert res.metrics["ambiguous_share"] == 1.0


def test_gap_through_stop_fills_at_open_not_stop():
    bars = flat(20) + [(2000, 2001, 1999, 2000), (1980, 1982, 1975, 1978)] + flat(3, 1978)
    s = series(bars)
    sig = np.zeros(len(s), dtype=np.int8)
    sig[19] = 1
    inst = get_instrument("XAUUSD")
    res = run_backtest(s, sig, np.full(len(s), 5.0), np.full(len(s), 10.0), 50, BacktestConfig(cost=zero_cost(inst)))
    t = res.trades[0]
    assert t["exit_reason"] == "stop_gap" and t["exit"] == pytest.approx(1980.0)
    assert t["r_multiple"] < -1.0  # gap loss exceeds planned risk


def test_time_exit_at_next_open_and_end_of_data():
    s = series(flat(40))
    sig = np.zeros(len(s), dtype=np.int8)
    sig[10] = -1
    inst = get_instrument("XAUUSD")
    res = run_backtest(s, sig, np.full(len(s), 50.0), np.full(len(s), 50.0), 3, BacktestConfig(cost=zero_cost(inst)))
    t = res.trades[0]
    assert t["exit_reason"] == "time" and t["entry_bar"] == 11 and t["exit_bar"] == 14
    sig2 = np.zeros(len(s), dtype=np.int8)
    sig2[35] = 1
    res2 = run_backtest(s, sig2, np.full(len(s), 50.0), np.full(len(s), 50.0), 100, BacktestConfig(cost=zero_cost(inst)))
    assert res2.trades[0]["exit_reason"] == "end_of_data"


def test_last_bar_signal_is_never_executed():
    s = series(flat(30))
    sig = np.zeros(len(s), dtype=np.int8)
    sig[-1] = 1
    res = run_backtest(s, sig, np.full(len(s), 5.0), np.full(len(s), 5.0), 5)
    assert res.trades == []


def test_size_below_min_lot_is_skipped():
    s = series(flat(30))
    sig = np.zeros(len(s), dtype=np.int8)
    sig[5] = 1
    # 100 USD capital, 0.5% risk = 0.5 USD; 1 lot XAU with a 50 USD stop -> far below 0.01 lot
    res = run_backtest(s, sig, np.full(len(s), 50.0), np.full(len(s), 50.0), 5,
                       BacktestConfig(initial_capital=100.0, risk_per_trade=0.005))
    assert res.trades == [] and res.diagnostics["skipped_size"] == 1


def test_partial_fill_limited_by_volume():
    cs = [Candle(1_700_000_000 // 3600 * 3600 + i * 3600, 100.0, 101.0, 99.0, 100.0, 2.0) for i in range(30)]
    s = CandleSeries.from_candles("SOLUSDT", "1h", "test", cs)
    sig = np.zeros(len(s), dtype=np.int8)
    sig[5] = 1
    res = run_backtest(s, sig, np.full(len(s), 0.5), np.full(len(s), 0.5), 3,
                       BacktestConfig(initial_capital=100_000, risk_per_trade=0.01, participation_rate=0.05))
    assert res.trades[0]["partial"] is True
    assert res.trades[0]["lots"] == pytest.approx(0.1)  # 5% of 2.0 SOL volume


def test_usdjpy_pnl_converted_to_usd():
    inst = get_instrument("USDJPY")
    size = size_position(inst, 10_000, 0.01, 150.0, 149.5, half_spread=0, slippage=0, commission_rate=0,
                         commission_per_lot=0)
    # loss at stop in JPY = 0.5 * units ; in USD = 0.5*units/149.5..150 -> about 100 USD
    loss_usd = inst.quote_to_usd(0.5 * size.units, 150.0)
    assert loss_usd <= 100.0 + 1e-6 and loss_usd > 90


def test_unknown_instrument_refused():
    with pytest.raises(UnknownInstrument):
        get_instrument("DOGEUSDT")


def test_metrics_drawdown_and_insufficient_sample():
    eq = np.array([100, 110, 99, 120, 90, 130.0])
    mdd, mdd_abs, _ = max_drawdown(eq)
    assert mdd == pytest.approx(0.25) and mdd_abs == pytest.approx(30)
    trades = [{"pnl": 1.0, "r_multiple": 1.0, "side": "long", "bars_held": 2, "commission": 0, "exit_reason": "target"}]
    m = compute_metrics(trades, eq, np.arange(6) * 86400, 100, "1h", "metal")
    assert m["reliable"] is False and "not reliable" in m["reliability_note"]
    assert m["profit_factor"] is None and m["profit_factor_infinite"] is True


def test_check_exit_short_side_spread():
    # short: stop above; spread raises ask -> stop can trigger although mid high < stop
    r = check_exit(-1, 100.0, 100.9, 99.5, stop=101.0, target=95.0, half_spread=0.2, stop_slip=0.0)
    assert r.reason == "stop" and math.isclose(r.exit_price, 101.0)
