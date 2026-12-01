"""Multi-market data engine: provider routing, storage, sync and quality control."""
from __future__ import annotations

import time

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import DataUnavailableError
from app.core.logging import get_logger
from app.models.entities import Candle as CandleRow
from app.models.entities import DataQualityReport, ProviderStatus
from app.providers.base import Candle, CandleSeries, MarketDataProvider, ProviderError
from app.providers.binance_public import BinancePublicProvider
from app.providers.ccxt_provider import CCXTProvider
from app.providers.forex_provider import ECBReferenceProvider
from app.providers.mock_provider import DemoProvider
from app.providers.twelve_data import TwelveDataProvider
from app.utils.instruments import INSTRUMENTS, get_instrument, timeframe_seconds
from app.utils.market_calendar import SessionState, expected_bar, session_state

log = get_logger("data_engine")

# ----------------------------------------------------------------- providers
_provider_overrides: dict[str, MarketDataProvider] = {}


def set_provider_override(name: str, provider: MarketDataProvider | None) -> None:
    """Tests inject offline providers here."""
    if provider is None:
        _provider_overrides.pop(name, None)
    else:
        _provider_overrides[name] = provider


def twelve_data_key(db: Session) -> str | None:
    from app.core.security import get_setting

    return get_setting(db, "twelve_data_api_key") or get_settings().twelve_data_api_key


def demo_mode(db: Session) -> bool:
    from app.core.security import get_setting

    return (get_setting(db, "demo_mode", "false") or "false") == "true"


def all_providers(db: Session) -> dict[str, MarketDataProvider]:
    provs: dict[str, MarketDataProvider] = {
        "twelve_data": TwelveDataProvider(twelve_data_key(db)),
        "binance_public": BinancePublicProvider(),
        "ccxt": CCXTProvider(),
        "ecb_reference": ECBReferenceProvider(),
        "demo": DemoProvider(),
    }
    provs.update(_provider_overrides)
    return provs


def provider_chain(db: Session, symbol: str, timeframe: str) -> list[MarketDataProvider]:
    """Ordered list of OHLC providers for a symbol. Demo only in demo mode."""
    provs = all_providers(db)
    inst = get_instrument(symbol)
    order = ["binance_public", "ccxt"] if inst.asset_class == "crypto" else ["twelve_data"]
    chain = [provs[n] for n in order if n in provs and provs[n].data_kind == "ohlc"
             and provs[n].configured() and provs[n].supports(symbol, timeframe)]
    if demo_mode(db):
        chain.append(provs["demo"])
    return chain


# ----------------------------------------------------------------- storage
def store_candles(db: Session, symbol: str, timeframe: str, provider: str, candles: list[Candle],
                  is_demo: bool = False) -> int:
    if not candles:
        return 0
    now = time.time()
    rows = [dict(symbol=symbol, provider=provider, timeframe=timeframe, ts=c.ts, open=c.open, high=c.high,
                 low=c.low, close=c.close, volume=c.volume, is_demo=is_demo, fetched_at=now) for c in candles]
    for i in range(0, len(rows), 500):
        chunk = rows[i:i + 500]
        stmt = sqlite_insert(CandleRow).values(chunk)
        stmt = stmt.on_conflict_do_update(
            index_elements=["symbol", "provider", "timeframe", "ts"],
            set_={k: stmt.excluded[k] for k in ("open", "high", "low", "close", "volume", "fetched_at")},
        )
        db.execute(stmt)
    db.flush()
    return len(rows)


def available_sources(db: Session, symbol: str, timeframe: str) -> list[dict]:
    q = (select(CandleRow.provider, CandleRow.is_demo, func.count(), func.min(CandleRow.ts), func.max(CandleRow.ts))
         .where(CandleRow.symbol == symbol, CandleRow.timeframe == timeframe)
         .group_by(CandleRow.provider, CandleRow.is_demo))
    return [dict(provider=p, is_demo=bool(d), count=n, first_ts=a, last_ts=b) for p, d, n, a, b in db.execute(q)]


