"""Verified contract specifications.

Every number here is either taken from the exchange (Binance spot
``/api/v3/exchangeInfo``, checked 2026-12-01) or is the industry-standard
retail CFD/FX convention (100 oz per XAUUSD lot, 100,000 units per FX lot).
Default spreads/commissions are *conservative assumptions* used for
simulation only and are clearly exposed in the API so users can change them.

Unknown symbols are refused: the paper broker and the backtester will not
open a position on an instrument whose contract is not described here.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass

from app.core.exceptions import UnknownInstrument

TIMEFRAME_SECONDS: dict[str, int] = {
    "1m": 60,
    "5m": 300,
    "15m": 900,
    "30m": 1800,
    "1h": 3600,
    "4h": 14400,
    "1d": 86400,
}


@dataclass(frozen=True)
class Instrument:
    symbol: str
    asset_class: str  # metal | forex | crypto
    base: str
    quote: str
    contract_size: float  # units of base per 1 lot (crypto: 1 lot = 1 coin)
    tick_size: float
    pip_size: float
    lot_step: float
    min_lot: float
    min_notional: float
    default_spread: float  # in price units
    commission_rate: float  # fraction of notional per side
    commission_per_lot: float  # account currency per lot per side
    max_leverage: float  # simulated margin leverage
    twelve_data_symbol: str | None
    binance_symbol: str | None
    spec_source: str

    def to_dict(self) -> dict:
        return asdict(self)

    def round_quantity_down(self, lots: float) -> float:
        if lots <= 0:
            return 0.0
        steps = math.floor(lots / self.lot_step + 1e-9)
        q = steps * self.lot_step
        return round(q, 10)

    def round_price(self, price: float) -> float:
        return round(round(price / self.tick_size) * self.tick_size, 10)

    def units(self, lots: float) -> float:
        return lots * self.contract_size

    def quote_to_usd(self, amount_quote: float, price: float) -> float:
        """Convert a P&L amount in quote currency to USD (account currency).

        Supported: quote in USD/USDT (identity — USDT is treated as USD, a
        documented simplification) or base == USD (divide by price).
        """
        if self.quote in ("USD", "USDT"):
            return amount_quote
        if self.base == "USD":
            return amount_quote / price
        raise UnknownInstrument(f"no USD conversion path for {self.symbol}")


_FX_SOURCE = "Standard FX lot convention (100,000 base units); spread is a conservative retail assumption"
_XAU_SOURCE = "Standard XAUUSD CFD lot (100 troy oz), tick 0.01; spread is a conservative retail assumption"
_BINANCE_SOURCE = "Binance spot exchangeInfo (PRICE_FILTER / LOT_SIZE / NOTIONAL), taker fee 0.1%"


def _fx(symbol: str, base: str, quote: str, tick: float, pip: float, spread: float) -> Instrument:
    return Instrument(
        symbol=symbol, asset_class="forex", base=base, quote=quote, contract_size=100_000,
        tick_size=tick, pip_size=pip, lot_step=0.01, min_lot=0.01, min_notional=0.0,
        default_spread=spread, commission_rate=0.0, commission_per_lot=3.5, max_leverage=30.0,
        twelve_data_symbol=f"{base}/{quote}", binance_symbol=None, spec_source=_FX_SOURCE,
    )


def _crypto(symbol: str, base: str, step: float, min_qty: float) -> Instrument:
    return Instrument(
        symbol=symbol, asset_class="crypto", base=base, quote="USDT", contract_size=1.0,
        tick_size=0.01, pip_size=0.01, lot_step=step, min_lot=min_qty, min_notional=5.0,
        default_spread=0.02, commission_rate=0.001, commission_per_lot=0.0, max_leverage=1.0,
        twelve_data_symbol=None, binance_symbol=symbol, spec_source=_BINANCE_SOURCE,
    )


INSTRUMENTS: dict[str, Instrument] = {
    "XAUUSD": Instrument(
        symbol="XAUUSD", asset_class="metal", base="XAU", quote="USD", contract_size=100.0,
        tick_size=0.01, pip_size=0.1, lot_step=0.01, min_lot=0.01, min_notional=0.0,
        default_spread=0.30, commission_rate=0.0, commission_per_lot=0.0, max_leverage=20.0,
        twelve_data_symbol="XAU/USD", binance_symbol=None, spec_source=_XAU_SOURCE,
    ),
    "EURUSD": _fx("EURUSD", "EUR", "USD", 0.00001, 0.0001, 0.00010),
    "GBPUSD": _fx("GBPUSD", "GBP", "USD", 0.00001, 0.0001, 0.00014),
    "AUDUSD": _fx("AUDUSD", "AUD", "USD", 0.00001, 0.0001, 0.00012),
    "USDJPY": _fx("USDJPY", "USD", "JPY", 0.001, 0.01, 0.012),
    "USDCHF": _fx("USDCHF", "USD", "CHF", 0.00001, 0.0001, 0.00014),
    "USDCAD": _fx("USDCAD", "USD", "CAD", 0.00001, 0.0001, 0.00015),
    "BTCUSDT": _crypto("BTCUSDT", "BTC", 0.00001, 0.00001),
    "ETHUSDT": _crypto("ETHUSDT", "ETH", 0.0001, 0.0001),
    "SOLUSDT": _crypto("SOLUSDT", "SOL", 0.001, 0.001),
}


def get_instrument(symbol: str) -> Instrument:
    inst = INSTRUMENTS.get(symbol.upper())
    if inst is None:
        raise UnknownInstrument(f"Contract specification for '{symbol}' is unknown; trading is refused.")
    return inst


def market_of(symbol: str) -> str:
    return get_instrument(symbol).asset_class


def timeframe_seconds(tf: str) -> int:
    try:
        return TIMEFRAME_SECONDS[tf]
    except KeyError as exc:
        raise ValueError(f"unsupported timeframe {tf}") from exc
