"""Backtest Calendar: recurrence, scheduling, queue, resources and crash recovery."""
import time
from datetime import datetime, timezone

from app.models.entities import CalendarTask, JobRun
from app.scheduler import service
from app.scheduler.recurrence import next_after, occurrences_between


def ts(s):
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc).timestamp()


def test_recurrence_rules():
    start = ts("2026-01-31 09:00:00")
    assert next_after(start, "monthly", 1, start) == ts("2026-02-28 09:00:00")  # clamped to month end
    assert next_after(start, "daily", 2, start) == ts("2026-02-02 09:00:00")
    assert next_after(start, "weekly", 1, ts("2026-02-01 00:00:00")) == ts("2026-02-07 09:00:00")
    assert next_after(start, "none", 1, start) is None
    assert next_after(start, "daily", 1, start, end_at=start + 3600) is None
    occ = occurrences_between(start, "daily", 1, start, start + 5 * 86400)
    assert len(occ) == 5


def _task(db, **kw):
    t = CalendarTask(id=kw.pop("id", "TSK-1"), title="t", task_type=kw.pop("task_type", "monthly_report"),
                     start_at=kw.pop("start_at"), recurrence=kw.pop("recurrence", "daily"), **kw)
    t.next_run_at = t.start_at
    db.add(t)
    db.flush()
    return t


def test_schedule_tick_creates_job_and_advances(db):
    now = time.time()
    t = _task(db, start_at=now - 10)
    assert service.schedule_tick(db, now) == 1
    assert t.next_run_at > now and abs(t.next_run_at - (t.start_at + 86400)) < 1
    jobs = db.query(JobRun).filter_by(task_id=t.id).all()
    assert len(jobs) == 1 and jobs[0].status == "queued"
    # due again while the previous run is still queued -> skipped, not duplicated
    t.next_run_at = now - 1
    service.schedule_tick(db, now)
    statuses = sorted(j.status for j in db.query(JobRun).filter_by(task_id=t.id))
    assert statuses == ["cancelled", "queued"]


def test_recovery_requeues_interrupted_and_records_missed(db):
    now = time.time()
    db.add(JobRun(id="JOB-r", job_type="monthly_report", params={}, status="running", attempts=1, max_attempts=2,
                  scheduled_for=now - 100))
    db.add(JobRun(id="JOB-f", job_type="monthly_report", params={}, status="running", attempts=2, max_attempts=2,
                  scheduled_for=now - 100))
    _task(db, id="TSK-m", start_at=now - 3 * 86400 - 600, recurrence="daily")
    db.flush()
    res = service.recover(db, now)
    assert res["requeued"] == 1 and res["failed"] == 1 and res["missed"] >= 3
    assert db.get(JobRun, "JOB-r").status == "queued"
    missed = db.query(JobRun).filter_by(task_id="TSK-m", status="missed").one()
    assert len(missed.params["missed_occurrences"]) >= 3
    assert db.query(JobRun).filter_by(task_id="TSK-m", status="queued").count() == 1  # one catch-up run
    assert db.get(CalendarTask, "TSK-m").next_run_at > now


def test_worker_runs_jobs_one_at_a_time_by_priority(db):
    db.add(JobRun(id="JOB-low", job_type="monthly_report", params={}, status="queued", priority=9,
                  scheduled_for=time.time() - 5))
    db.add(JobRun(id="JOB-high", job_type="monthly_report", params={}, status="queued", priority=1,
                  scheduled_for=time.time() - 1))
    db.commit()
    w = service.Worker()
    assert w.run_once(check_resources=False)
    db.expire_all()
    assert db.get(JobRun, "JOB-high").status == "completed"
    assert db.get(JobRun, "JOB-low").status == "queued"
    assert db.get(JobRun, "JOB-high").result["strategies_by_status"] == {}


def test_failed_job_records_message(db):
    db.add(JobRun(id="JOB-x", job_type="data_update", params={"symbols": ["XAUUSD"]}, status="queued",
                  scheduled_for=time.time() - 1))
    db.commit()
    service.Worker().run_once(check_resources=False)
    db.expire_all()
    j = db.get(JobRun, "JOB-x")
    assert j.status == "failed" and "provider" in j.message.lower()


def test_resource_guard_keeps_job_queued(db, monkeypatch):
    monkeypatch.setattr(service, "resources_ok", lambda: (False, "CPU busy"))
    db.add(JobRun(id="JOB-w", job_type="monthly_report", params={}, status="queued", scheduled_for=time.time() - 1))
    db.commit()
    assert service.Worker().run_once() is False
    db.expire_all()
    assert db.get(JobRun, "JOB-w").status == "queued" and "waiting for resources" in db.get(JobRun, "JOB-w").message
