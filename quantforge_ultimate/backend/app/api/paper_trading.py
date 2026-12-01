"""Paper Trading endpoints (simulation only — there is no live order endpoint in V1)."""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import AUTH, DB
from app.core.exceptions import ValidationFailed
from app.models.entities import EquitySnapshot, PaperAccount, PaperOrder, PaperPosition, Strategy
from app.paper import account as acct
from app.paper import broker
from app.paper.positions import position_dict

router = APIRouter(prefix="/api/v1/paper", tags=["paper"], dependencies=[AUTH])


class AccountIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    initial_balance: float = Field(ge=100, le=10_000_000)
    strategy_ids: list[str] = Field(default_factory=list)
    auto_trade: bool = False


@router.get("/accounts")
def accounts(db: Session = DB):
    return {"accounts": [acct.account_summary(db, a) for a in db.execute(select(PaperAccount)).scalars()],
            "mode": "PAPER_ONLY"}


@router.post("/accounts")
def create_account(body: AccountIn, db: Session = DB):
    for sid in body.strategy_ids:
        if db.get(Strategy, sid) is None:
            raise ValidationFailed(f"strategy {sid} not found")
    a = acct.create_account(db, body.name, body.initial_balance, body.strategy_ids, body.auto_trade)
    return acct.account_summary(db, a)


class AccountUpdate(BaseModel):
    name: str | None = None
    strategy_ids: list[str] | None = None
    auto_trade: bool | None = None
    active: bool | None = None


@router.patch("/accounts/{account_id}")
def update_account(account_id: str, body: AccountUpdate, db: Session = DB):
    a = acct.get_account(db, account_id)
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(a, k, v)
    return acct.account_summary(db, a)


@router.get("/accounts/{account_id}")
def account(account_id: str, db: Session = DB):
    a = acct.get_account(db, account_id)
    return acct.account_summary(db, a)


@router.get("/accounts/{account_id}/equity")
def equity(account_id: str, limit: int = 1000, db: Session = DB):
    rows = db.execute(select(EquitySnapshot).where(EquitySnapshot.account_id == account_id)
                      .order_by(EquitySnapshot.ts.desc()).limit(min(limit, 5000))).scalars().all()
    return {"points": [[r.ts, r.equity, r.balance] for r in reversed(rows)]}


class OrderIn(BaseModel):
    account_id: str
    symbol: str
    side: str
    order_type: str = "market"
    quantity: float | None = Field(default=None, gt=0)
    stop_loss: float = Field(gt=0)
    take_profit: float | None = Field(default=None, gt=0)
    limit_price: float | None = Field(default=None, gt=0)
    stop_price: float | None = Field(default=None, gt=0)
    timeframe: str | None = None
    max_hold_bars: int | None = Field(default=None, ge=1, le=1000)


@router.post("/orders")
def place(body: OrderIn, db: Session = DB):
    return broker.place_order(db, body.account_id, symbol=body.symbol, side=body.side, order_type=body.order_type,
                              quantity=body.quantity, stop_loss=body.stop_loss, take_profit=body.take_profit,
                              limit_price=body.limit_price, stop_price=body.stop_price, timeframe=body.timeframe,
                              max_hold_bars=body.max_hold_bars, reason="manual")


@router.get("/orders")
def orders(account_id: str | None = None, status: str | None = None, limit: int = 200, db: Session = DB):
    q = select(PaperOrder)
    if account_id:
        q = q.where(PaperOrder.account_id == account_id)
    if status:
        q = q.where(PaperOrder.status.in_(status.split(",")))
    rows = db.execute(q.order_by(PaperOrder.created_at.desc()).limit(min(limit, 1000))).scalars().all()
    return {"orders": [broker.order_dict(o) for o in rows]}


@router.post("/orders/{order_id}/cancel")
def cancel(order_id: str, db: Session = DB):
    return broker.order_dict(broker.cancel_order(db, order_id))


@router.get("/positions")
def positions(account_id: str | None = None, status: str = "open", limit: int = 200, db: Session = DB):
    q = select(PaperPosition).where(PaperPosition.status == status)
    if account_id:
        q = q.where(PaperPosition.account_id == account_id)
    rows = db.execute(q.order_by(PaperPosition.opened_at.desc()).limit(min(limit, 1000))).scalars().all()
    return {"positions": [position_dict(p) for p in rows]}


@router.post("/positions/{position_id}/close")
def close(position_id: str, db: Session = DB):
    return position_dict(broker.close_at_market(db, position_id, "manual"))


@router.post("/accounts/{account_id}/process")
def process(account_id: str, db: Session = DB):
    """Evaluate pending orders / stops on newly closed bars now (also runs automatically every minute)."""
    return broker.process_account(db, acct.get_account(db, account_id))
