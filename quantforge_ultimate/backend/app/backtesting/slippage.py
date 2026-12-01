"""Slippage model: fixed ticks + a fraction of current ATR (worse fills in volatile bars)."""
from __future__ import annotations

import math

from app.backtesting.cost_model import CostModel
from app.utils.instruments import Instrument


def market_slippage(cost: CostModel, inst: Instrument, atr_value: float) -> float:
    vol_part = cost.slippage_atr_frac * atr_value if math.isfinite(atr_value) else 0.0
    return cost.slippage_ticks * inst.tick_size + max(0.0, vol_part)


def adverse(price: float, side: int, amount: float) -> float:
    """Move a fill price against the trader. side=+1 buying, -1 selling."""
    return price + side * amount
