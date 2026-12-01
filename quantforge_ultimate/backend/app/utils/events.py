"""System events: persisted log + live fan-out to WebSocket subscribers."""
from __future__ import annotations

import asyncio
import json
import secrets
import threading
import time

from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models.entities import SystemEvent

log = get_logger("events")


def new_id(prefix: str) -> str:
    return f"{prefix}-{time.strftime('%Y%m%d', time.gmtime())}-{secrets.token_hex(4)}"


class EventBus:
    """Thread-safe bridge from worker threads to asyncio WebSocket clients."""

    def __init__(self) -> None:
        self._subs: set[asyncio.Queue] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._lock = threading.Lock()

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=200)
        with self._lock:
            self._subs.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        with self._lock:
            self._subs.discard(q)

    def publish(self, message: dict) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        data = json.dumps(message, default=str)
        with self._lock:
            subs = list(self._subs)
        for q in subs:
            def _put(q=q):
                if q.full():
                    try:
                        q.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                q.put_nowait(data)
            try:
                loop.call_soon_threadsafe(_put)
            except RuntimeError:
                pass


bus = EventBus()


def emit(db: Session, category: str, title: str, message: str = "", *, severity: str = "info",
         notify: bool = False, details: dict | None = None) -> SystemEvent:
    ev = SystemEvent(ts=time.time(), category=category, severity=severity, title=title[:160],
                     message=message, details=details or {}, notify=notify)
    db.add(ev)
    db.flush()
    log.info("[%s/%s] %s %s", category, severity, title, message[:200])
    bus.publish({"type": "event", "id": ev.id, "ts": ev.ts, "category": category, "severity": severity,
                 "title": title, "message": message, "notify": notify})
    return ev
