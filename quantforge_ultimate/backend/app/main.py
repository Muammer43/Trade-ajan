"""FastAPI application entry point."""
from __future__ import annotations

import asyncio
import json
import time
from contextlib import asynccontextmanager

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse

from app.api import auth, backtests, calendar, dashboard, markets, paper_trading, portfolio, research, risk, settings, strategies
from app.core.config import API_VERSION, APP_NAME, MIN_CLIENT_VERSION, TRADING_MODE, get_settings, version_at_least
from app.core.exceptions import QuantForgeError
from app.core.logging import configure_logging, get_logger
from app.core.security import verify_token
from app.database.migrate import upgrade_database
from app.database.session import init_engine, new_session, session_scope
from app.engine import execution_engine
from app.scheduler import service as sched
from app.utils.events import bus, emit

log = get_logger("main")
_bg: BackgroundScheduler | None = None


def _safe(fn, name: str):
    def run():
        try:
            with session_scope() as db:
                fn(db)
        except Exception as exc:  # keep the scheduler alive
            log.error("%s failed: %s", name, exc)
    return run


def start_background(enable: bool = True) -> None:
    global _bg
    s = get_settings()
    with session_scope() as db:
        rec = sched.recover(db)
        emit(db, "system", "Backend started", f"recovery: {rec}", notify=True)
    if not enable:
        return
    sched.worker.start()
    _bg = BackgroundScheduler(timezone="UTC", job_defaults={"coalesce": True, "max_instances": 1})
    _bg.add_job(_safe(sched.schedule_tick, "schedule_tick"), "interval", seconds=s.scheduler_tick_seconds, id="calendar")
    _bg.add_job(_safe(execution_engine.tick, "paper_tick"), "interval", seconds=s.paper_tick_seconds, id="paper")
    _bg.start()


def stop_background() -> None:
    global _bg
    if _bg is not None:
        _bg.shutdown(wait=False)
        _bg = None
    sched.worker.stop()


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    configure_logging(s.log_dir, s.log_max_bytes, s.log_backups)
    upgrade_database(s.database_url)
    init_engine(s.database_url)
    bus.bind_loop(asyncio.get_running_loop())
    start_background(s.scheduler_enabled)
    log.info("%s %s listening on %s:%s (%s)", APP_NAME, API_VERSION, s.host, s.port, TRADING_MODE)
    try:
        yield
    finally:
        stop_background()


def create_app(lifespan_enabled: bool = True) -> FastAPI:
    app = FastAPI(title=APP_NAME, version=API_VERSION, lifespan=lifespan if lifespan_enabled else None,
                  docs_url="/docs", redoc_url=None)

    @app.exception_handler(QuantForgeError)
    async def qf_error(_: Request, exc: QuantForgeError):
        return JSONResponse(status_code=exc.status_code,
                            content={"error": exc.code, "message": exc.message, "details": exc.details})

    @app.exception_handler(Exception)
    async def unhandled(_: Request, exc: Exception):
        log.error("unhandled error: %s: %s", type(exc).__name__, exc)
        return JSONResponse(status_code=500, content={"error": "internal_error",
                                                      "message": "Internal error; see backend logs."})

    @app.middleware("http")
    async def client_version(request: Request, call_next):
        v = request.headers.get("x-client-version")
        if v and not version_at_least(v, MIN_CLIENT_VERSION):
            return JSONResponse(status_code=426, content={
                "error": "client_outdated", "message": f"App version {v} < required {MIN_CLIENT_VERSION}. Update the app."})
        resp = await call_next(request)
        resp.headers["X-API-Version"] = API_VERSION
        return resp

    @app.get("/health")
    def health():
        return {"status": "ok", "time": time.time(), "mode": TRADING_MODE}

    @app.get("/api/v1/version")
    def version():
        return {"app": APP_NAME, "api_version": API_VERSION, "min_client_version": MIN_CLIENT_VERSION,
                "trading_mode": TRADING_MODE, "live_trading": False}

    for r in (auth, dashboard, markets, strategies, research, backtests, calendar, paper_trading, risk, portfolio,
              settings):
        app.include_router(r.router)

    @app.websocket("/api/v1/ws")
    async def ws(websocket: WebSocket):
        """First message must be {"token": "..."} (tokens never travel in URLs)."""
        await websocket.accept()
        try:
            first = await asyncio.wait_for(websocket.receive_text(), timeout=10)
            token = json.loads(first).get("token")
        except Exception:
            await websocket.close(code=4401)
            return
        db = new_session()
        try:
            ok = verify_token(db, token) is not None
            db.commit()
        finally:
            db.close()
        if not ok:
            await websocket.send_text(json.dumps({"type": "error", "message": "unauthorized"}))
            await websocket.close(code=4401)
            return
        q = bus.subscribe()
        await websocket.send_text(json.dumps({"type": "hello", "api_version": API_VERSION, "time": time.time()}))
        try:
            while True:
                try:
                    msg = await asyncio.wait_for(q.get(), timeout=20)
                    await websocket.send_text(msg)
                except asyncio.TimeoutError:
                    await websocket.send_text(json.dumps({"type": "ping", "time": time.time()}))
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            bus.unsubscribe(q)

    return app


app = create_app()
