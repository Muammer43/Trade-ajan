"""Trading-session calendars.

Crypto trades 24/7. Spot FX and XAUUSD trade roughly from Sunday 22:00 UTC
to Friday 22:00 UTC (21:00 during US daylight-saving time) and metals have a
short daily maintenance break. Because the exact boundaries move with DST and
holidays, the calendar distinguishes three states:

* OPEN       – market is certainly open: a missing bar here is a data gap.
* CLOSED     – market is certainly closed: no bar is expected.
* UNCERTAIN  – boundary windows (DST shift, daily break, holidays not
               modelled): a missing bar is not counted as a gap.
"""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum


class SessionState(str, Enum):
    OPEN = "open"
    CLOSED = "closed"
    UNCERTAIN = "uncertain"


# Fixed-date holidays where FX/metal liquidity is absent at most venues.
_FIXED_HOLIDAYS = {(12, 25), (1, 1)}


def session_state(asset_class: str, ts: int) -> SessionState:
    if asset_class == "crypto":
        return SessionState.OPEN
    dt = datetime.fromtimestamp(ts, tz=timezone.utc)
    wd = dt.weekday()  # Monday=0 .. Sunday=6
    minutes = dt.hour * 60 + dt.minute
    if (dt.month, dt.day) in _FIXED_HOLIDAYS:
        return SessionState.UNCERTAIN
    if wd == 5:  # Saturday
        return SessionState.CLOSED
    if wd == 4 and minutes >= 22 * 60:  # Friday after 22:00
        return SessionState.CLOSED
    if wd == 4 and minutes >= 20 * 60:  # Friday 20:00-22:00 (DST shift / thin close)
        return SessionState.UNCERTAIN
    if wd == 6:  # Sunday
        if minutes < 21 * 60:
            return SessionState.CLOSED
        if minutes < 23 * 60:
            return SessionState.UNCERTAIN
        return SessionState.OPEN
    # Mon-Thu daily rollover / metal maintenance window
    if 20 * 60 + 45 <= minutes < 23 * 60 + 15:
        return SessionState.UNCERTAIN
    return SessionState.OPEN


def is_open(asset_class: str, ts: int) -> bool:
    return session_state(asset_class, ts) == SessionState.OPEN


def expected_bar(asset_class: str, ts: int) -> bool:
    """True when a bar starting at ``ts`` must exist (certainly open)."""
    return session_state(asset_class, ts) == SessionState.OPEN
