"""Strategy Center endpoints."""
from __future__ import annotations

import time

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.llm import explain
from app.api.deps import AUTH, DB, row_dict
from app.core.exceptions import NotFoundError, ValidationFailed
from app.engine.strategy_engine import FAMILIES, describe, dna_similarity
from app.models.entities import Strategy, StrategyVersion
from app.utils.events import emit

router = APIRouter(prefix="/api/v1/strategies", tags=["strategies"], dependencies=[AUTH])

STATUS_TRANSITIONS = {
    "activate": {"validated": "paper", "demo": "demo"},
    "deactivate": {"paper": "validated", "demo": "demo"},
}


def _summary(s: Strategy, v: StrategyVersion | None) -> dict:
    oos = (v.metrics.get("oos") if v else None) or {}
    return {**row_dict(s, ("id", "name", "family", "symbol", "timeframe", "status", "is_demo", "active", "score",
                           "risk_score", "current_version", "created_at", "updated_at", "hypothesis_id",
                           "research_run_id", "dna_hash")),
            "description": describe(s.family, v.params) if v else None,
            "oos": {k: oos.get(k) for k in ("total_trades", "expectancy_r", "profit_factor", "max_drawdown",
                                            "net_return", "win_rate", "sharpe", "reliable")},
            "market_fit": sorted(((k, r.get("expectancy_r")) for k, r in (v.regime_performance or {}).items()
                                  if r.get("trades", 0) >= 5 and (r.get("expectancy_r") or 0) > 0),
                                 key=lambda kv: -(kv[1] or 0))[:3] if v else []}


def _version(db: Session, s: Strategy, version: int | None = None) -> StrategyVersion | None:
    return db.execute(select(StrategyVersion).where(StrategyVersion.strategy_id == s.id,
                                                    StrategyVersion.version == (version or s.current_version))
                      ).scalar_one_or_none()


def _get(db: Session, sid: str) -> Strategy:
    s = db.get(Strategy, sid)
    if s is None:
        raise NotFoundError(f"strategy {sid} not found")
    return s


@router.get("/families")
def families():
    return [{"name": f.name, "title": f.title, "description": f.description, "available": f.available,
             "unavailable_reason": f.unavailable_reason, "needs_related_market": f.needs_aux,
             "params": [{"name": p.name, "kind": p.kind, "low": p.low, "high": p.high, "choices": list(p.choices)}
                        for p in f.all_params]} for f in FAMILIES.values()]


@router.get("")
def list_strategies(status: str | None = None, symbol: str | None = None, db: Session = DB):
    q = select(Strategy)
    if status:
        q = q.where(Strategy.status.in_(status.split(",")))
    if symbol:
        q = q.where(Strategy.symbol == symbol.upper())
    rows = db.execute(q.order_by(Strategy.created_at.desc()).limit(500)).scalars().all()
    return {"strategies": [_summary(s, _version(db, s)) for s in rows]}


@router.get("/{sid}")
def detail(sid: str, db: Session = DB):
    s = _get(db, sid)
    versions = db.execute(select(StrategyVersion).where(StrategyVersion.strategy_id == sid)
                          .order_by(StrategyVersion.version.desc())).scalars().all()
    return {"strategy": _summary(s, _version(db, s)),
            "versions": [{**row_dict(v, ("version", "params", "data_range", "metrics", "score_breakdown",
                                         "failure_reasons", "autopsy", "regime_performance", "created_at")),
                          "active": v.version == s.current_version} for v in versions]}


@router.get("/{sid}/similar")
def similar(sid: str, db: Session = DB):
    s = _get(db, sid)
    others = db.execute(select(Strategy).where(Strategy.id != sid, Strategy.family == s.family)).scalars().all()
    sims = sorted(({"id": o.id, "name": o.name, "status": o.status, "symbol": o.symbol, "timeframe": o.timeframe,
                    "similarity": dna_similarity(s.family, s.dna_vector, o.family, o.dna_vector),
                    "same_structure": o.dna_hash == s.dna_hash} for o in others),
                  key=lambda r: -r["similarity"])
    return {"dna_hash": s.dna_hash, "dna_vector": s.dna_vector, "similar": sims[:20]}


def _transition(db: Session, sid: str, action: str) -> dict:
    s = _get(db, sid)
    nxt = STATUS_TRANSITIONS[action].get(s.status)
    if nxt is None:
        raise ValidationFailed(f"cannot {action} a strategy with status '{s.status}'. Only validated strategies "
                               "can be activated for paper trading (demo strategies stay demo).")
    s.status, s.active, s.updated_at = nxt, action == "activate", time.time()
    emit(db, "strategy", f"Strategy {action}d: {s.name}", f"status {nxt}")
    return _summary(s, _version(db, s))


@router.post("/{sid}/activate")
def activate(sid: str, db: Session = DB):
    return _transition(db, sid, "activate")


@router.post("/{sid}/deactivate")
def deactivate(sid: str, db: Session = DB):
    return _transition(db, sid, "deactivate")


@router.post("/{sid}/retire")
def retire(sid: str, db: Session = DB):
    s = _get(db, sid)
    s.status, s.active, s.updated_at = "retired", False, time.time()
    return _summary(s, _version(db, s))


@router.post("/{sid}/reinstate")
def reinstate(sid: str, db: Session = DB):
    """REVIEW -> validated after the user inspected it (the monitor never does this automatically)."""
    s = _get(db, sid)
    if s.status != "review":
        raise ValidationFailed("only strategies in review can be reinstated")
    s.status, s.updated_at = "validated", time.time()
    return _summary(s, _version(db, s))


class PromoteVersion(BaseModel):
    version: int = Field(ge=1)


@router.post("/{sid}/promote-version")
def promote_version(sid: str, body: PromoteVersion, db: Session = DB):
    s = _get(db, sid)
    v = _version(db, s, body.version)
    if v is None:
        raise NotFoundError("version not found")
    s.current_version, s.updated_at = body.version, time.time()
    if s.status in ("paper", "validated"):
        s.status, s.active = "review", False  # a new parameter set must be re-validated before trading
    emit(db, "strategy", f"Version {body.version} promoted: {s.name}", "status set to review for re-validation")
    return _summary(s, v)


class CompareRequest(BaseModel):
    ids: list[str] = Field(min_length=2, max_length=8)


@router.post("/compare")
def compare(body: CompareRequest, db: Session = DB):
    rows = []
    for sid in body.ids:
        s = _get(db, sid)
        v = _version(db, s)
        rows.append({**_summary(s, v), "score_breakdown": v.score_breakdown if v else {},
                     "walk_forward": (v.metrics.get("walk_forward") or {}).get("positive_folds_share") if v else None,
                     "monte_carlo": (v.metrics.get("monte_carlo") or {}) if v else {},
                     "regime_performance": v.regime_performance if v else {}})
    return {"strategies": rows}


@router.get("/{sid}/explain")
def explain_strategy(sid: str, db: Session = DB):
    s = _get(db, sid)
    v = _version(db, s)
    facts = {"name": s.name, "status": s.status, "family": s.family, "symbol": s.symbol, "timeframe": s.timeframe,
             "oos": (v.metrics.get("oos") if v else {}) or {}, "failure_reasons": v.failure_reasons if v else [],
             "walk_forward": (v.metrics.get("walk_forward") or {}).get("positive_folds_share") if v else None,
             "autopsy": v.autopsy if v else None}
    return explain("strategy", facts)
