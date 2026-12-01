"""Event-driven bar backtester (one strategy, one instrument, one position at a time).

Timeline for a signal produced at the close of bar t:
  t            : signal computed from bars [0..t]
  e=t+latency  : market order filled at OPEN[e] (ask for longs / bid for shorts) + slippage
  e..          : stop/target checked on every bar from e (intrabar ambiguity -> conservative)
  time exit    : after ``max_hold`` bars, market exit at the next bar's OPEN
The final bar's signal is never executed (there is no next bar).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from app.backtesting.cost_model import CostModel
from app.backtesting.order_simulator import check_exit, partial_fill_units
from app.backtesting.portfolio_simulator import size_position
from app.backtesting.reports import compute_metrics
from app.backtesting.slippage import market_slippage
from app.engine import features as F
from app.providers.base import CandleSeries
from app.utils.instruments import Instrument, get_instrument


@dataclass
class BacktestConfig:
    initial_capital: float = 10_000.0
    risk_per_trade: float = 0.005
    cost: CostModel | None = None
    participation_rate: float | None = 0.05  # max share of bar volume (only if volume is known)
    max_open_positions: int = 1
    leverage_cap: float | None = None
    record_equity: bool = True


@dataclass
class BacktestResult:
    trades: list[dict]
    equity: np.ndarray
    equity_ts: np.ndarray
    metrics: dict
    diagnostics: dict = field(default_factory=dict)


def run_backtest(series: CandleSeries, signals: np.ndarray, stop_dist: np.ndarray, target_dist: np.ndarray,
                 max_hold: int, config: BacktestConfig | None = None, regimes: np.ndarray | None = None,
                 inst: Instrument | None = None, atr_values: np.ndarray | None = None) -> BacktestResult:
    config = config or BacktestConfig()
    inst = inst or get_instrument(series.symbol)
    cost = config.cost or CostModel.for_instrument(inst)
    n = len(series)
    o, h, lo, c = series.open, series.high, series.low, series.close
    vol = series.volume
    atr = atr_values if atr_values is not None else F.atr(h, lo, c, 14)
    hs = cost.half_spread
    lat = max(1, int(cost.latency_bars))
    max_hold = max(1, int(max_hold))

    equity_curve = np.full(n, np.nan)
    equity = config.initial_capital
    trades: list[dict] = []
    diag = {"signals": int(np.count_nonzero(signals[:-1])), "skipped_size": 0, "skipped_partial": 0,
            "skipped_invalid_stop": 0, "ignored_while_in_position": 0, "partial_fills": 0, "skip_reasons": {}}

    sig_idx = np.flatnonzero(signals[: n - lat])
    k = 0
    last_filled = 0
    while k < len(sig_idx):
        t = int(sig_idx[k])
        k += 1
        side = int(signals[t])
        e = t + lat
        if e >= n:
            break
        sd, td = stop_dist[t], target_dist[t]
        if not (math.isfinite(sd) and math.isfinite(td) and sd > 0 and td > 0):
            diag["skipped_invalid_stop"] += 1
            continue
        slip = market_slippage(cost, inst, atr[t] if math.isfinite(atr[t]) else 0.0)
        entry = o[e] + side * (hs + slip)
        stop = entry - side * sd
        target = entry + side * td
        size = size_position(inst, equity, config.risk_per_trade, entry, stop, half_spread=hs, slippage=slip,
                             commission_rate=cost.commission_rate, commission_per_lot=cost.commission_per_lot,
                             leverage_cap=config.leverage_cap)
        if size.lots <= 0:
            diag["skipped_size"] += 1
            diag["skip_reasons"][size.reason] = diag["skip_reasons"].get(size.reason, 0) + 1
            continue
        units = size.units
        bar_vol = vol[e] if np.isfinite(vol[e]) else None
        filled_units = partial_fill_units(units, bar_vol, config.participation_rate if series.has_volume else None)
        partial = filled_units < units - 1e-12
        if partial:
            lots = inst.round_quantity_down(filled_units / inst.contract_size)
            if lots < inst.min_lot:
                diag["skipped_partial"] += 1
                continue
            diag["partial_fills"] += 1
            units = lots * inst.contract_size
        lots = units / inst.contract_size
        entry_notional = inst.quote_to_usd(entry * units, entry)
        comm_in = cost.commission(entry_notional, lots)

        # Fill equity curve for the flat period before entry.
        if config.record_equity:
            equity_curve[last_filled:e] = equity
        exit_price = None
        reason = None
        ambiguous = False
        x = e
        while x < n:
            held = x - e + 1
            stop_slip = market_slippage(cost, inst, atr[x] if math.isfinite(atr[x]) else 0.0)
            chk = check_exit(side, o[x], h[x], lo[x], stop, target, hs, stop_slip)
            if chk.exit_price is not None:
                exit_price, reason, ambiguous = chk.exit_price, chk.reason, chk.ambiguous
                break
            if config.record_equity:
                mark = c[x] - side * hs
                equity_curve[x] = equity - comm_in + inst.quote_to_usd((mark - entry) * side * units, mark)
            if held >= max_hold:
                if x + 1 < n:
                    x += 1
                    exit_price = o[x] - side * (hs + market_slippage(cost, inst, atr[x - 1]))
                    reason = "time"
                else:
                    exit_price = c[x] - side * hs
                    reason = "end_of_data"
                break
            x += 1
        if exit_price is None:  # ran out of data
            x = n - 1
            exit_price = c[x] - side * hs
            reason = "end_of_data"
        exit_notional = inst.quote_to_usd(exit_price * units, exit_price)
        comm_out = cost.commission(exit_notional, lots)
        gross = inst.quote_to_usd((exit_price - entry) * side * units, exit_price)
        pnl = gross - comm_in - comm_out
        equity += pnl
        if config.record_equity:
            equity_curve[x] = equity
        last_filled = x + 1
        trades.append({
            "signal_bar": t, "entry_bar": e, "exit_bar": x, "entry_ts": int(series.ts[e]),
            "exit_ts": int(series.ts[x]), "side": "long" if side > 0 else "short", "lots": round(lots, 8),
            "entry": float(entry), "exit": float(exit_price), "stop": float(stop), "target": float(target),
            "pnl": float(pnl), "gross_pnl": float(gross), "commission": float(comm_in + comm_out),
            "spread_cost": float(inst.quote_to_usd(2 * hs * units, entry)),
            "risk_amount": float(size.risk_amount), "r_multiple": float(pnl / size.risk_amount) if size.risk_amount else 0.0,
            "bars_held": int(x - e + 1), "exit_reason": reason, "ambiguous": bool(ambiguous), "partial": bool(partial),
            "regime": None if regimes is None else str(regimes[t]), "hour": int((series.ts[e] // 3600) % 24),
        })
        if equity <= 0:
            diag["ruined"] = True
            break
        # Skip signals that occurred while in the position.
        while k < len(sig_idx) and sig_idx[k] + lat <= x:
            diag["ignored_while_in_position"] += 1
            k += 1
    if config.record_equity:
        equity_curve[last_filled:] = equity
        equity_curve[0] = config.initial_capital if not np.isfinite(equity_curve[0]) else equity_curve[0]
        # forward-fill any remaining NaNs
        mask = np.isnan(equity_curve)
        if mask.any():
            idx = np.where(~mask, np.arange(n), 0)
            np.maximum.accumulate(idx, out=idx)
            equity_curve = equity_curve[idx]
    metrics = compute_metrics(trades, equity_curve, series.ts, config.initial_capital, series.timeframe,
                              inst.asset_class)
    metrics["ambiguous_trades"] = sum(1 for tr in trades if tr["ambiguous"])
    metrics["ambiguous_share"] = round(metrics["ambiguous_trades"] / len(trades), 4) if trades else 0.0
    diag["cost_model"] = cost.to_dict()
    return BacktestResult(trades=trades, equity=equity_curve, equity_ts=series.ts.copy(), metrics=metrics,
                          diagnostics=diag)
