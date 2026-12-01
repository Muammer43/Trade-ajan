"""DEMO data provider.

Generates a synthetic, reproducible price path (GARCH(1,1)-like volatility
clustering with occasional jumps). Every candle it produces is stored with
``is_demo=True`` and ``provider='demo'`` and the API/UI label it as DEMO. It is
only used when demo mode is explicitly enabled or inside tests; it is never a
fallback for a failing real provider.
"""
from __future__ import annotations

import time

import numpy as np

from app.providers.base import Candle, MarketDataProvider
from app.utils.instruments import INSTRUMENTS, TIMEFRAME_SECONDS
from app.utils.market_calendar import SessionState, session_state

_START_PRICES = {"XAUUSD": 2400.0, "EURUSD": 1.08, "GBPUSD": 1.27, "AUDUSD": 0.66, "USDJPY": 150.0,
                 "USDCHF": 0.88, "USDCAD": 1.36, "BTCUSDT": 60000.0, "ETHUSDT": 3000.0, "SOLUSDT": 150.0}


def synthetic_candles(symbol: str, timeframe: str, n: int, seed: int = 7, end_ts: int | None = None,
                      respect_calendar: bool = True) -> list[Candle]:
    inst = INSTRUMENTS[symbol]
    step = TIMEFRAME_SECONDS[timeframe]
    end_ts = end_ts if end_ts is not None else (int(time.time()) // step) * step - step
    rng = np.random.default_rng(seed)
    # Annualised vol ~ 15% FX/metal, 60% crypto, scaled to bar size.
    ann = 0.6 if inst.asset_class == "crypto" else 0.15
    base_sigma = ann * np.sqrt(step / (365 * 86400))
    omega, alpha, beta = base_sigma**2 * 0.05, 0.08, 0.87
    var = base_sigma**2
    price = _START_PRICES.get(symbol, 100.0)
    out: list[Candle] = []
    ts = end_ts - (n * 2) * step
    while len(out) < n and ts <= end_ts:
        if respect_calendar and session_state(inst.asset_class, ts) == SessionState.CLOSED:
            ts += step
            continue
        z = rng.standard_t(5) / np.sqrt(5 / 3)
        if rng.random() < 0.003:
            z *= 4
        ret = np.sqrt(var) * z
        var = omega + alpha * ret**2 + beta * var
        o = price
        c = o * np.exp(ret)
        wick = abs(rng.normal(0, np.sqrt(var))) * o
        h = max(o, c) + wick * rng.random()
        lo = min(o, c) - wick * rng.random()
        vol = float(abs(rng.normal(1000, 300))) if inst.asset_class == "crypto" else None
        out.append(Candle(int(ts), inst.round_price(o), inst.round_price(h), inst.round_price(lo),
                          inst.round_price(c), vol))
        price = c
        ts += step
    return out[-n:]


class DemoProvider(MarketDataProvider):
    name = "demo"
    is_demo = True
    description = "Synthetic DEMO data (clearly labelled; never shown as live)."
    terms_note = "Synthetic. Not market data."

    def __init__(self, seed: int = 7):
        self.seed = seed

    def configured(self) -> bool:
        return True

    def supports(self, symbol: str, timeframe: str) -> bool:
        return symbol.upper() in INSTRUMENTS and timeframe in TIMEFRAME_SECONDS

    def fetch(self, symbol: str, timeframe: str, start_ts: int | None = None,
              end_ts: int | None = None, limit: int = 1000) -> list[Candle]:
        seed = self.seed + sum(map(ord, symbol + timeframe))
        candles = synthetic_candles(symbol.upper(), timeframe, limit, seed=seed, end_ts=end_ts)
        if start_ts is not None:
            candles = [c for c in candles if c.ts >= start_ts]
        return candles
