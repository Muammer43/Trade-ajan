"""Multi-market portfolio view across paper accounts."""
from __future__ import annotations

from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine.risk_engine import rolling_correlation
from app.models.entities import PaperAccount, PaperPosition, Strategy
from app.paper.account import account_summary
from app.paper.positions import position_pnl
from app.utils.instruments import get_instrument


def portfolio(db: Session, account_id: str | None = None) -> dict:
    accounts = db.execute(select(PaperAccount).where(PaperAccount.active.is_(True))).scalars().all()
    if account_id:
        accounts = [a for a in accounts if a.id == account_id]
    acc_ids = [a.id for a in accounts]
    summaries = [account_summary(db, a) for a in accounts]
    total_equity = sum(s["equity"] for s in summaries)
    open_pos = db.execute(select(PaperPosition).where(PaperPosition.account_id.in_(acc_ids),
                                                      PaperPosition.status == "open")).scalars().all()
    exposure = defaultdict(lambda: {"long_notional": 0.0, "short_notional": 0.0, "risk": 0.0, "open_pnl": 0.0})
    by_class = defaultdict(float)
    for p in open_pos:
        inst = get_instrument(p.symbol)
        px = p.last_mark_price or p.entry_price
        notional = inst.quote_to_usd(px * p.quantity * inst.contract_size, px)
        e = exposure[p.symbol]
        e["long_notional" if p.side == "long" else "short_notional"] += notional
        e["risk"] += p.risk_amount or 0.0
        e["open_pnl"] += position_pnl(p, px)
        by_class[inst.asset_class] += notional
    syms = sorted(exposure)
    corr = []
    for i, a in enumerate(syms):
        for b in syms[i + 1:]:
            c = rolling_correlation(db, a, b)
            corr.append({"a": a, "b": b, "correlation": None if c is None else round(c, 3),
                         "window": "last 200 common 1h bars"})
    closed = db.execute(select(PaperPosition).where(PaperPosition.account_id.in_(acc_ids),
                                                    PaperPosition.status == "closed")).scalars().all()
    by_asset = defaultdict(lambda: {"trades": 0, "pnl": 0.0})
    by_strategy = defaultdict(lambda: {"trades": 0, "pnl": 0.0, "name": None})
    for p in closed:
        by_asset[p.symbol]["trades"] += 1
        by_asset[p.symbol]["pnl"] += p.realized_pnl
        k = p.strategy_id or "manual"
        by_strategy[k]["trades"] += 1
        by_strategy[k]["pnl"] += p.realized_pnl
    for k, v in by_strategy.items():
        s = db.get(Strategy, k) if k != "manual" else None
        v["name"] = s.name if s else "Manual orders"
    gross = sum(by_class.values())
    return {
        "accounts": summaries, "total_equity": round(total_equity, 2),
        "exposure": {k: {kk: round(vv, 2) for kk, vv in v.items()} for k, v in exposure.items()},
        "allocation_by_asset_class": {k: round(v / gross, 4) for k, v in by_class.items()} if gross else {},
        "gross_leverage": round(gross / total_equity, 3) if total_equity else None,
        "correlations": corr, "performance_by_asset": {k: {"trades": v["trades"], "pnl": round(v["pnl"], 2)}
                                                       for k, v in by_asset.items()},
        "performance_by_strategy": {k: {"trades": v["trades"], "pnl": round(v["pnl"], 2), "name": v["name"]}
                                    for k, v in by_strategy.items()},
        "note": "Correlations are recomputed from recent data on every request; they are not assumed constant.",
    }


def allocation_simulation(capital: float, weights: dict[str, float], risk_per_trade: float) -> dict:
    tot = sum(max(0.0, w) for w in weights.values())
    if tot <= 0:
        return {"allocations": {}}
    return {"allocations": {k: {"capital": round(capital * max(0.0, w) / tot, 2),
                                "risk_per_trade_usd": round(capital * max(0.0, w) / tot * risk_per_trade, 2)}
                            for k, w in weights.items()}}