def load_series(db: Session, symbol: str, timeframe: str, *, provider: str | None = None,
                start_ts: int | None = None, end_ts: int | None = None, limit: int | None = None,
                allow_demo: bool | None = None) -> CandleSeries:
    """Load one provider's candles. Providers and demo/real data are never mixed."""
    symbol = symbol.upper()
    get_instrument(symbol)
    if allow_demo is None:
        allow_demo = demo_mode(db)
    sources = [s for s in available_sources(db, symbol, timeframe) if allow_demo or not s["is_demo"]]
    if provider:
        sources = [s for s in sources if s["provider"] == provider]
    if not sources:
        raise DataUnavailableError(
            f"No stored {'' if allow_demo else 'real '}data for {symbol} {timeframe}. "
            "Run a data sync first (Markets → Sync) or configure a data provider.")
    # Prefer real over demo, then the most recent / largest source.
    src = sorted(sources, key=lambda s: (not s["is_demo"], s["last_ts"], s["count"]))[-1]
    q = select(CandleRow).where(CandleRow.symbol == symbol, CandleRow.timeframe == timeframe,
                                CandleRow.provider == src["provider"])
    if start_ts is not None:
        q = q.where(CandleRow.ts >= start_ts)
    if end_ts is not None:
        q = q.where(CandleRow.ts <= end_ts)
    if limit:
        q = q.order_by(CandleRow.ts.desc()).limit(limit)
    rows = db.execute(q).scalars().all()
    candles = [Candle(r.ts, r.open, r.high, r.low, r.close, r.volume) for r in rows]
    if not candles:
        raise DataUnavailableError(f"No {symbol} {timeframe} data in the requested range.")
    series = CandleSeries.from_candles(symbol, timeframe, src["provider"], candles, is_demo=bool(src["is_demo"]))
    series.meta["source"] = src
    return series


# ----------------------------------------------------------------- quality
def quality_check(series: CandleSeries, *, raw_count: int | None = None, now: float | None = None) -> dict:
    """Data-integrity checks. Returns a report with a 0-100 score and a blocking flag."""
    now = now or time.time()
    inst = get_instrument(series.symbol)
    step = timeframe_seconds(series.timeframe)
    n = len(series)
    issues: list[str] = []
    if n == 0:
        return {"score": 0.0, "blocking": True, "bars": 0, "issues": ["no data"]}
    ts = series.ts
    o, h, lo, c = series.open, series.high, series.low, series.close
    duplicates = (raw_count - n) if raw_count is not None else 0
    non_monotonic = int(np.sum(np.diff(ts) <= 0))
    misaligned = int(np.sum(ts % step != 0)) if step < 86400 else 0
    nonpositive = int(np.sum((o <= 0) | (h <= 0) | (lo <= 0) | (c <= 0)))
    ohlc_bad = int(np.sum((h < np.maximum(o, c) - 1e-12) | (lo > np.minimum(o, c) + 1e-12) | (h < lo)))
    # Missing bars where the calendar says the market was certainly open.
    missing = 0
    largest_gap = 0
    if step < 86400:
        gaps = np.where(np.diff(ts) > step)[0]
        for gi in gaps:
            gap_missing = 0
            t = int(ts[gi]) + step
            end = int(ts[gi + 1])
            # cap the scan per gap so a multi-month hole cannot stall the check
            scanned = 0
            while t < end and scanned < 5000:
                if expected_bar(inst.asset_class, t):
                    gap_missing += 1
                t += step
                scanned += 1
            missing += gap_missing
            largest_gap = max(largest_gap, gap_missing)
    # Abnormal returns: robust z-score on log returns (median absolute deviation).
    abnormal = 0
    abnormal_idx: list[int] = []
    if n > 30:
        r = np.diff(np.log(np.maximum(c, 1e-12)))
        # Only consecutive bars: moves across session gaps (weekends) are legitimately larger.
        contiguous = np.diff(ts) == step
        med = np.median(r[contiguous]) if contiguous.any() else np.median(r)
        mad = np.median(np.abs(r[contiguous] - med)) * 1.4826 + 1e-12 if contiguous.any() else 1e-12
        z = np.where(contiguous, np.abs(r - med) / mad, 0.0)
        idx = np.where(z > 15)[0]
        abnormal = int(idx.size)
        abnormal_idx = [int(i + 1) for i in idx[:20]]
    last_close_time = int(ts[-1]) + step
    lag = max(0.0, now - last_close_time)
    market_open_now = session_state(inst.asset_class, int(now)) != SessionState.CLOSED
    stale = bool(market_open_now and lag > max(3 * step, 900))
    expected_total = n + missing
    completeness = n / expected_total if expected_total else 0.0

    score = 100.0
    score -= min(30.0, (1 - completeness) * 300)
    score -= min(25.0, ohlc_bad / n * 2500)
    score -= min(15.0, abnormal / n * 1500)
    score -= min(10.0, duplicates / max(n, 1) * 500)
    score -= 20.0 if non_monotonic or nonpositive else 0.0
    score -= 15.0 if stale else 0.0
    score -= 10.0 if misaligned else 0.0
    score = max(0.0, round(score, 1))
    if missing:
        issues.append(f"{missing} missing bars during open sessions (largest gap {largest_gap})")
    if ohlc_bad:
        issues.append(f"{ohlc_bad} bars violate OHLC consistency")
    if abnormal:
        issues.append(f"{abnormal} abnormal price jumps (robust z>15)")
    if duplicates:
        issues.append(f"{duplicates} duplicate timestamps removed")
    if non_monotonic:
        issues.append("timestamps not strictly increasing")
    if nonpositive:
        issues.append("non-positive prices")
    if misaligned:
        issues.append(f"{misaligned} bars not aligned to the {series.timeframe} grid")
    if stale:
        issues.append(f"data is stale: last bar closed {int(lag // 60)} min ago while the market is open")
    blocking = score < 60 or bool(nonpositive) or bool(non_monotonic) or ohlc_bad / n > 0.01
    return {
        "score": score, "blocking": blocking, "bars": n, "missing_bars": missing, "largest_gap_bars": largest_gap,
        "completeness": round(completeness, 4), "ohlc_violations": ohlc_bad, "abnormal_moves": abnormal,
        "abnormal_bar_indices": abnormal_idx, "duplicates": duplicates, "non_monotonic": non_monotonic,
        "misaligned": misaligned, "stale": stale, "lag_seconds": round(lag, 1),
        "first_ts": int(ts[0]), "last_ts": int(ts[-1]), "provider": series.provider,
        "is_demo": series.is_demo, "issues": issues,
    }


