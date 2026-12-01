"""Data providers, data quality, market calendar and storage tests (offline)."""
import time
from datetime import datetime, timezone

import httpx
import numpy as np
import pytest

from app.core.exceptions import DataUnavailableError
from app.engine import data_engine
from app.providers.base import Candle, CandleSeries, ProviderError
from app.providers.binance_public import BinancePublicProvider
from app.providers.csv_provider import parse_csv
from app.providers.twelve_data import TwelveDataProvider
from app.utils.market_calendar import SessionState, session_state


def ts(s: str) -> int:
    return int(datetime.fromisoformat(s).replace(tzinfo=timezone.utc).timestamp())


def test_twelve_data_uses_header_auth_and_utc():
    seen = {}

    def handler(req: httpx.Request):
        seen["auth"] = req.headers.get("authorization")
        seen["params"] = dict(req.url.params)
        return httpx.Response(200, json={"status": "ok", "values": [
            {"datetime": "2026-11-30 10:00:00", "open": "1", "high": "2", "low": "0.5", "close": "1.5"},
            {"datetime": "2026-11-30 09:00:00", "open": "1", "high": "2", "low": "0.5", "close": "1"}]})

    p = TwelveDataProvider("secret-key-123", client=httpx.Client(transport=httpx.MockTransport(handler)))
    out = p.fetch("XAUUSD", "1h", limit=2)
    assert seen["auth"] == "apikey secret-key-123"
    assert "apikey" not in seen["params"] and seen["params"]["timezone"] == "UTC"
    assert [c.ts for c in out] == sorted(c.ts for c in out)
    assert out[0].volume is None


def test_twelve_data_errors_and_missing_key():
    def handler(req):
        return httpx.Response(200, json={"status": "error", "code": 401, "message": "invalid api key"})

    p = TwelveDataProvider("bad-key-0000", client=httpx.Client(transport=httpx.MockTransport(handler)))
    with pytest.raises(ProviderError):
        p.fetch("EURUSD", "1h")
    with pytest.raises(ProviderError):
        TwelveDataProvider(None).fetch("EURUSD", "1h")
    assert not TwelveDataProvider(None).configured()


def test_binance_paginates_and_falls_back_host():
    calls = []

    def handler(req: httpx.Request):
        calls.append(str(req.url.host))
        if req.url.host == "bad.example":
            return httpx.Response(451)
        start = int(req.url.params["startTime"]) // 1000
        lim = int(req.url.params["limit"])
        rows = [[(start + i * 3600) * 1000, "1", "2", "0.5", "1.5", "10", 0, "0", 0, "0", "0", "0"] for i in range(lim)]
        return httpx.Response(200, json=rows)

    p = BinancePublicProvider(client=httpx.Client(transport=httpx.MockTransport(handler)),
                              hosts=["https://bad.example", "https://good.example"])
    out = p.fetch("BTCUSDT", "1h", limit=2500)
    assert len(out) == 2500 and len({c.ts for c in out}) == 2500
    assert "bad.example" in calls and "good.example" in calls


def test_csv_parser_formats_and_errors():
    text = "time,open,high,low,close,volume\n2026-01-05 10:00,1,2,0.5,1.5,3\n1767610800000,1,2,0.5,1.4,\nbad,1,1,1,1,1\n"
    candles, errors = parse_csv(text)
    assert len(candles) == 2 and len(errors) == 1
    assert candles[1].ts == 1767610800 and candles[1].volume is None


def test_calendar_weekends():
    assert session_state("forex", ts("2026-11-28 12:00:00")) == SessionState.CLOSED  # Saturday
    assert session_state("forex", ts("2026-11-30 12:00:00")) == SessionState.OPEN  # Monday
    assert session_state("crypto", ts("2026-11-28 12:00:00")) == SessionState.OPEN
    assert session_state("metal", ts("2026-11-27 21:00:00")) == SessionState.UNCERTAIN  # Friday close window


