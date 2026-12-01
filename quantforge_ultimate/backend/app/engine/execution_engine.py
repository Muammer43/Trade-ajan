"""Paper auto-trading loop.

For each active paper account with ``auto_trade`` enabled, on every newly
closed bar of a strategy's timeframe:
  1. the adaptive engine decides which (if any) strategy is appropriate for
     the current regime (only validated/paper strategies are eligible);
  2. the chosen strategy's signal on the last closed bar is computed;
  3. the risk engine approves or rejects the order;
  4. the paper broker simulates the fill.
No live order path exists.
"""
from __future__ import annotations

import math

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import DataUnavailableError, QuantForgeError
from app.core.logging import get_logger
from app.core.security import get_setting, set_setting
from app.engine import adaptive_engine, data_engine
from app.engine.strategy_engine import FAMILIES, exit_distances, generate_signals
from app.models.entities import PaperAccount, PaperPosition, Strategy, StrategyVersion
from app.paper import broker

log = get_logger("execution")


def _strategy_params(db: Session, s: Strategy) -> dict:
    v = db.execute(select(StrategyVersion).where(StrategyVersion.strategy_id == s.id,
                                                 StrategyVersion.version == s.current_version)).scalar_one()
    return v.params


def run_strategy_signal(db: Session, account: PaperAccount, s: Strategy) -> dict:
    key = f"last_bar_{account.id}_{s.id}"
    series = data_engine.load_series(db, s.symbol, s.timeframe, limit=1500)
    last_ts = int(series.ts[-1])
    if get_setting(db, key) == str(last_ts):
        return {"strategy_id": s.id, "action": "none", "reason": "no new closed bar"}
    set_setting(db, key, str(last_ts))
    decision = adaptive_engine.select_strategy(db, s.symbol, s.timeframe)
    if decision["chosen_strategy_id"] != s.id:
        return {"strategy_id": s.id, "action": "none",
                "reason": f"adaptive engine chose {decision['chosen_strategy_id'] or 'no strategy'}"}
    params = _strategy_params(db, s)
    ctx = {}
    if FAMILIES[s.family].needs_aux and params.get("aux_symbol"):
        try:
            ctx["aux"] = data_engine.load_series(db, params["aux_symbol"], s.timeframe, limit=1500)
        except DataUnavailableError:
            return {"strategy_id": s.id, "action": "none", "reason": "leader market data unavailable"}
    sig = int(generate_signals(series, s.family, params, ctx)[-1])
    if sig == 0:
        return {"strategy_id": s.id, "action": "none", "reason": "no signal on last closed bar"}
    open_same = db.execute(select(PaperPosition).where(PaperPosition.account_id == account.id,
                                                       PaperPosition.strategy_id == s.id,
                                                       PaperPosition.status == "open")).first()
    if open_same:
        return {"strategy_id": s.id, "action": "none", "reason": "position already open for this strategy"}
    stop_d, tgt_d = exit_distances(series, params)
    sd, td = float(stop_d[-1]), float(tgt_d[-1])
    if not (math.isfinite(sd) and sd > 0):
        return {"strategy_id": s.id, "action": "none", "reason": "ATR not available"}
    ref = float(series.close[-1])
    side = "buy" if sig > 0 else "sell"
    try:
        res = broker.place_order(db, account.id, symbol=s.symbol, side=side, order_type="market",
                                 stop_loss=ref - sig * sd, take_profit=ref + sig * td, strategy_id=s.id,
                                 regime=decision["regime"]["regime"], timeframe=s.timeframe,
                                 max_hold_bars=int(params["max_hold"]), reason="auto: adaptive selection")
    except QuantForgeError as exc:
        return {"strategy_id": s.id, "action": "rejected", "reason": exc.message}
    return {"strategy_id": s.id, "action": res["order"]["status"], "order": res["order"]["id"],
            "risk_failed": res["risk"]["failed"]}


def tick(db: Session) -> dict:
    out = {"accounts": 0, "actions": []}
    for acc in db.execute(select(PaperAccount).where(PaperAccount.active.is_(True))).scalars().all():
        out["accounts"] += 1
        try:
            broker.process_account(db, acc)
        except QuantForgeError as exc:
            log.warning("process_account %s: %s", acc.id, exc.message)
        if not acc.auto_trade:
            continue
        for sid in acc.strategy_ids or []:
            s = db.get(Strategy, sid)
            if s is None or s.status not in adaptive_engine.ELIGIBLE:
                continue
            if s.is_demo and not data_engine.demo_mode(db):
                continue
            try:
                out["actions"].append(run_strategy_signal(db, acc, s))
            except QuantForgeError as exc:
                out["actions"].append({"strategy_id": sid, "action": "error", "reason": exc.message})
    db.flush()
    return out
