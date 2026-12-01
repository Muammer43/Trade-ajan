"""Persistent job queue + calendar scheduler.

* One worker thread executes jobs strictly one at a time (two heavy backtests
  never run concurrently), highest priority first.
* Before starting a job the worker checks CPU load and free memory; when the
  device is busy the job stays queued with a "waiting for resources" message.
* Heartbeats are written while a job runs. On startup, jobs left "running" by
  a killed process are re-queued (or failed after max attempts), and calendar
  occurrences that passed while the backend was down are recorded as
  ``missed`` and caught up once.
"""
from __future__ import annotations

import os
import threading
import time
import traceback

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import QuantForgeError
from app.core.logging import get_logger
from app.database.session import new_session, session_scope
from app.models.entities import CalendarTask, JobRun
from app.scheduler import handlers
from app.scheduler.recurrence import next_after, occurrences_between
from app.utils.events import bus, emit, new_id

log = get_logger("scheduler")
MISSED_GRACE_S = 300


def system_resources() -> dict:
    cpus = os.cpu_count() or 1
    try:
        load1 = os.getloadavg()[0]
    except (OSError, AttributeError):
        load1 = 0.0
    free_mb = None
    try:
        with open("/proc/meminfo") as f:
            info = {line.split(":")[0]: int(line.split()[1]) for line in f if ":" in line}
        free_mb = info.get("MemAvailable", info.get("MemFree", 0)) / 1024
    except OSError:
        pass
    return {"cpus": cpus, "load1": round(load1, 2), "load_per_core": round(load1 / cpus, 2),
            "mem_available_mb": None if free_mb is None else round(free_mb, 1)}


def resources_ok() -> tuple[bool, str]:
    s = get_settings()
    r = system_resources()
    if r["load_per_core"] > s.max_cpu_load_per_core:
        return False, f"CPU busy (load/core {r['load_per_core']})"
    if r["mem_available_mb"] is not None and r["mem_available_mb"] < s.min_free_memory_mb:
        return False, f"low memory ({r['mem_available_mb']} MB available)"
    return True, "ok"


def enqueue(db: Session, job_type: str, params: dict, *, priority: int = 5, task_id: str | None = None,
            scheduled_for: float | None = None, max_attempts: int = 2) -> JobRun:
    if job_type not in handlers.HANDLERS:
        raise QuantForgeError(f"unknown job type {job_type}")
    job = JobRun(id=new_id("JOB"), task_id=task_id, job_type=job_type, params=params, status="queued",
                 priority=priority, scheduled_for=scheduled_for or time.time(), max_attempts=max_attempts)
    db.add(job)
    db.flush()
    bus.publish({"type": "job", "id": job.id, "status": "queued", "job_type": job_type})
    return job


def _task_has_active_job(db: Session, task_id: str) -> bool:
    return db.execute(select(JobRun.id).where(JobRun.task_id == task_id,
                                              JobRun.status.in_(["queued", "running"])).limit(1)).first() is not None


def schedule_tick(db: Session, now: float | None = None) -> int:
    """Turn due calendar occurrences into queued jobs."""
    now = now or time.time()
    created = 0
    due = db.execute(select(CalendarTask).where(CalendarTask.enabled.is_(True), CalendarTask.next_run_at.is_not(None),
                                                CalendarTask.next_run_at <= now)).scalars().all()
    for t in due:
        if t.end_at and t.next_run_at > t.end_at:
            t.next_run_at = None
            continue
        if _task_has_active_job(db, t.id):
            db.add(JobRun(id=new_id("JOB"), task_id=t.id, job_type=t.task_type, params={}, status="cancelled",
                          priority=t.priority, scheduled_for=t.next_run_at, finished_at=now,
                          message="skipped: previous run of this task still queued/running"))
        else:
            enqueue(db, t.task_type, handlers.job_params_from_task(t), priority=t.priority, task_id=t.id,
                    scheduled_for=t.next_run_at)
            created += 1
        t.last_run_at = t.next_run_at
        t.next_run_at = next_after(t.start_at, t.recurrence, t.interval, max(now, t.next_run_at), t.end_at)
    db.flush()
    return created


