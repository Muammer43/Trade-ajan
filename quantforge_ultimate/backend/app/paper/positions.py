"""Position valuation (mark-to-market at the latest closed bar, exit side of the spread)."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.exceptions import DataUnavailableError
from app.engine.market_engine import latest_price
from app.models.entities import PaperPosition
from app.utils.instruments import get_instrument


def position_pnl(pos: PaperPosition, mark_mid: float) -> float:
    inst = get_instrument(pos.symbol)
    d = 1 if pos.side == "long" else -1
    exit_px = mark_mid - d * inst.default_spread / 2
    units = pos.quantity * inst.contract_size
    return inst.quote_to_usd((exit_px - pos.entry_price) * d * units, exit_px)


def mark_to_market(db: Session, positions: list[PaperPosition]) -> dict:
    open_pnl = 0.0
    margin = 0.0
    stale = []
    for p in positions:
        try:
            px = latest_price(db, p.symbol)
            p.last_mark_price = px["price"]
        except DataUnavailableError:
            stale.append(p.symbol)
            if p.last_mark_price is None:
                continue
        open_pnl += position_pnl(p, p.last_mark_price)
        margin += p.margin
    return {"open_pnl": open_pnl, "margin_used": margin, "stale": stale,
            "note": "Marked at the latest closed bar's close minus half the modelled spread (not tick data)."}


def position_dict(p: PaperPosition) -> dict:
    out = {c: getattr(p, c) for c in ("id", "account_id", "symbol", "side", "quantity", "entry_price", "stop_loss",
                                      "take_profit", "status", "exit_price", "exit_reason", "realized_pnl",
                                      "commission", "risk_amount", "margin", "strategy_id", "regime_at_entry",
                                      "opened_at", "closed_at", "last_mark_price", "timeframe", "max_hold_bars")}
    if p.status == "open" and p.last_mark_price is not None:
        out["unrealized_pnl"] = round(position_pnl(p, p.last_mark_price), 2)
    return out
