"""Bar-level order fill simulation.

Candles are treated as MID prices. A long position is opened at the ask and
closed at the bid (and vice versa for shorts), so the full spread is always
paid. Within a bar the true path is unknown, therefore:

* Gap through the stop at the open  -> filled at the open (worse than stop).
* Stop and target both touched in the same bar -> resolved CONSERVATIVELY
  (stop first) and the trade is flagged ``ambiguous``. The report shows the
  share of ambiguous trades so users can see how much the result depends on
  this assumption.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ExitCheck:
    exit_price: float | None
    reason: str | None
    ambiguous: bool = False


def check_exit(side: int, o: float, h: float, lo: float, stop: float, target: float,
               half_spread: float, stop_slip: float) -> ExitCheck:
    """side=+1 long, -1 short. Prices are mids; spread applied to the exit side."""
    if side > 0:
        bid_o, bid_h, bid_l = o - half_spread, h - half_spread, lo - half_spread
        if bid_o <= stop:
            return ExitCheck(bid_o - stop_slip, "stop_gap")
        if bid_o >= target:
            return ExitCheck(bid_o, "target_gap")
        hit_stop = bid_l <= stop
        hit_tgt = bid_h >= target
        if hit_stop and hit_tgt:
            return ExitCheck(stop - stop_slip, "stop", ambiguous=True)
        if hit_stop:
            return ExitCheck(stop - stop_slip, "stop")
        if hit_tgt:
            return ExitCheck(target, "target")
        return ExitCheck(None, None)
    ask_o, ask_h, ask_l = o + half_spread, h + half_spread, lo + half_spread
    if ask_o >= stop:
        return ExitCheck(ask_o + stop_slip, "stop_gap")
    if ask_o <= target:
        return ExitCheck(ask_o, "target_gap")
    hit_stop = ask_h >= stop
    hit_tgt = ask_l <= target
    if hit_stop and hit_tgt:
        return ExitCheck(stop + stop_slip, "stop", ambiguous=True)
    if hit_stop:
        return ExitCheck(stop + stop_slip, "stop")
    if hit_tgt:
        return ExitCheck(target, "target")
    return ExitCheck(None, None)


def partial_fill_units(requested_units: float, bar_volume: float | None, participation: float | None) -> float:
    """Cap a fill at a fraction of the bar's traded volume (when volume is known)."""
    if participation is None or bar_volume is None or not bar_volume > 0:
        return requested_units
    return min(requested_units, bar_volume * participation)
