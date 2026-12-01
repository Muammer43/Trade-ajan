"""Optional CCXT adapter (any CCXT exchange with public OHLCV).

CCXT is pure Python and installs on Termux, but it is an *optional*
dependency: if it is not installed the provider reports itself as not
configured rather than failing at import time.
"""
from __future__ import annotations

import os

from app.providers.base import Candle, MarketDataProvider, ProviderError
from app.utils.instruments import INSTRUMENTS, TIMEFRAME_SECONDS

try:  # pragma: no cover - import guard
    import ccxt  # type: ignore
except Exception:  # pragma: no cover
    ccxt = None


class CCXTProvider(MarketDataProvider):
    name = "ccxt"
    description = "CCXT public OHLCV (exchange configurable via QF_CCXT_EXCHANGE)."
    terms_note = "Subject to the selected exchange's public API limits; ccxt enableRateLimit is on."

    def __init__(self, exchange_id: str | None = None):
        self.exchange_id = exchange_id or os.environ.get("QF_CCXT_EXCHANGE", "kraken")
        self._exchange = None

    def configured(self) -> bool:
        return ccxt is not None and hasattr(ccxt, self.exchange_id)

    def supports(self, symbol: str, timeframe: str) -> bool:
        inst = INSTRUMENTS.get(symbol.upper())
        return bool(self.configured() and inst and inst.asset_class == "crypto" and timeframe in TIMEFRAME_SECONDS)

    def _ex(self):
        if self._exchange is None:
            self._exchange = getattr(ccxt, self.exchange_id)({"enableRateLimit": True, "timeout": 20000})
        return self._exchange

    def fetch(self, symbol: str, timeframe: str, start_ts: int | None = None,
              end_ts: int | None = None, limit: int = 1000) -> list[Candle]:
        if not self.supports(symbol, timeframe):
            raise ProviderError("ccxt not installed or symbol unsupported", retryable=False)
        inst = INSTRUMENTS[symbol.upper()]
        market = f"{inst.base}/{inst.quote}"
        try:
            rows = self._ex().fetch_ohlcv(market, timeframe, since=None if start_ts is None else start_ts * 1000,
                                          limit=min(limit, 1000))
        except Exception as exc:  # ccxt raises many types
            raise ProviderError(f"ccxt/{self.exchange_id}: {type(exc).__name__}") from exc
        out = [Candle(int(r[0]) // 1000, float(r[1]), float(r[2]), float(r[3]), float(r[4]),
                      float(r[5]) if r[5] is not None else None) for r in rows]
        if end_ts is not None:
            out = [c for c in out if c.ts <= end_ts]
        return out
