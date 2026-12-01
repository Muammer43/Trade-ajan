"""Transaction-cost model: spread, commission, slippage and latency."""
from __future__ import annotations

from dataclasses import asdict, dataclass

from app.utils.instruments import Instrument


@dataclass
class CostModel:
    spread: float  # full bid/ask spread in price units
    commission_rate: float  # fraction of notional per side
    commission_per_lot: float  # account currency per lot per side
    slippage_ticks: float = 1.0  # fixed slippage per market fill, in ticks
    slippage_atr_frac: float = 0.02  # extra volatility-proportional slippage (fraction of ATR)
    latency_bars: int = 1  # decision at close of t -> earliest fill at open of t+latency
    spread_multiplier: float = 1.0

    @classmethod
    def for_instrument(cls, inst: Instrument, **overrides) -> "CostModel":
        base = cls(spread=inst.default_spread, commission_rate=inst.commission_rate,
                   commission_per_lot=inst.commission_per_lot)
        for k, v in overrides.items():
            if v is not None and hasattr(base, k):
                setattr(base, k, type(getattr(base, k))(v))
        if base.latency_bars < 1:
            base.latency_bars = 1  # never allow same-bar execution of a close-based signal
        return base

    @property
    def half_spread(self) -> float:
        return self.spread * self.spread_multiplier / 2.0

    def commission(self, notional_usd: float, lots: float) -> float:
        return abs(notional_usd) * self.commission_rate + abs(lots) * self.commission_per_lot

    def to_dict(self) -> dict:
        return asdict(self)
