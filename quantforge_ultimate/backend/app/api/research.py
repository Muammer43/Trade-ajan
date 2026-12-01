"""AI Research Lab endpoints."""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import AUTH, DB, row_dict
from app.core.exceptions import NotFoundError, ValidationFailed
from app.engine.discovery_engine import DEFAULT_BUDGET
from app.models.entities import Hypothesis, JobRun, ResearchRun, Strategy
from app.research.autopilot import parse_goal
from app.scheduler.service import enqueue
from app.utils.instruments import TIMEFRAME_SECONDS, get_instrument

router = APIRouter(prefix="/api/v1/research", tags=["research"], dependencies=[AUTH])

BUDGET_LIMITS = {"max_evaluations": 2000, "max_seconds": 3600, "candidates": 10, "bars": 20000}


def _clean_budget(b: dict | None) -> dict:
    b = {**DEFAULT_BUDGET, **(b or {})}
    for k, lim in BUDGET_LIMITS.items():
        if float(b[k]) > lim:
            raise ValidationFailed(f"budget.{k} exceeds the limit {lim}")
    return b


class DiscoverRequest(BaseModel):
    symbol: str
    timeframe: str = "1h"
    budget: dict | None = None
    priority: int = Field(default=4, ge=1, le=9)


@router.post("/discover")
def discover(body: DiscoverRequest, db: Session = DB):
    sym = get_instrument(body.symbol).symbol
    if body.timeframe not in TIMEFRAME_SECONDS:
        raise ValidationFailed("unsupported timeframe")
    job = enqueue(db, "strategy_discovery", {"symbol": sym, "timeframe": body.timeframe,
                                             "budget": _clean_budget(body.budget)}, priority=body.priority)
    return {"job_id": job.id, "status": job.status}


class AutopilotRequest(BaseModel):
    goal: str = Field(min_length=5, max_length=500)
    budget: dict | None = None


@router.post("/parse-goal")
def parse(body: AutopilotRequest):
    return parse_goal(body.goal)


@router.post("/autopilot")
def autopilot(body: AutopilotRequest, db: Session = DB):
    parsed = parse_goal(body.goal)
    if "symbol" not in parsed:
        raise ValidationFailed("Goal not understood: " + "; ".join(parsed["not_understood"]))
    job = enqueue(db, "research", {"symbol": parsed["symbol"], "timeframe": parsed["timeframe"], "kind": "autopilot",
                                   "goal": body.goal, "parsed_goal": parsed, "budget": _clean_budget(body.budget)},
                  priority=4)
    return {"job_id": job.id, "parsed_goal": parsed}


@router.get("/runs")
def runs(limit: int = 50, db: Session = DB):
    rows = db.execute(select(ResearchRun).order_by(ResearchRun.created_at.desc()).limit(min(limit, 200))).scalars().all()
    return {"runs": [{**row_dict(r, ("id", "kind", "goal", "symbol", "timeframe", "status", "evaluations",
                                     "duration_s", "data_source", "created_at", "finished_at", "budget")),
                      "counts": (r.summary or {}).get("counts"), "error": (r.summary or {}).get("error")} for r in rows]}


@router.get("/runs/{run_id}")
def run_detail(run_id: str, db: Session = DB):
    r = db.get(ResearchRun, run_id)
    if r is None:
        raise NotFoundError("research run not found")
    hyps = db.execute(select(Hypothesis).where(Hypothesis.research_run_id == run_id)).scalars().all()
    strategies = db.execute(select(Strategy).where(Strategy.research_run_id == run_id)).scalars().all()
    return {"run": row_dict(r), "hypotheses": [row_dict(h) for h in hyps],
            "strategies": [row_dict(s, ("id", "name", "status", "score", "family")) for s in strategies]}


@router.get("/hypotheses")
def hypotheses(significant: bool | None = None, limit: int = 100, db: Session = DB):
    q = select(Hypothesis)
    if significant is not None:
        q = q.where(Hypothesis.significant.is_(significant))
    rows = db.execute(q.order_by(Hypothesis.created_at.desc()).limit(min(limit, 500))).scalars().all()
    return {"hypotheses": [row_dict(h) for h in rows]}


@router.get("/stats")
def stats(db: Session = DB):
    by_status = dict(db.execute(select(Strategy.status, func.count()).where(Strategy.is_demo.is_(False))
                                .group_by(Strategy.status)).all())
    total = sum(by_status.values())
    hyp_total = db.execute(select(func.count()).select_from(Hypothesis)).scalar() or 0
    hyp_sig = db.execute(select(func.count()).select_from(Hypothesis).where(Hypothesis.significant.is_(True))).scalar() or 0
    runs_ = db.execute(select(ResearchRun)).scalars().all()
    queue = db.execute(select(JobRun).where(JobRun.job_type.in_(["strategy_discovery", "research"]),
                                            JobRun.status.in_(["queued", "running"]))).scalars().all()
    return {"strategies_by_status": by_status,
            "validation_rate": round(by_status.get("validated", 0) / total, 4) if total else None,
            "hypotheses_total": hyp_total, "hypotheses_significant": hyp_sig,
            "research_runs": len(runs_), "total_evaluations": sum(r.evaluations or 0 for r in runs_),
            "total_compute_seconds": round(sum(r.duration_s or 0 for r in runs_), 1),
            "queue": [row_dict(j, ("id", "job_type", "status", "progress", "message", "created_at")) for j in queue]}
