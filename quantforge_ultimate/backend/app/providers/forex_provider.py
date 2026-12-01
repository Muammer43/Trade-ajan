"""ECB reference rates via the Frankfurter API (no key).

This source publishes ONE daily reference fixing per currency (about 16:00
CET). It has no open/high/low and no intraday data, therefore it is never used
to backtest or to trade. It is used as an *independent cross-check* of daily
FX closes from the primary provider (Data Integrity Monitor).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import httpx

from app.providers.base import Candle, MarketDataProvider, ProviderError
from app.utils.instruments import INSTRUMENTS


class ECBReferenceProvider(MarketDataProvider):
    name = "ecb_reference"
    data_kind = "close_only"
    description = "ECB daily reference fixings via api.frankfurter.dev (cross-check only)."
    terms_note = "Free, no key. One fixing per business day; not tradable prices."
    BASE_URL = "https://api.frankfurter.dev/v1"

    def __init__(self, client: httpx.Client | None = None):
        self._client = client

    def configured(self) -> bool:
        return True

    def supports(self, symbol: str, timeframe: str) -> bool:
        inst = INSTRUMENTS.get(symbol.upper())
        return bool(inst and inst.asset_class == "forex" and timeframe == "1d")

    def fetch(self, symbol: str, timeframe: str, start_ts: int | None = None,
              end_ts: int | None = None, limit: int = 1000) -> list[Candle]:
        if not self.supports(symbol, timeframe):
            raise ProviderError("ECB reference only supports FX majors on 1d", retryable=False)
        inst = INSTRUMENTS[symbol.upper()]
        end = date.today() if end_ts is None else datetime.fromtimestamp(end_ts, tz=timezone.utc).date()
        start = end - timedelta(days=min(limit, 365) * 7 // 5 + 5) if start_ts is None else \
            datetime.fromtimestamp(start_ts, tz=timezone.utc).date()
        client = self._client or httpx.Client(timeout=20.0)
        try:
            r = client.get(f"{self.BASE_URL}/{start.isoformat()}..{end.isoformat()}",
                           params={"base": inst.base, "symbols": inst.quote})
        except httpx.HTTPError as exc:
            raise ProviderError(f"ECB reference network error: {type(exc).__name__}") from exc
        finally:
            if self._client is None:
                client.close()
        if r.status_code != 200:
            raise ProviderError(f"ECB reference HTTP {r.status_code}")
        rates = r.json().get("rates", {})
        out = []
        for d, row in sorted(rates.items()):
            px = row.get(inst.quote)
            if px is None:
                continue
            ts = int(datetime.fromisoformat(d).replace(tzinfo=timezone.utc).timestamp())
            out.append(Candle(ts, float(px), float(px), float(px), float(px), None))
        return out[-limit:]
