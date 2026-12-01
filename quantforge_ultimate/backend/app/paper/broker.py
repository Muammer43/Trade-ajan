"""Paper broker: simulated order execution only.

V1 contains NO code that sends orders to an exchange or broker. Fills use the
latest CLOSED bar (mid price) plus the modelled half-spread and slippage, and
pending orders / stops are evaluated bar by bar on subsequently closed bars
with the same conservative intrabar rules as the backtester.
"""
from __future__ import annotations

import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.backtesting.cost_model import CostModel
from app.backtesting.order_simulator import check_exit
from app.backtesting.portfolio_simulator import size_position
from app.backtesting.slippage import market_slippage
from app.core.exceptions import RiskRejected, ValidationFailed
from app.engine import data_engine, risk_engine
from app.engine.market_engine import bar_context, latest_price
from app.models.entities import Candle as CandleRow
from app.models.entities import EquitySnapshot, PaperAccount, PaperOrder, PaperPosition
from app.paper.account import account_summary, get_account
from app.paper.orders import validate_order
from app.paper.positions import position_pnl
from app.utils.events import emit, new_id
from app.utils.instruments import TIMEFRAME_SECONDS, get_instrument


def _quality(db: Session, symbol: str, tf: str) -> float | None:
    q = data_engine.latest_quality(db, symbol, tf)
    return q.score if q else None


def _fill_and_open(db: Session, acc: PaperAccount, order: PaperOrder, fill_price: float, bar_ts: int) -> PaperPosition:
    inst = get_instrument(order.symbol)
    cost = CostModel.for_instrument(inst)
    units = order.quantity * inst.contract_size
    notional = inst.quote_to_usd(fill_price * units, fill_price)
    comm = cost.commission(notional, order.quantity)
    d = 1 if order.side == "buy" else -1
    risk_usd = inst.quote_to_usd((abs(fill_price - order.stop_loss) + cost.half_spread) * units, fill_price) + comm * 2
    lev = inst.max_leverage
    pos = PaperPosition(id=new_id("POS"), account_id=acc.id, symbol=order.symbol, side="long" if d > 0 else "short",
                        quantity=order.quantity, entry_price=fill_price, stop_loss=order.stop_loss,
                        take_profit=order.take_profit, status="open", commission=comm, risk_amount=risk_usd,
                        margin=notional / lev, strategy_id=order.strategy_id, regime_at_entry=order.regime,
                        max_hold_bars=order.max_hold_bars, timeframe=order.timeframe, opened_at=time.time(),
                        last_mark_price=fill_price, last_checked_ts=bar_ts, entry_bar_ts=bar_ts)
    db.add(pos)
    acc.balance -= comm
    order.status, order.fill_price, order.filled_at, order.commission, order.position_id = \
        "filled", fill_price, time.time(), comm, pos.id
    db.flush()
    emit(db, "paper", f"Paper position opened: {pos.side} {pos.quantity} {pos.symbol}",
         f"@ {fill_price:.6g}, SL {order.stop_loss:.6g}" + (f", TP {order.take_profit:.6g}" if order.take_profit else ""),
         notify=True, details={"position_id": pos.id, "account_id": acc.id})
    return pos


