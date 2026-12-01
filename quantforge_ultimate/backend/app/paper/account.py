"""Paper (simulated) accounts. There is no live-account type in V1."""
from __future__ import annotations

import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError, ValidationFailed
from app.models.entities import EquitySnapshot, PaperAccount, PaperPosition
from app.paper.positions import mark_to_market
from app.utils.events import new_id


def create_account(db: Session, name: str, initial_balance: float, strategy_ids: list[str] | None = None,
                   auto_trade: bool = False) -> PaperAccount:
    if not (100 <= initial_balance <= 10_000_000):
        raise ValidationFailed("initial balance must be between 100 and 10,000,000")
    acc = PaperAccount(id=new_id("ACC"), name=name[:80], initial_balance=initial_balance, balance=initial_balance,
                       peak_equity=initial_balance, strategy_ids=strategy_ids or [], auto_trade=auto_trade)
    db.add(acc)
    db.flush()
    db.add(EquitySnapshot(account_id=acc.id, ts=time.time(), balance=initial_balance, equity=initial_balance,
                          open_pnl=0.0, margin_used=0.0))
    db.flush()
    return acc


def get_account(db: Session, account_id: str) -> PaperAccount:
    acc = db.get(PaperAccount, account_id)
    if acc is None:
        raise NotFoundError(f"paper account {account_id} not found")
    return acc


def account_summary(db: Session, acc: PaperAccount) -> dict:
    positions = db.execute(select(PaperPosition).where(PaperPosition.account_id == acc.id,
                                                       PaperPosition.status == "open")).scalars().all()
    mtm = mark_to_market(db, positions)
    equity = acc.balance + mtm["open_pnl"]
    closed = db.execute(select(PaperPosition).where(PaperPosition.account_id == acc.id,
                                                    PaperPosition.status == "closed")).scalars().all()
    realized = sum(p.realized_pnl for p in closed)
    wins = sum(1 for p in closed if p.realized_pnl > 0)
    return {
        "id": acc.id, "name": acc.name, "currency": acc.currency, "initial_balance": acc.initial_balance,
        "balance": round(acc.balance, 2), "equity": round(equity, 2), "open_pnl": round(mtm["open_pnl"], 2),
        "margin_used": round(mtm["margin_used"], 2), "free_margin": round(equity - mtm["margin_used"], 2),
        "realized_pnl": round(realized, 2), "open_positions": len(positions), "closed_trades": len(closed),
        "win_rate": round(wins / len(closed), 4) if closed else None,
        "drawdown_pct": round((max(acc.peak_equity, equity) - equity) / max(acc.peak_equity, equity), 6)
        if equity > 0 else 1.0,
        "return_pct": round((equity / acc.initial_balance - 1) * 100, 4), "auto_trade": acc.auto_trade,
        "strategy_ids": acc.strategy_ids, "active": acc.active, "created_at": acc.created_at,
        "pricing_note": mtm["note"], "stale_prices": mtm["stale"], "mode": "PAPER",
    }