def save_quality_report(db: Session, series: CandleSeries, report: dict) -> DataQualityReport:
    row = DataQualityReport(symbol=series.symbol, timeframe=series.timeframe, provider=series.provider,
                            score=report["score"], blocking=report["blocking"], details=report)
    db.add(row)
    db.flush()
    return row


def latest_quality(db: Session, symbol: str, timeframe: str) -> DataQualityReport | None:
    return db.execute(select(DataQualityReport).where(DataQualityReport.symbol == symbol,
                                                      DataQualityReport.timeframe == timeframe)
                      .order_by(DataQualityReport.created_at.desc()).limit(1)).scalar_one_or_none()


# ----------------------------------------------------------------- sync
def _status_row(db: Session, provider: str, symbol: str, timeframe: str) -> ProviderStatus:
    row = db.execute(select(ProviderStatus).where(ProviderStatus.provider == provider, ProviderStatus.symbol == symbol,
                                                  ProviderStatus.timeframe == timeframe)).scalar_one_or_none()
    if row is None:
        row = ProviderStatus(provider=provider, symbol=symbol, timeframe=timeframe, success_count=0, error_count=0)
        db.add(row)
        db.flush()
    return row


def reliability_score(row: ProviderStatus) -> float:
    total = (row.success_count or 0) + (row.error_count or 0)
    if total == 0:
        return 0.0
    ratio = (row.success_count or 0) / total
    lat = row.latency_ms or 0
    lat_pen = min(0.2, max(0.0, (lat - 1500) / 20000))
    return round(max(0.0, ratio - lat_pen) * 100, 1)


