"""Recurrence rules for calendar tasks (UTC)."""
from __future__ import annotations

import calendar
from datetime import datetime, timedelta, timezone

RECURRENCES = ("none", "daily", "weekly", "monthly")


def _add_months(dt: datetime, months: int) -> datetime:
    m = dt.month - 1 + months
    y = dt.year + m // 12
    m = m % 12 + 1
    d = min(dt.day, calendar.monthrange(y, m)[1])
    return dt.replace(year=y, month=m, day=d)


def occurrence(start_at: float, recurrence: str, interval: int, k: int) -> float:
    dt = datetime.fromtimestamp(start_at, tz=timezone.utc)
    interval = max(1, int(interval))
    if recurrence == "daily":
        return (dt + timedelta(days=k * interval)).timestamp()
    if recurrence == "weekly":
        return (dt + timedelta(weeks=k * interval)).timestamp()
    if recurrence == "monthly":
        return _add_months(dt, k * interval).timestamp()
    return start_at if k == 0 else float("inf")


def next_after(start_at: float, recurrence: str, interval: int, after: float, end_at: float | None = None) -> float | None:
    """First occurrence strictly after ``after`` (None when the series has ended)."""
    if recurrence not in RECURRENCES:
        raise ValueError(f"unknown recurrence {recurrence}")
    if recurrence == "none":
        nxt = start_at if start_at > after else None
    else:
        k = 0
        if after > start_at:
            span = {"daily": 86400, "weekly": 7 * 86400, "monthly": 28 * 86400}[recurrence] * max(1, interval)
            k = max(0, int((after - start_at) // span) - 2)
        nxt = occurrence(start_at, recurrence, interval, k)
        while nxt <= after:
            k += 1
            nxt = occurrence(start_at, recurrence, interval, k)
    if nxt is not None and end_at is not None and nxt > end_at:
        return None
    return nxt


def occurrences_between(start_at: float, recurrence: str, interval: int, a: float, b: float,
                        end_at: float | None = None, limit: int = 1000) -> list[float]:
    """All occurrences in (a, b]."""
    out = []
    cur = a
    while len(out) < limit:
        n = next_after(start_at, recurrence, interval, cur, end_at)
        if n is None or n > b:
            break
        out.append(n)
        cur = n
    return out