def place_order(db: Session, account_id: str, *, symbol: str, side: str, order_type: str = "market",
                quantity: float | None = None, stop_loss: float | None = None, take_profit: float | None = None,
                limit_price: float | None = None, stop_price: float | None = None, strategy_id: str | None = None,
                regime: str | None = None, timeframe: str | None = None, max_hold_bars: int | None = None,
                reason: str | None = None) -> dict:
    acc = get_account(db, account_id)
    if not acc.active:
        raise ValidationFailed("account is inactive")
    inst = get_instrument(symbol)  # raises for unknown contracts
    px = latest_price(db, inst.symbol)
    if px["is_demo"] and not data_engine.demo_mode(db):
        raise ValidationFailed("only demo prices available; enable demo mode explicitly")
    validate_order(side, order_type, px["price"], stop_loss, take_profit, limit_price, stop_price)
    d = 1 if side == "buy" else -1
    cost = CostModel.for_instrument(inst)
    tf = timeframe or px["timeframe"]
    ctx = bar_context(db, inst.symbol, tf)
    slip = market_slippage(cost, inst, ctx["atr"] or 0.0)
    ref_entry = {"market": px["price"] + d * (cost.half_spread + slip), "limit": limit_price,
                 "stop": (stop_price or 0) + d * slip}[order_type]
    summary = account_summary(db, acc)
    cfg = risk_engine.load_config(db)
    if quantity is None:
        size = size_position(inst, summary["equity"], cfg.risk_per_trade, ref_entry, stop_loss,
                             half_spread=cost.half_spread, slippage=slip, commission_rate=cost.commission_rate,
                             commission_per_lot=cost.commission_per_lot)
        if size.lots <= 0:
            raise RiskRejected(f"cannot size position: {size.reason}")
        lots, risk_usd, notional = size.lots, size.risk_amount, size.notional_usd
    else:
        lots = inst.round_quantity_down(quantity)
        if lots < inst.min_lot:
            raise ValidationFailed(f"quantity below minimum lot {inst.min_lot} (step {inst.lot_step})")
        units = lots * inst.contract_size
        notional = inst.quote_to_usd(ref_entry * units, ref_entry)
        risk_usd = inst.quote_to_usd((abs(ref_entry - stop_loss) + cost.half_spread + slip) * units, ref_entry) \
            + cost.commission(notional, lots) * 2
    open_notional = sum(
        get_instrument(p.symbol).quote_to_usd((p.last_mark_price or p.entry_price) * p.quantity *
                                              get_instrument(p.symbol).contract_size, p.last_mark_price or p.entry_price)
        for p in db.execute(select(PaperPosition).where(PaperPosition.account_id == acc.id,
                                                        PaperPosition.status == "open")).scalars())
    check = risk_engine.pre_trade_check(
        db, acc, equity_now=summary["equity"], symbol=inst.symbol, direction=d, risk_amount=risk_usd,
        notional_usd=notional, current_spread=cost.spread, default_spread=inst.default_spread,
        data_quality=_quality(db, inst.symbol, px["timeframe"]), price_age_min=px["age_minutes"],
        last_range_atr=ctx["last_range_atr"], open_notional_usd=open_notional)
    order = PaperOrder(id=new_id("ORD"), account_id=acc.id, symbol=inst.symbol, side=side, order_type=order_type,
                       quantity=lots, limit_price=limit_price, stop_price=stop_price, stop_loss=stop_loss,
                       take_profit=take_profit, strategy_id=strategy_id, reason=reason, timeframe=tf,
                       max_hold_bars=max_hold_bars, regime=regime, last_checked_ts=px["bar_ts"])
    db.add(order)
    if not check["approved"]:
        order.status = "rejected"
        order.reason = "risk: " + ", ".join(check["failed"])
        db.flush()
        return {"order": order_dict(order), "risk": check, "position": None}
    db.flush()
    pos = None
    if order_type == "market":
        pos = _fill_and_open(db, acc, order, ref_entry, px["bar_ts"])
    return {"order": order_dict(order), "risk": check, "position": None if pos is None else pos.id}


def close_position(db: Session, pos: PaperPosition, exit_price: float, reason: str) -> PaperPosition:
    inst = get_instrument(pos.symbol)
    cost = CostModel.for_instrument(inst)
    d = 1 if pos.side == "long" else -1
    units = pos.quantity * inst.contract_size
    notional = inst.quote_to_usd(exit_price * units, exit_price)
    comm_out = cost.commission(notional, pos.quantity)
    gross = inst.quote_to_usd((exit_price - pos.entry_price) * d * units, exit_price)
    acc = db.get(PaperAccount, pos.account_id)
    acc.balance += gross - comm_out
    pos.status, pos.exit_price, pos.exit_reason, pos.closed_at = "closed", exit_price, reason, time.time()
    pos.commission += comm_out
    pos.realized_pnl = gross - pos.commission
    db.flush()
    emit(db, "paper", f"Paper position closed: {pos.symbol} {reason}", f"P&L {pos.realized_pnl:+.2f} USD",
         notify=True, details={"position_id": pos.id, "account_id": acc.id, "pnl": pos.realized_pnl})
    return pos


def close_at_market(db: Session, position_id: str, reason: str = "manual") -> PaperPosition:
    pos = db.get(PaperPosition, position_id)
    if pos is None or pos.status != "open":
        raise ValidationFailed("position not open")
    inst = get_instrument(pos.symbol)
    cost = CostModel.for_instrument(inst)
    px = latest_price(db, pos.symbol)
    d = 1 if pos.side == "long" else -1
    ctx = bar_context(db, pos.symbol, px["timeframe"])
    exit_px = px["price"] - d * (cost.half_spread + market_slippage(cost, inst, ctx["atr"] or 0.0))
    return close_position(db, pos, exit_px, reason)


def cancel_order(db: Session, order_id: str) -> PaperOrder:
    o = db.get(PaperOrder, order_id)
    if o is None or o.status != "pending":
        raise ValidationFailed("order is not pending")
    o.status = "cancelled"
    db.flush()
    return o


def _new_bars(db: Session, symbol: str, timeframe: str, after_ts: int | None) -> list[CandleRow]:
    q = select(CandleRow).where(CandleRow.symbol == symbol, CandleRow.timeframe == timeframe)
    if not data_engine.demo_mode(db):
        q = q.where(CandleRow.is_demo.is_(False))
    if after_ts is not None:
        q = q.where(CandleRow.ts > after_ts)
    rows = db.execute(q.order_by(CandleRow.ts.asc()).limit(500)).scalars().all()
    step = TIMEFRAME_SECONDS[timeframe]
    now = time.time()
    seen, out = set(), []
    for r in rows:  # one provider per ts, closed bars only
        if r.ts in seen or r.ts + step > now:
            continue
        seen.add(r.ts)
        out.append(r)
    return out