def _series(symbol, stamps, prices=None):
    prices = prices or [100.0] * len(stamps)
    cs = [Candle(t, p, p + 1, p - 1, p, None) for t, p in zip(stamps, prices)]
    return CandleSeries.from_candles(symbol, "1h", "t", cs)


def test_quality_weekend_gap_not_missing_but_weekday_gap_is():
    # Friday 10:00 -> Monday 10:00 hourly, minus the weekend (closed) and minus Monday 03:00-05:00
    start, end = ts("2026-11-27 10:00:00"), ts("2026-11-30 10:00:00")
    stamps = [t for t in range(start, end, 3600) if session_state("forex", t) != SessionState.CLOSED]
    stamps = [t for t in stamps if not ts("2026-11-30 03:00:00") <= t < ts("2026-11-30 06:00:00")]
    r = data_engine.quality_check(_series("EURUSD", stamps), now=end + 3600)
    assert r["missing_bars"] == 3
    assert r["stale"] is False


def test_quality_detects_ohlc_violation_jump_and_staleness():
    stamps = [ts("2026-11-30 00:00:00") + i * 3600 for i in range(200)]
    prices = list(100 + np.cumsum(np.random.default_rng(1).normal(0, 0.1, 200)))
    prices[150] = prices[149] * 1.5  # abnormal jump
    s = _series("BTCUSDT", stamps, prices)
    s.high[10] = s.low[10] - 1  # OHLC violation
    r = data_engine.quality_check(s, now=stamps[-1] + 3600 * 10)
    assert r["ohlc_violations"] == 1 and r["abnormal_moves"] >= 1 and r["stale"] is True
    assert r["score"] < 100


def test_store_dedupes_and_never_mixes_demo(db):
    c = [Candle(1_700_000_000 // 3600 * 3600 + i * 3600, 1, 2, 0.5, 1.5, None) for i in range(10)]
    data_engine.store_candles(db, "EURUSD", "1h", "twelve_data", c)
    data_engine.store_candles(db, "EURUSD", "1h", "twelve_data", c[5:])  # duplicates upserted
    data_engine.store_candles(db, "EURUSD", "1h", "demo", c, is_demo=True)
    s = data_engine.load_series(db, "EURUSD", "1h")
    assert len(s) == 10 and s.provider == "twelve_data" and not s.is_demo


def test_no_data_is_reported_not_faked(db):
    with pytest.raises(DataUnavailableError):
        data_engine.load_series(db, "GBPUSD", "1h")
    # demo-only data is invisible unless demo mode is on
    c = [Candle(1_700_000_000 // 3600 * 3600 + i * 3600, 1, 2, 0.5, 1.5, None) for i in range(10)]
    data_engine.store_candles(db, "GBPUSD", "1h", "demo", c, is_demo=True)
    with pytest.raises(DataUnavailableError):
        data_engine.load_series(db, "GBPUSD", "1h")
    assert data_engine.load_series(db, "GBPUSD", "1h", allow_demo=True).is_demo


def test_sync_without_provider_raises(db):
    # No Twelve Data key and demo mode off -> explicit error, no fake fallback
    with pytest.raises(DataUnavailableError):
        data_engine.sync_symbol(db, "XAUUSD", "1h")


def test_sync_drops_forming_bar(db):
    class Fake:
        name, is_demo, data_kind = "fake", False, "ohlc"

        def configured(self):
            return True

        def supports(self, s, tf):
            return True

        def fetch(self, *a, **k):
            now = int(time.time()) // 3600 * 3600
            return [Candle(now - i * 3600, 1, 2, 0.5, 1.5, 1) for i in range(5, -1, -1)]

    data_engine.set_provider_override("binance_public", Fake())
    try:
        r = data_engine.sync_symbol(db, "BTCUSDT", "1h", bars=6)
        assert r["forming_bar_dropped"] if "forming_bar_dropped" in r else r["quality"]["forming_bar_dropped"] == 1
        s = data_engine.load_series(db, "BTCUSDT", "1h")
        assert s.ts[-1] + 3600 <= time.time()
    finally:
        data_engine.set_provider_override("binance_public", None)
