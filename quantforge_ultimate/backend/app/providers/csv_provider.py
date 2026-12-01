"""CSV import (historical OHLCV from any source the user owns).

Accepted header names (case-insensitive): time/timestamp/datetime/date,
open, high, low, close, volume (optional). Timestamps may be epoch seconds,
epoch milliseconds or ISO-8601 (interpreted as UTC when no offset is given).
"""
from __future__ import annotations

import csv
import io
from datetime import datetime, timezone

from app.providers.base import Candle

_TIME_KEYS = ("timestamp", "time", "datetime", "date", "ts")


def _parse_time(raw: str) -> int:
    raw = raw.strip()
    if raw.replace(".", "", 1).isdigit():
        v = float(raw)
        return int(v / 1000) if v > 10_000_000_000 else int(v)
    s = raw.replace("Z", "+00:00")
    for fmt in (None, "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y.%m.%d %H:%M", "%Y-%m-%d"):
        try:
            dt = datetime.fromisoformat(s) if fmt is None else datetime.strptime(s, fmt)
        except ValueError:
            continue
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp())
    raise ValueError(f"unparseable timestamp: {raw[:40]}")


def parse_csv(text: str) -> tuple[list[Candle], list[str]]:
    """Returns (candles, errors). Bad rows are reported, not silently dropped."""
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        return [], ["empty file"]
    fields = {f.lower().strip(): f for f in reader.fieldnames}
    tkey = next((fields[k] for k in _TIME_KEYS if k in fields), None)
    missing = [k for k in ("open", "high", "low", "close") if k not in fields]
    if tkey is None or missing:
        return [], [f"missing columns: {'time' if tkey is None else ''} {' '.join(missing)}".strip()]
    out: list[Candle] = []
    errors: list[str] = []
    for i, row in enumerate(reader, start=2):
        try:
            vol_raw = row.get(fields["volume"]) if "volume" in fields else None
            out.append(Candle(
                ts=_parse_time(row[tkey]), open=float(row[fields["open"]]), high=float(row[fields["high"]]),
                low=float(row[fields["low"]]), close=float(row[fields["close"]]),
                volume=float(vol_raw) if vol_raw not in (None, "") else None,
            ))
        except (ValueError, TypeError) as exc:
            if len(errors) < 50:
                errors.append(f"line {i}: {exc}")
    return out, errors
