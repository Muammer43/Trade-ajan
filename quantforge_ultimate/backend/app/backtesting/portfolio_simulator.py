"""Risk-based position sizing shared by the backtester and the paper broker."""
from __future__ import annotations

import math
from dataclasses import dataclass

from app.utils.instruments import Instrument


@dataclass
class SizeResult:
    lots: float
    units: float
    risk_amount: float  # USD lost if the stop is hit (incl. estimated exit costs)
    notional_usd: float
    margin_usd: float
    reason: str | None = None  # set when lots == 0


def size_position(inst: Instrument, equity: float, risk_fraction: float, entry_price: float,
                  stop_price: float, *, half_spread: float, slippage: float, commission_rate: float,
                  commission_per_lot: float, leverage_cap: float | None = None,
                  max_margin_fraction: float = 0.9) -> SizeResult:
    """Lots such that (stop distance + exit costs) * units <= equity * risk_fraction.

    Stop distance, transaction costs and size are computed together: the cost
    of reaching the stop (exit spread + slippage + commission) is included in
    the risk budget, so wide spreads automatically shrink the position.
    """
    if equity <= 0 or not math.isfinite(entry_price) or not math.isfinite(stop_price):
        return SizeResult(0, 0, 0, 0, 0, "invalid inputs")
    stop_dist = abs(entry_price - stop_price)
    if stop_dist <= inst.tick_size:
        return SizeResult(0, 0, 0, 0, 0, "stop distance below one tick")
    budget = equity * risk_fraction
    # Per unit of base: price risk + exit spread + slippage, converted to USD.
    per_unit_quote = stop_dist + half_spread + slippage
    per_unit_usd = inst.quote_to_usd(per_unit_quote, entry_price)
    per_unit_comm = inst.quote_to_usd(entry_price, entry_price) * commission_rate * 2
    per_lot_usd = (per_unit_usd + per_unit_comm) * inst.contract_size + commission_per_lot * 2
    lots = inst.round_quantity_down(budget / per_lot_usd)
    lev = min(leverage_cap or inst.max_leverage, inst.max_leverage)
    notional_per_lot = inst.quote_to_usd(entry_price * inst.contract_size, entry_price)
    max_lots_margin = inst.round_quantity_down(equity * max_margin_fraction * lev / notional_per_lot)
    if lots > max_lots_margin:
        lots = max_lots_margin
    if lots < inst.min_lot:
        return SizeResult(0, 0, 0, 0, 0, f"size below minimum lot ({inst.min_lot}) for this risk budget")
    notional = notional_per_lot * lots
    if notional < inst.min_notional:
        return SizeResult(0, 0, 0, 0, 0, f"notional below exchange minimum ({inst.min_notional})")
    return SizeResult(lots=lots, units=lots * inst.contract_size, risk_amount=per_lot_usd * lots,
                      notional_usd=notional, margin_usd=notional / lev)