def process_account(db: Session, acc: PaperAccount) -> dict:
    """Evaluate pending orders and open positions against newly closed bars."""
    stats = {"filled": 0, "closed": 0}
    for o in db.execute(select(PaperOrder).where(PaperOrder.account_id == acc.id,
                                                 PaperOrder.status == "pending")).scalars().all():
        inst = get_instrument(o.symbol)
        cost = CostModel.for_instrument(inst)
        d = 1 if o.side == "buy" else -1
        for bar in _new_bars(db, o.symbol, o.timeframe or "1h", o.last_checked_ts):
            o.last_checked_ts = bar.ts
            ask_o, ask_h, ask_l = bar.open + d * cost.half_spread, bar.high + d * cost.half_spread, bar.low + d * cost.half_spread
            fill = None
            if o.order_type == "limit":
                touched = (ask_l <= o.limit_price) if d > 0 else (ask_h >= o.limit_price)
                if touched:
                    fill = min(ask_o, o.limit_price) if d > 0 else max(ask_o, o.limit_price)
            elif o.order_type == "stop":
                touched = (ask_h >= o.stop_price) if d > 0 else (ask_l <= o.stop_price)
                if touched:
                    slip = market_slippage(cost, inst, 0.0)
                    fill = (max(ask_o, o.stop_price) if d > 0 else min(ask_o, o.stop_price)) + d * slip
            if fill is not None:
                _fill_and_open(db, acc, o, fill, bar.ts)
                stats["filled"] += 1
                break
    for p in db.execute(select(PaperPosition).where(PaperPosition.account_id == acc.id,
                                                    PaperPosition.status == "open")).scalars().all():
        inst = get_instrument(p.symbol)
        cost = CostModel.for_instrument(inst)
        tf = p.timeframe or "1h"
        d = 1 if p.side == "long" else -1
        bars = _new_bars(db, p.symbol, tf, p.last_checked_ts)
        ctx = bar_context(db, p.symbol, tf)
        held = 0
        if p.entry_bar_ts is not None:
            held = max(0, int(((p.last_checked_ts or p.entry_bar_ts) - p.entry_bar_ts) // TIMEFRAME_SECONDS[tf]))
        for bar in bars:
            p.last_checked_ts = bar.ts
            p.last_mark_price = bar.close
            held += 1
            slip = market_slippage(cost, inst, ctx["atr"] or 0.0)
            chk = check_exit(d, bar.open, bar.high, bar.low, p.stop_loss if p.stop_loss is not None else -d * 1e18,
                             p.take_profit if p.take_profit is not None else d * 1e18, cost.half_spread, slip)
            if chk.exit_price is not None:
                close_position(db, p, chk.exit_price, chk.reason + ("_ambiguous" if chk.ambiguous else ""))
                stats["closed"] += 1
                break
            if p.max_hold_bars and held >= p.max_hold_bars:
                close_position(db, p, bar.close - d * (cost.half_spread + slip), "time")
                stats["closed"] += 1
                break
    summary = account_summary(db, acc)
    # margin stop-out (simulated): equity below 50% of used margin closes everything
    if summary["margin_used"] > 0 and summary["equity"] < 0.5 * summary["margin_used"]:
        for p in db.execute(select(PaperPosition).where(PaperPosition.account_id == acc.id,
                                                        PaperPosition.status == "open")).scalars().all():
            close_at_market(db, p.id, "margin_stop_out")
        risk_engine.log_event(db, acc.id, "margin_stop_out", "critical", "Simulated margin stop-out")
        summary = account_summary(db, acc)
    acc.peak_equity = max(acc.peak_equity, summary["equity"])
    last = db.execute(select(EquitySnapshot).where(EquitySnapshot.account_id == acc.id)
                      .order_by(EquitySnapshot.ts.desc()).limit(1)).scalar_one_or_none()
    if last is None or time.time() - last.ts > 300 or stats["closed"] or stats["filled"]:
        db.add(EquitySnapshot(account_id=acc.id, ts=time.time(), balance=summary["balance"], equity=summary["equity"],
                              open_pnl=summary["open_pnl"], margin_used=summary["margin_used"]))
    risk_engine.post_trade_monitor(db, acc, summary["equity"])
    db.flush()
    return stats


def order_dict(o: PaperOrder) -> dict:
    return {c: getattr(o, c) for c in ("id", "account_id", "symbol", "side", "order_type", "quantity", "limit_price",
                                       "stop_price", "stop_loss", "take_profit", "status", "fill_price", "commission",
                                       "strategy_id", "reason", "created_at", "filled_at", "position_id", "timeframe")}


def unrealized(db: Session, pos: PaperPosition) -> float:
    return position_pnl(pos, pos.last_mark_price or pos.entry_price)
