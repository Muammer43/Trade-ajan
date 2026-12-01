"""Market snapshots built from stored real candles (never fabricated)."""
from __future__ import annotations

import time

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import DataUnavailableError
from app.engine import data_engine
from app.engine import features as F
from app.models.entities import Candle as CandleRow
from app.utils.instruments import INSTRUMENTS, TIMEFRAME_SECONDS, get_instrument
from app.utils.market_calendar import session_state

_TF_ORDER = ["1m", "5m", "15m", "30m", "1h", "4h", "1d"]


def latest_price(db: Session, symbol: str) -> dict:
    """Most recent CLOSED bar across the finest stored timeframe."""
    allow_demo = data_engine.demo_mode(db)
    for tf in _TF_ORDER:
        q = select(CandleRow).where(CandleRow.symbol == symbol, CandleRow.timeframe == tf)
        if not allow_demo:
            q = q.where(CandleRow.is_demo.is_(False))
        row = db.execute(q.order_by(CandleRow.is_demo.asc(), CandleRow.ts.desc()).limit(1)).scalar_one_or_none()
        if row is None:
            continue
        step = TIMEFRAME_SECONDS[tf]
        age = (time.time() - (row.ts + step)) / 60
        return {"symbol": symbol, "price": row.close, "bar_ts": row.ts, "timeframe": tf, "provider": row.provider,
                "is_demo": row.is_demo, "age_minutes": round(max(0.0, age), 2)}
    raise DataUnavailableError(f"No price data for {symbol}. Sync market data first.")


def bar_context(db: Session, symbol: str, timeframe: str) -> dict:
    """ATR and last-bar range/ATR used by the risk engine's volatility guard."""
    try:
        s = data_engine.load_series(db, symbol, timeframe, limit=120)
    except DataUnavailableError:
        return {"atr": None, "last_range_atr": None}
    a = F.atr(s.high, s.low, s.close, 14)
    if not np.isfinite(a[-1]) or a[-1] <= 0:
        return {"atr": None, "last_range_atr": None}
    return {"atr": float(a[-1]), "last_range_atr": float((s.high[-1] - s.low[-1]) / a[-1])}


def market_overview(db: Session) -> list[dict]:
    out = []
    allow_demo = data_engine.demo_mode(db)
    for sym, inst in INSTRUMENTS.items():
        item: dict = {"symbol": sym, "asset_class": inst.asset_class, "spread_assumption": inst.default_spread,
                      "session": session_state(inst.asset_class, int(time.time())).value, "data_status": "no_data"}
        try:
            px = latest_price(db, sym)
        except DataUnavailableError:
            out.append(item)
            continue
        item.update({"price": px["price"], "bar_ts": px["bar_ts"], "timeframe": px["timeframe"],
                     "provider": px["provider"], "is_demo": px["is_demo"], "age_minutes": px["age_minutes"]})
        # daily change & volatility from the finest series with >= 1 day of history
        try:
            s = data_engine.load_series(db, sym, px["timeframe"], limit=2000, allow_demo=allow_demo)
            day_ago = s.ts[-1] - 86400
            i = int(np.searchsorted(s.ts, day_ago))
            if i < len(s) - 1:
                item["change_24h_pct"] = round(float(s.close[-1] / s.close[i] - 1) * 100, 4)
            r = np.diff(np.log(s.close[-200:]))
            # bars per year: crypto trades 365 days, FX/metal ~252 days of ~24h sessions
            per_year = (365 if inst.asset_class == "crypto" else 252) * 86400 / TIMEFRAME_SECONDS[px["timeframe"]]
            item["volatility_ann_pct"] = round(float(r.std() * np.sqrt(per_year)) * 100, 2) if r.size > 10 else None
            q = data_engine.latest_quality(db, sym, px["timeframe"])
            item["quality_score"] = q.score if q else None
            item["data_status"] = ("demo" if px["is_demo"] else
                                   "stale" if q and q.details.get("stale") else "ok")
        except DataUnavailableError:
            pass
        out.append(item)
    return out


def candles_payload(db: Session, symbol: str, timeframe: str, limit: int = 300) -> dict:
    s = data_engine.load_series(db, symbol, timeframe, limit=limit)
    return {"symbol": symbol, "timeframe": timeframe, "provider": s.provider, "is_demo": s.is_demo,
            "candles": [[int(s.ts[i]), float(s.open[i]), float(s.high[i]), float(s.low[i]), float(s.close[i]),
                         None if not np.isfinite(s.volume[i]) else float(s.volume[i])] for i in range(len(s))]}


def stored_summary(db: Session) -> list[dict]:
    q = (select(CandleRow.symbol, CandleRow.timeframe, CandleRow.provider, CandleRow.is_demo, func.count(),
                func.min(CandleRow.ts), func.max(CandleRow.ts))
         .group_by(CandleRow.symbol, CandleRow.timeframe, CandleRow.provider, CandleRow.is_demo))
    return [dict(symbol=a, timeframe=b, provider=c, is_demo=bool(d), bars=n, first_ts=f, last_ts=last)
            for a, b, c, d, n, f, last in db.execute(q)]


def instrument_info(symbol: str) -> dict:
    return get_instrument(symbol).to_dict()
