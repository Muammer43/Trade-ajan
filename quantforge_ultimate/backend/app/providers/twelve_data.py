"""Twelve Data adapter (XAU/USD and FX).

* The API key is sent in the ``Authorization: apikey ...`` header, never in the
  URL, so it cannot leak through access logs.
* ``timezone=UTC`` is always requested: without it, Twelve Data returns bar
  times in the exchange time zone.
* Free plan: 8 requests / minute, 800 / day. A client-side limiter enforces
  the per-minute quota.
* Spot FX/metal volume is not reported (no centralised exchange) -> NaN.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone

import httpx

from app.providers.base import Candle, MarketDataProvider, ProviderError, RateLimiter
from app.utils.instruments import INSTRUMENTS

_INTERVALS = {"1m": "1min", "5m": "5min", "15m": "15min", "30m": "30min", "1h": "1h", "4h": "4h", "1d": "1day"}
_LIMITER = RateLimiter(max_calls=8, per_seconds=61)


def _fmt(ts: int) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _parse_dt(s: str) -> int:
    fmt = "%Y-%m-%d %H:%M:%S" if " " in s else "%Y-%m-%d"
    return int(datetime.strptime(s, fmt).replace(tzinfo=timezone.utc).timestamp())


class TwelveDataProvider(MarketDataProvider):
    name = "twelve_data"
    description = "Twelve Data REST time_series (XAU/USD, FX majors)."
    terms_note = ("Free plan: 8 req/min, 800 req/day; intraday data may be delayed; "
                  "redistribution is not permitted by the Twelve Data terms.")

    BASE_URL = "https://api.twelvedata.com"

    def __init__(self, api_key: str | None, client: httpx.Client | None = None, limiter: RateLimiter | None = None):
        self.api_key = api_key
        self._client = client
        self._limiter = limiter or _LIMITER

    def configured(self) -> bool:
        return bool(self.api_key)

    def supports(self, symbol: str, timeframe: str) -> bool:
        inst = INSTRUMENTS.get(symbol.upper())
        return bool(inst and inst.twelve_data_symbol and timeframe in _INTERVALS)

    def _client_or_new(self) -> httpx.Client:
        return self._client or httpx.Client(timeout=20.0)

    def fetch(self, symbol: str, timeframe: str, start_ts: int | None = None,
              end_ts: int | None = None, limit: int = 1000) -> list[Candle]:
        if not self.configured():
            raise ProviderError("Twelve Data API key is not configured", retryable=False)
        if not self.supports(symbol, timeframe):
            raise ProviderError(f"{symbol} {timeframe} not supported by Twelve Data", retryable=False)
        inst = INSTRUMENTS[symbol.upper()]
        params: dict[str, str | int] = {
            "symbol": inst.twelve_data_symbol, "interval": _INTERVALS[timeframe],
            "outputsize": max(1, min(int(limit), 5000)), "timezone": "UTC", "order": "ASC",
        }
        if start_ts is not None:
            params["start_date"] = _fmt(start_ts)
        if end_ts is not None:
            params["end_date"] = _fmt(end_ts)
        self._limiter.acquire()
        client = self._client_or_new()
        try:
            resp = client.get(f"{self.BASE_URL}/time_series", params=params,
                              headers={"Authorization": f"apikey {self.api_key}"})
        except httpx.HTTPError as exc:
            raise ProviderError(f"network error: {type(exc).__name__}") from exc
        finally:
            if self._client is None:
                client.close()
        if resp.status_code == 429:
            raise ProviderError("Twelve Data rate limit reached")
        if resp.status_code >= 400:
            raise ProviderError(f"Twelve Data HTTP {resp.status_code}", retryable=resp.status_code >= 500)
        payload = resp.json()
        if payload.get("status") == "error":
            code = payload.get("code")
            msg = str(payload.get("message", "unknown error"))[:200]
            if code == 400 and "No data" in msg:
                return []
            raise ProviderError(f"Twelve Data error {code}: {msg}", retryable=code in (429, 500, 503))
        out: list[Candle] = []
        for row in payload.get("values", []):
            try:
                vol = row.get("volume")
                out.append(Candle(
                    ts=_parse_dt(row["datetime"]), open=float(row["open"]), high=float(row["high"]),
                    low=float(row["low"]), close=float(row["close"]),
                    volume=float(vol) if vol not in (None, "", "0") else None,
                ))
            except (KeyError, ValueError):
                continue
        out.sort(key=lambda c: c.ts)
        return out

    def usage(self) -> dict:
        if not self.configured():
            return {"configured": False}
        client = self._client_or_new()
        try:
            r = client.get(f"{self.BASE_URL}/api_usage", headers={"Authorization": f"apikey {self.api_key}"})
            return {"configured": True, **r.json(), "checked_at": time.time()}
        except Exception as exc:  # pragma: no cover - network
            return {"configured": True, "error": type(exc).__name__}
        finally:
            if self._client is None:
                client.close()