def recover(db: Session, now: float | None = None) -> dict:
    """Run once at startup: re-queue interrupted jobs, record missed occurrences."""
    now = now or time.time()
    requeued = failed = missed = 0
    for j in db.execute(select(JobRun).where(JobRun.status == "running")).scalars().all():
        if j.attempts < j.max_attempts:
            j.status, j.message, j.progress = "queued", "recovered: interrupted by backend stop; re-queued", 0.0
            requeued += 1
        else:
            j.status, j.finished_at = "failed", now
            j.message = "interrupted by backend stop; max attempts reached"
            failed += 1
    for t in db.execute(select(CalendarTask).where(CalendarTask.enabled.is_(True),
                                                   CalendarTask.next_run_at.is_not(None),
                                                   CalendarTask.next_run_at < now - MISSED_GRACE_S)).scalars().all():
        occ = [t.next_run_at] + occurrences_between(t.start_at, t.recurrence, t.interval, t.next_run_at,
                                                    now - MISSED_GRACE_S, t.end_at)
        missed += len(occ)
        db.add(JobRun(id=new_id("JOB"), task_id=t.id, job_type=t.task_type, params={"missed_occurrences": occ},
                      status="missed", priority=t.priority, scheduled_for=occ[0], finished_at=now,
                      message=f"{len(occ)} occurrence(s) missed while the backend was not running; one catch-up run queued"))
        enqueue(db, t.task_type, {**handlers.job_params_from_task(t), "catch_up": True}, priority=t.priority, task_id=t.id)
        t.last_run_at = occ[-1]
        t.next_run_at = next_after(t.start_at, t.recurrence, t.interval, now, t.end_at)
    if requeued or failed or missed:
        emit(db, "system", "Recovered after restart", f"{requeued} job(s) re-queued, {failed} failed, "
             f"{missed} missed calendar occurrence(s)", severity="warning", notify=True)
    db.flush()
    return {"requeued": requeued, "failed": failed, "missed": missed}


class Worker:
    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.current_job: str | None = None
        self.waiting_reason: str | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="qf-worker", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout)

    def _next_job(self, db: Session) -> JobRun | None:
        return db.execute(select(JobRun).where(JobRun.status == "queued", JobRun.scheduled_for <= time.time())
                          .order_by(JobRun.priority.asc(), JobRun.scheduled_for.asc()).limit(1)).scalar_one_or_none()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                ran = self.run_once()
            except Exception:  # pragma: no cover - defensive
                log.error("worker loop error: %s", traceback.format_exc())
                ran = False
            if not ran:
                self._stop.wait(2.0)

    def run_once(self, check_resources: bool = True) -> bool:
        with session_scope() as db:
            job = self._next_job(db)
            if job is None:
                self.waiting_reason = None
                return False
            if check_resources:
                ok, why = resources_ok()
                if not ok:
                    job.message = f"waiting for resources: {why}"
                    self.waiting_reason = why
                    return False
            job.status, job.started_at, job.heartbeat_at = "running", time.time(), time.time()
            job.attempts += 1
            job.message = "started"
            job_id, job_type = job.id, job.job_type
        self.current_job = job_id
        bus.publish({"type": "job", "id": job_id, "status": "running", "job_type": job_type})
        hb_stop = threading.Event()

        def heartbeat():
            while not hb_stop.wait(10):
                try:
                    with session_scope() as s2:
                        j = s2.get(JobRun, job_id)
                        if j:
                            j.heartbeat_at = time.time()
                except Exception as exc:  # lock contention must never kill the job
                    log.debug("heartbeat skipped: %s", exc)

        hb = threading.Thread(target=heartbeat, daemon=True)
        hb.start()
        db = new_session()
        status, result, message = "failed", {}, ""
        try:
            job = db.get(JobRun, job_id)

            def progress(p: float, msg: str):
                # Written through the handler's own session and committed immediately: this also
                # ends any open write transaction, so long computations never hold the SQLite lock.
                j = db.get(JobRun, job_id)
                if j:
                    j.progress, j.message, j.heartbeat_at = round(min(1.0, max(0.0, p)), 3), msg[:300], time.time()
                db.commit()
                bus.publish({"type": "job_progress", "id": job_id, "progress": p, "message": msg})

            def should_stop() -> bool:
                with session_scope() as s4:
                    j = s4.get(JobRun, job_id)
                    return bool(j and j.cancel_requested) or self._stop.is_set()

            result = handlers.HANDLERS[job_type](db, job, progress, should_stop)
            db.commit()
            status, message = ("cancelled", "cancelled by user") if should_stop() else ("completed", "done")
        except QuantForgeError as exc:
            db.rollback()
            status, message = "failed", exc.message
        except Exception as exc:
            db.rollback()
            status, message = "failed", f"{type(exc).__name__}: {str(exc)[:300]}"
            log.error("job %s failed: %s", job_id, traceback.format_exc())
        finally:
            db.close()
            hb_stop.set()
        with session_scope() as s5:
            j = s5.get(JobRun, job_id)
            j.status, j.finished_at, j.message = status, time.time(), message
            j.result = result or {}
            if status == "completed":
                j.progress = 1.0
            task = s5.get(CalendarTask, j.task_id) if j.task_id else None
            notify = task.notify if task else True
            title = f"{handlers.TASK_TYPES.get(job_type, job_type)} {status}"
            emit(s5, "job", title, message if status != "completed" else (task.title if task else job_id),
                 severity="info" if status == "completed" else "warning", notify=notify,
                 details={"job_id": job_id, "status": status, "job_type": job_type})
        bus.publish({"type": "job", "id": job_id, "status": status, "job_type": job_type})
        self.current_job = None
        return True


worker = Worker()