def sync_symbol(db: Session, symbol: str, timeframe: str, *, bars: int = 1000) -> dict:
    """Fetch new candles from the first working provider, store them and run QC."""
    symbol = symbol.upper()
    step = timeframe_seconds(timeframe)
    chain = provider_chain(db, symbol, timeframe)
    if not chain:
        raise DataUnavailableError(f"No configured data provider for {symbol} {timeframe}. "
                                   "Add a Twelve Data API key (XAU/FX) or enable demo mode.")
    errors = []
    for prov in chain:
        status = _status_row(db, prov.name, symbol, timeframe)
        last = db.execute(select(func.max(CandleRow.ts)).where(
            CandleRow.symbol == symbol, CandleRow.timeframe == timeframe, CandleRow.provider == prov.name)).scalar()
        have = db.execute(select(func.count()).select_from(CandleRow).where(
            CandleRow.symbol == symbol, CandleRow.timeframe == timeframe, CandleRow.provider == prov.name)).scalar() or 0
        # Incremental update (re-fetch the last bars) unless a deeper backfill was requested.
        start = None if (last is None or have < bars * 0.9) else int(last) - 2 * step
        t0 = time.perf_counter()
        try:
            candles = prov.fetch(symbol, timeframe, start_ts=start, limit=bars)
        except ProviderError as exc:
            status.error_count += 1
            status.last_error_at = time.time()
            status.last_error = str(exc)[:300]
            errors.append(f"{prov.name}: {exc}")
            log.warning("sync %s %s via %s failed: %s", symbol, timeframe, prov.name, exc)
            continue
        latency = (time.perf_counter() - t0) * 1000
        # Drop the still-forming bar: a bar is usable only once it has closed.
        now = time.time()
        raw_count = len(candles)
        candles = [c for c in candles if c.ts + step <= now]
        stored = store_candles(db, symbol, timeframe, prov.name, candles, is_demo=prov.is_demo)
        status.success_count += 1
        status.last_success_at = now
        status.latency_ms = latency
        if candles:
            status.last_bar_ts = candles[-1].ts
        series = load_series(db, symbol, timeframe, provider=prov.name, limit=max(bars, 500), allow_demo=prov.is_demo)
        report = quality_check(series, raw_count=None)
        report["fetched"] = raw_count
        report["forming_bar_dropped"] = raw_count - len(candles)
        save_quality_report(db, series, report)
        return {"symbol": symbol, "timeframe": timeframe, "provider": prov.name, "is_demo": prov.is_demo,
                "fetched": raw_count, "stored": stored, "latency_ms": round(latency, 1), "quality": report,
                "errors": errors}
    raise DataUnavailableError(f"All providers failed for {symbol} {timeframe}: " + "; ".join(errors))


def cross_check_fx_daily(db: Session, symbol: str) -> dict:
    """Compare stored daily closes against ECB reference fixings (independent source)."""
    inst = get_instrument(symbol)
    if inst.asset_class != "forex":
        return {"available": False, "reason": "ECB reference covers FX only"}
    try:
        series = load_series(db, symbol, "1d", limit=60, allow_demo=False)
    except DataUnavailableError as exc:
        return {"available": False, "reason": exc.message}
    try:
        ref = all_providers(db)["ecb_reference"].fetch(symbol, "1d", limit=60)
    except ProviderError as exc:
        return {"available": False, "reason": str(exc)}
    ref_map = {c.ts: c.close for c in ref}
    devs = []
    for i in range(len(series)):
        day = int(series.ts[i]) - int(series.ts[i]) % 86400
        if day in ref_map:
            devs.append(abs(series.close[i] / ref_map[day] - 1))
    if not devs:
        return {"available": False, "reason": "no overlapping days"}
    arr = np.array(devs)
    # ECB fixes ~14:15 UTC while daily bars close at 00:00 UTC, so intraday moves of
    # ~0.5% are normal; only larger systematic deviations indicate bad data.
    return {"available": True, "days": len(devs), "median_abs_dev_pct": round(float(np.median(arr)) * 100, 4),
            "max_abs_dev_pct": round(float(arr.max()) * 100, 4), "suspicious": bool(np.median(arr) > 0.01)}


def supported_matrix() -> list[dict]:
    from app.providers.twelve_data import _INTERVALS

    out = []
    for sym, inst in INSTRUMENTS.items():
        out.append({"symbol": sym, "asset_class": inst.asset_class,
                    "timeframes": list(_INTERVALS) if inst.twelve_data_symbol or inst.binance_symbol else [],
                    "primary_provider": "binance_public" if inst.asset_class == "crypto" else "twelve_data"})
    return out
