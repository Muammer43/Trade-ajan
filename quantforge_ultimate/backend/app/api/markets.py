"""Market data endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import AUTH, DB
from app.core.exceptions import ValidationFailed
from app.engine import data_engine, market_engine, regime_engine
from app.providers.csv_provider import parse_csv
from app.scheduler.service import enqueue
from app.utils.instruments import INSTRUMENTS, TIMEFRAME_SECONDS, get_instrument

router = APIRouter(prefix="/api/v1/markets", tags=["markets"], dependencies=[AUTH])


@router.get("")
def overview(db: Session = DB):
    return {"markets": market_engine.market_overview(db), "demo_mode": data_engine.demo_mode(db)}


@router.get("/instruments")
def instruments():
    return {"instruments": [i.to_dict() for i in INSTRUMENTS.values()], "timeframes": list(TIMEFRAME_SECONDS),
            "support": data_engine.supported_matrix()}


@router.get("/stored")
def stored(db: Session = DB):
    return {"series": market_engine.stored_summary(db)}


@router.get("/providers")
def providers(db: Session = DB):
    from sqlalchemy import select

    from app.models.entities import ProviderStatus
    rows = db.execute(select(ProviderStatus)).scalars().all()
    return {"providers": [p.info() for p in data_engine.all_providers(db).values()],
            "status": [{"provider": r.provider, "symbol": r.symbol, "timeframe": r.timeframe,
                        "last_success_at": r.last_success_at, "last_error_at": r.last_error_at,
                        "last_error": r.last_error, "latency_ms": r.latency_ms,
                        "reliability": data_engine.reliability_score(r), "last_bar_ts": r.last_bar_ts} for r in rows]}


class SyncRequest(BaseModel):
    symbols: list[str] = Field(min_length=1, max_length=10)
    timeframe: str = "1h"
    bars: int = Field(default=1000, ge=50, le=5000)
    wait: bool = False


@router.post("/sync")
def sync(body: SyncRequest, db: Session = DB):
    if body.timeframe not in TIMEFRAME_SECONDS:
        raise ValidationFailed("unsupported timeframe")
    for s in body.symbols:
        get_instrument(s)
    if body.wait and len(body.symbols) == 1:
        return {"mode": "sync", "result": data_engine.sync_symbol(db, body.symbols[0], body.timeframe, bars=body.bars)}
    job = enqueue(db, "data_update", {"symbols": [s.upper() for s in body.symbols], "timeframe": body.timeframe,
                                      "bars": body.bars}, priority=2)
    return {"mode": "queued", "job_id": job.id}


@router.get("/{symbol}/candles")
def candles(symbol: str, timeframe: str = "1h", limit: int = Query(300, ge=10, le=5000), db: Session = DB):
    return market_engine.candles_payload(db, symbol.upper(), timeframe, limit)


@router.get("/{symbol}/quality")
def quality(symbol: str, timeframe: str = "1h", db: Session = DB):
    series = data_engine.load_series(db, symbol.upper(), timeframe, limit=3000)
    report = data_engine.quality_check(series)
    data_engine.save_quality_report(db, series, report)
    return report


@router.get("/{symbol}/crosscheck")
def crosscheck(symbol: str, db: Session = DB):
    return data_engine.cross_check_fx_daily(db, symbol.upper())


@router.get("/{symbol}/regime")
def regime(symbol: str, timeframe: str = "1h", db: Session = DB):
    series = data_engine.load_series(db, symbol.upper(), timeframe, limit=3000)
    return regime_engine.current_regime(db, series)


@router.get("/{symbol}/regime-timeline")
def regime_timeline(symbol: str, timeframe: str = "1h", bars: int = Query(1500, ge=200, le=6000), db: Session = DB):
    series = data_engine.load_series(db, symbol.upper(), timeframe, limit=bars)
    model = regime_engine.active_model(db, symbol.upper(), timeframe) or regime_engine.fit_and_store(db, series)
    labels, conf, _ = regime_engine.classify(series, model.params)
    segments = []
    for i in range(len(series)):
        lab = str(labels[i])
        if segments and segments[-1]["regime"] == lab:
            segments[-1]["end_ts"] = int(series.ts[i])
            segments[-1]["bars"] += 1
        else:
            segments.append({"regime": lab, "start_ts": int(series.ts[i]), "end_ts": int(series.ts[i]), "bars": 1})
    return {"symbol": symbol.upper(), "timeframe": timeframe, "model_version": model.version,
            "segments": segments, "is_demo": series.is_demo}


class CsvImport(BaseModel):
    symbol: str
    timeframe: str
    csv: str = Field(max_length=20_000_000)
    source_name: str = Field(default="csv", max_length=24)


@router.post("/import-csv")
def import_csv(body: CsvImport, db: Session = DB):
    sym = get_instrument(body.symbol).symbol
    if body.timeframe not in TIMEFRAME_SECONDS:
        raise ValidationFailed("unsupported timeframe")
    candles, errors = parse_csv(body.csv)
    if not candles:
        raise ValidationFailed("no valid rows: " + "; ".join(errors[:5]))
    provider = f"csv_{''.join(ch for ch in body.source_name if ch.isalnum())[:16] or 'import'}"
    n = data_engine.store_candles(db, sym, body.timeframe, provider, candles)
    series = data_engine.load_series(db, sym, body.timeframe, provider=provider, allow_demo=False)
    report = data_engine.quality_check(series, raw_count=len(candles))
    data_engine.save_quality_report(db, series, report)
    return {"stored": n, "row_errors": errors, "quality": report, "provider": provider}
