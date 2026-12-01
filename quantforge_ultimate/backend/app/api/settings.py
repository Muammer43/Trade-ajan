"""Settings & system endpoints."""
from __future__ import annotations

import json
import platform
import sys
import time

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import AUTH, DB
from app.core.config import API_VERSION, MIN_CLIENT_VERSION, TRADING_MODE, get_settings
from app.core.exceptions import ValidationFailed
from app.core.security import delete_setting, get_setting, set_setting
from app.engine import data_engine
from app.providers.twelve_data import TwelveDataProvider
from app.utils import backup

router = APIRouter(prefix="/api/v1/settings", tags=["settings"], dependencies=[AUTH])

PREF_DEFAULTS = {
    "notify_backtest": True, "notify_strategy": True, "notify_risk": True, "notify_data": True,
    "notify_paper": True, "notify_system": True, "theme": "dark", "default_markets": ["XAUUSD", "EURUSD", "BTCUSDT"],
    "default_timeframe": "1h", "onboarding_complete": False,
}


def _prefs(db: Session) -> dict:
    raw = get_setting(db, "preferences")
    return {**PREF_DEFAULTS, **(json.loads(raw) if raw else {})}


@router.get("")
def get_all(db: Session = DB):
    s = get_settings()
    key = data_engine.twelve_data_key(db)
    return {
        "providers": [p.info() for p in data_engine.all_providers(db).values()],
        "twelve_data_key_configured": bool(key),
        "twelve_data_key_source": "settings" if get_setting(db, "twelve_data_api_key") else ("env" if key else None),
        "demo_mode": data_engine.demo_mode(db), "preferences": _prefs(db),
        "llm": {"provider": s.llm_provider, "configured": bool(s.llm_api_key)},
        "system": {"api_version": API_VERSION, "min_client_version": MIN_CLIENT_VERSION, "trading_mode": TRADING_MODE,
                   "python": sys.version.split()[0], "platform": platform.platform(), "host": s.host,
                   "port": s.port, "data_dir": str(s.data_dir)},
    }


class ProviderKey(BaseModel):
    provider: str
    api_key: str = Field(min_length=8, max_length=200)
    verify: bool = True


@router.put("/provider-key")
def set_key(body: ProviderKey, db: Session = DB):
    if body.provider != "twelve_data":
        raise ValidationFailed("only twelve_data uses an API key in V1")
    usage = None
    if body.verify:
        usage = TwelveDataProvider(body.api_key).usage()
        if "error" in usage or usage.get("status") == "error" or usage.get("code") in (401, 403):
            raise ValidationFailed("Twelve Data rejected this key (or is unreachable); key not saved.")
    set_setting(db, "twelve_data_api_key", body.api_key, secret=True)
    return {"saved": True, "encrypted": True, "usage": {k: v for k, v in (usage or {}).items() if k != "apikey"}}


@router.delete("/provider-key/{provider}")
def delete_key(provider: str, db: Session = DB):
    delete_setting(db, f"{provider}_api_key")
    return {"deleted": True}


class DemoMode(BaseModel):
    enabled: bool


@router.put("/demo-mode")
def demo(body: DemoMode, db: Session = DB):
    set_setting(db, "demo_mode", "true" if body.enabled else "false")
    return {"demo_mode": body.enabled,
            "note": "Demo data is synthetic and is always labelled DEMO; it is never shown as live market data."}


@router.post("/demo-data")
def demo_data(db: Session = DB):
    """Generate synthetic candles labelled DEMO (provider 'demo', is_demo=True). Demo mode only."""
    if not data_engine.demo_mode(db):
        raise ValidationFailed("enable demo mode first")
    from app.providers.mock_provider import DemoProvider

    prov = DemoProvider()
    out = {}
    for sym in ("XAUUSD", "EURUSD", "USDJPY", "BTCUSDT"):
        candles = prov.fetch(sym, "1h", limit=3000)
        out[sym] = data_engine.store_candles(db, sym, "1h", "demo", candles, is_demo=True)
    return {"stored": out, "label": "DEMO – synthetic data, not market prices"}


@router.put("/preferences")
def prefs(body: dict, db: Session = DB):
    merged = {**_prefs(db), **{k: v for k, v in body.items() if k in PREF_DEFAULTS}}
    set_setting(db, "preferences", json.dumps(merged))
    return merged


@router.post("/backup")
def make_backup():
    return backup.create_backup("api")


@router.get("/backups")
def backups():
    return {"backups": backup.list_backups(),
            "restore": "Stop the backend, then run ./scripts/backup.sh restore <file> in Termux."}


@router.get("/time")
def server_time():
    return {"server_time": time.time()}
