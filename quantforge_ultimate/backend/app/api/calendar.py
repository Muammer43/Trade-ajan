"""Backtest Calendar endpoints."""
from __future__ import annotations

import time

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import AUTH, DB, row_dict
from app.core.exceptions import NotFoundError, ValidationFailed
from app.models.entities import CalendarTask, JobRun
from app.scheduler import handlers
from app.scheduler.recurrence import RECURRENCES, next_after, occurrences_between
from app.scheduler.service import enqueue, system_resources, worker
from app.utils.events import new_id
from app.utils.instruments import TIMEFRAME_SECONDS, get_instrument

router = APIRouter(prefix="/api/v1/calendar", tags=["calendar"], dependencies=[AUTH])
CALENDAR_TYPES = [k for k in handlers.TASK_TYPES if k not in ("backtest", "research")]


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    task_type: str
    market: str | None = None
    symbols: list[str] = Field(default_factory=list, max_length=10)
    timeframe: str = "1h"
    strategy_ids: list[str] = Field(default_factory=list, max_length=20)
    params: dict = Field(default_factory=dict)
    start_at: float
    end_at: float | None = None
    recurrence: str = "none"
    interval: int = Field(default=1, ge=1, le=52)
    priority: int = Field(default=5, ge=1, le=9)
    enabled: bool = True
    notify: bool = True
    data_range_days: int = Field(default=180, ge=7, le=3650)


def _validate(t: TaskIn) -> None:
    if t.task_type not in CALENDAR_TYPES:
        raise ValidationFailed(f"task_type must be one of {CALENDAR_TYPES}")
    if t.recurrence not in RECURRENCES:
        raise ValidationFailed(f"recurrence must be one of {RECURRENCES}")
    if t.timeframe not in TIMEFRAME_SECONDS:
        raise ValidationFailed("unsupported timeframe")
    if t.end_at is not None and t.end_at <= t.start_at:
        raise ValidationFailed("end_at must be after start_at")
    for s in t.symbols:
        get_instrument(s)


def _task_dict(t: CalendarTask) -> dict:
    return {**row_dict(t), "type_title": handlers.TASK_TYPES.get(t.task_type, t.task_type)}


@router.get("/task-types")
def task_types():
    return [{"type": k, "title": handlers.TASK_TYPES[k], "heavy": k in handlers.HEAVY} for k in CALENDAR_TYPES]


@router.get("/tasks")
def list_tasks(db: Session = DB):
    return {"tasks": [_task_dict(t) for t in db.execute(select(CalendarTask).order_by(CalendarTask.start_at)).scalars()]}


@router.post("/tasks")
def create_task(body: TaskIn, db: Session = DB):
    _validate(body)
    now = time.time()
    t = CalendarTask(id=new_id("TSK"), **body.model_dump())
    t.symbols = [s.upper() for s in t.symbols]
    t.next_run_at = body.start_at if body.start_at > now - 60 else next_after(body.start_at, body.recurrence,
                                                                              body.interval, now, body.end_at)
    db.add(t)
    db.flush()
    return _task_dict(t)


@router.put("/tasks/{task_id}")
def update_task(task_id: str, body: TaskIn, db: Session = DB):
    _validate(body)
    t = db.get(CalendarTask, task_id)
    if t is None:
        raise NotFoundError("task not found")
    for k, v in body.model_dump().items():
        setattr(t, k, v)
    t.symbols = [s.upper() for s in t.symbols]
    now = time.time()
    t.next_run_at = body.start_at if body.start_at > now else next_after(body.start_at, body.recurrence,
                                                                         body.interval, now, body.end_at)
    t.updated_at = now
    return _task_dict(t)


@router.delete("/tasks/{task_id}")
def delete_task(task_id: str, db: Session = DB):
    t = db.get(CalendarTask, task_id)
    if t is None:
        raise NotFoundError("task not found")
    db.delete(t)
    return {"deleted": task_id}


@router.post("/tasks/{task_id}/run-now")
def run_now(task_id: str, db: Session = DB):
    t = db.get(CalendarTask, task_id)
    if t is None:
        raise NotFoundError("task not found")
    job = enqueue(db, t.task_type, handlers.job_params_from_task(t), priority=t.priority, task_id=t.id)
    return {"job_id": job.id}


@router.get("/occurrences")
def occurrences(start: float, end: float, db: Session = DB):
    """Calendar view: future planned occurrences + past/current job runs in [start, end]."""
    if end <= start or end - start > 400 * 86400:
        raise ValidationFailed("invalid range (max 400 days)")
    now = time.time()
    items = []
    for t in db.execute(select(CalendarTask)).scalars():
        if not t.enabled or t.next_run_at is None:
            continue
        a = max(start, now)
        occ = ([t.next_run_at] if a <= t.next_run_at <= end else []) + \
            occurrences_between(t.start_at, t.recurrence, t.interval, max(a, t.next_run_at), end, t.end_at, 500)
        for ts in occ:
            items.append({"kind": "planned", "ts": ts, "task_id": t.id, "title": t.title, "task_type": t.task_type,
                          "status": "scheduled", "priority": t.priority})
    jobs = db.execute(select(JobRun).where(JobRun.scheduled_for >= start, JobRun.scheduled_for <= end)).scalars().all()
    titles = {t.id: t.title for t in db.execute(select(CalendarTask)).scalars()}
    for j in jobs:
        items.append({"kind": "run", "ts": j.scheduled_for, "job_id": j.id, "task_id": j.task_id,
                      "title": titles.get(j.task_id, handlers.TASK_TYPES.get(j.job_type, j.job_type)),
                      "task_type": j.job_type, "status": j.status, "progress": j.progress, "message": j.message,
                      "started_at": j.started_at, "finished_at": j.finished_at})
    items.sort(key=lambda x: x["ts"])
    return {"items": items, "now": now}


@router.get("/jobs")
def jobs(status: str | None = None, limit: int = 100, db: Session = DB):
    q = select(JobRun)
    if status:
        q = q.where(JobRun.status.in_(status.split(",")))
    rows = db.execute(q.order_by(JobRun.created_at.desc()).limit(min(limit, 500))).scalars().all()
    return {"jobs": [row_dict(j) for j in rows]}


@router.get("/jobs/{job_id}")
def job(job_id: str, db: Session = DB):
    j = db.get(JobRun, job_id)
    if j is None:
        raise NotFoundError("job not found")
    return row_dict(j)


@router.post("/jobs/{job_id}/cancel")
def cancel(job_id: str, db: Session = DB):
    j = db.get(JobRun, job_id)
    if j is None:
        raise NotFoundError("job not found")
    if j.status == "queued":
        j.status, j.finished_at, j.message = "cancelled", time.time(), "cancelled before start"
    elif j.status == "running":
        j.cancel_requested = True
        j.message = "cancellation requested"
    else:
        raise ValidationFailed(f"job is {j.status}")
    return row_dict(j)


@router.get("/queue")
def queue(db: Session = DB):
    rows = db.execute(select(JobRun).where(JobRun.status.in_(["queued", "running"]))
                      .order_by(JobRun.priority, JobRun.scheduled_for)).scalars().all()
    return {"queue": [row_dict(j) for j in rows], "resources": system_resources(),
            "worker": {"current_job": worker.current_job, "waiting_reason": worker.waiting_reason}}
