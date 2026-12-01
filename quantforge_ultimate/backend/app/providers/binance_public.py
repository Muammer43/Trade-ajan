"""Binance public market data (no API key).

Uses ``data-api.binance.vision`` (Binance's public market-data-only mirror)
by default; ``api.binance.com`` is geo-restricted in some regions (HTTP 451).
Both hosts can be configured via ``QF_BINANCE_HOSTS``.
"""
from __future__ import annotations

import os

import httpx

from app.providers.base import Candle, MarketDataProvider, ProviderError, RateLimiter
from app.utils.instruments import INSTRUMENTS, TIMEFRAME_SECONDS

_LIMITER = RateLimiter(max_calls=300, per_seconds=60)  # far below Binance's weight limits


class BinancePublicProvider(MarketDataProvider):
    name = "binance_public"
    description = "Binance spot public klines (no key)."
    terms_note = "Public market data; request weight limit 6000/min per IP. Data is real-time."

    def __init__(self, client: httpx.Client | None = None, hosts: list[str] | None = None):
        env_hosts = os.environ.get("QF_BINANCE_HOSTS")
        self.hosts = hosts or (env_hosts.split(",") if env_hosts else
                               ["https://data-api.binance.vision", "https://api.binance.com"])
        self._client = client

    def configured(self) -> bool:
        return True

    def supports(self, symbol: str, timeframe: str) -> bool:
        inst = INSTRUMENTS.get(symbol.upper())
        return bool(inst and inst.binance_symbol and timeframe in TIMEFRAME_SECONDS)

    def _get(self, client: httpx.Client, path: str, params: dict) -> list:
        last_err = "no host"
        for host in self.hosts:
            try:
                _LIMITER.acquire()
                r = client.get(f"{host}{path}", params=params)
            except httpx.HTTPError as exc:
                last_err = f"{host}: {type(exc).__name__}"
                continue
            if r.status_code == 200:
                return r.json()
            last_err = f"{host}: HTTP {r.status_code}"
            if r.status_code == 400:
                raise ProviderError(f"Binance rejected request: {r.text[:160]}", retryable=False)
        raise ProviderError(f"Binance unavailable ({last_err})")

    def fetch(self, symbol: str, timeframe: str, start_ts: int | None = None,
              end_ts: int | None = None, limit: int = 1000) -> list[Candle]:
        if not self.supports(symbol, timeframe):
            raise ProviderError(f"{symbol} {timeframe} not supported by Binance", retryable=False)
        inst = INSTRUMENTS[symbol.upper()]
        step = TIMEFRAME_SECONDS[timeframe]
        client = self._client or httpx.Client(timeout=20.0)
        out: dict[int, Candle] = {}
        try:
            remaining = max(1, int(limit))
            cursor = start_ts
            if cursor is None and remaining > 1000:
                import time as _t
                cursor = (int(_t.time()) // step - remaining) * step
            while remaining > 0:
                params: dict = {"symbol": inst.binance_symbol, "interval": timeframe, "limit": min(1000, remaining)}
                if cursor is not None:
                    params["startTime"] = int(cursor) * 1000
                if end_ts is not None:
                    params["endTime"] = int(end_ts) * 1000
                rows = self._get(client, "/api/v3/klines", params)
                if not rows:
                    break
                for r in rows:
                    ts = int(r[0]) // 1000
                    out[ts] = Candle(ts, float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5]))
                remaining -= len(rows)
                if cursor is None or len(rows) < params["limit"]:
                    break
                cursor = int(rows[-1][0]) // 1000 + step
        finally:
            if self._client is None:
                client.close()
        return sorted(out.values(), key=lambda c: c.ts)
