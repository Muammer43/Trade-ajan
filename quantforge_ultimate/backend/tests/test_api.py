"""API, security, version compatibility, WebSocket and backup tests."""
import json
import logging

import pytest
from fastapi.testclient import TestClient

from app.core.security import create_pairing_code


@pytest.fixture()
def client(db):
    from app.main import create_app

    app = create_app(lifespan_enabled=False)
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def token(db, client):
    code = create_pairing_code(db)
    db.commit()
    r = client.post("/api/v1/auth/pair", json={"code": code, "device_name": "pytest"})
    assert r.status_code == 200
    return r.json()["token"]


def H(t):
    return {"Authorization": f"Bearer {t}"}


def test_public_endpoints(client):
    assert client.get("/health").json()["mode"] == "PAPER_ONLY"
    v = client.get("/api/v1/version").json()
    assert v["live_trading"] is False and v["min_client_version"]


def test_all_api_routes_require_auth(client):
    open_paths = {"/health", "/api/v1/version", "/api/v1/auth/pair", "/docs", "/openapi.json", "/docs/oauth2-redirect"}
    for route in client.app.routes:
        path = getattr(route, "path", "")
        methods = getattr(route, "methods", None) or set()
        if path in open_paths or not path.startswith("/api") or "GET" not in methods:
            continue
        url = path.replace("{", "").replace("}", "")
        r = client.get(url)
        assert r.status_code in (401, 429), f"{path} reachable without token ({r.status_code})"


def test_no_live_trading_routes(client):
    for route in client.app.routes:
        p = getattr(route, "path", "").lower()
        assert "live" not in p and "broker" not in p and "exchange" not in p


def test_pairing_is_single_use_and_rate_limited(db, client):
    code = create_pairing_code(db)
    db.commit()
    assert client.post("/api/v1/auth/pair", json={"code": code}).status_code == 200
    assert client.post("/api/v1/auth/pair", json={"code": code}).status_code == 401
    codes = [client.post("/api/v1/auth/pair", json={"code": "WRONG123"}).status_code for _ in range(6)]
    assert 429 in codes


def test_old_client_rejected(client, token):
    r = client.get("/api/v1/dashboard", headers={**H(token), "X-Client-Version": "0.9.0"})
    assert r.status_code == 426


def test_dashboard_empty_states(client, token):
    d = client.get("/api/v1/dashboard", headers=H(token)).json()
    assert d["data"]["markets_with_data"] == 0 and d["paper"]["accounts"] == 0 and d["risk"]["level"] == "normal"


def test_markets_no_data_is_explicit(client, token):
    r = client.get("/api/v1/markets/XAUUSD/candles?timeframe=1h", headers=H(token))
    assert r.status_code == 503 and r.json()["error"] == "data_unavailable"


def test_demo_flow_and_labels(client, token):
    assert client.post("/api/v1/settings/demo-data", headers=H(token)).status_code == 422  # demo mode off
    client.put("/api/v1/settings/demo-mode", headers=H(token), json={"enabled": True})
    r = client.post("/api/v1/settings/demo-data", headers=H(token)).json()
    assert "DEMO" in r["label"]
    m = client.get("/api/v1/markets", headers=H(token)).json()["markets"]
    x = next(i for i in m if i["symbol"] == "XAUUSD")
    assert x["is_demo"] is True and x["data_status"] == "demo"


def test_paper_account_and_order_via_api(client, token):
    client.put("/api/v1/settings/demo-mode", headers=H(token), json={"enabled": True})
    client.post("/api/v1/settings/demo-data", headers=H(token))
    acc = client.post("/api/v1/paper/accounts", headers=H(token), json={"name": "t", "initial_balance": 10000}).json()
    assert acc["mode"] == "PAPER"
    px = next(m for m in client.get("/api/v1/markets", headers=H(token)).json()["markets"] if m["symbol"] == "XAUUSD")
    r = client.post("/api/v1/paper/orders", headers=H(token),
                    json={"account_id": acc["id"], "symbol": "XAUUSD", "side": "buy", "stop_loss": px["price"] - 15})
    assert r.status_code == 200
    # demo candles may be older than the price-freshness limit -> risk engine rejects; both are valid outcomes
    assert r.json()["order"]["status"] in ("filled", "rejected")
    r2 = client.post("/api/v1/paper/orders", headers=H(token),
                     json={"account_id": acc["id"], "symbol": "XAUUSD", "side": "buy", "stop_loss": 1.0})
    assert r2.status_code == 409 and r2.json()["error"] == "risk_rejected"  # stop too far to size


def test_calendar_crud(client, token):
    import time

    body = {"title": "Nightly", "task_type": "daily_backtest", "symbols": ["XAUUSD"], "start_at": time.time() + 3600,
            "recurrence": "daily"}
    t = client.post("/api/v1/calendar/tasks", headers=H(token), json=body).json()
    assert t["next_run_at"] == pytest.approx(body["start_at"])
    occ = client.get(f"/api/v1/calendar/occurrences?start={time.time()}&end={time.time() + 5 * 86400}",
                     headers=H(token)).json()["items"]
    assert len([o for o in occ if o["kind"] == "planned"]) >= 4
    body["title"] = "Renamed"
    assert client.put(f"/api/v1/calendar/tasks/{t['id']}", headers=H(token), json=body).json()["title"] == "Renamed"
    assert client.delete(f"/api/v1/calendar/tasks/{t['id']}", headers=H(token)).status_code == 200
    bad = {**body, "task_type": "live_trade"}
    assert client.post("/api/v1/calendar/tasks", headers=H(token), json=bad).status_code == 422


def test_risk_admin_requires_key(client, token):
    assert client.put("/api/v1/risk/config", headers=H(token), json={"risk_per_trade": 0.02}).status_code == 403
    assert client.put("/api/v1/risk/config/admin", headers=H(token), json={"risk_per_trade": 0.02}).status_code == 403
    r = client.put("/api/v1/risk/config/admin", headers={**H(token), "X-Admin-Key": "test-admin-key-123"},
                   json={"risk_per_trade": 0.02})
    assert r.status_code == 200 and r.json()["risk_per_trade"] == 0.02


def test_websocket_requires_token(client, token):
    with client.websocket_connect("/api/v1/ws") as ws:
        ws.send_text(json.dumps({"token": "nope"}))
        assert json.loads(ws.receive_text())["type"] == "error"
    from app.utils.events import bus
    import asyncio
    with client.websocket_connect("/api/v1/ws") as ws:
        ws.send_text(json.dumps({"token": token}))
        assert json.loads(ws.receive_text())["type"] == "hello"
    assert isinstance(bus, object) and asyncio


def test_api_key_encrypted_at_rest(db, settings):
    from app.core.security import get_setting, set_setting
    from app.models.entities import SettingKV

    set_setting(db, "twelve_data_api_key", "SUPERSECRET-KEY-42", secret=True)
    db.commit()
    raw = db.get(SettingKV, "twelve_data_api_key").value
    assert "SUPERSECRET" not in raw and get_setting(db, "twelve_data_api_key") == "SUPERSECRET-KEY-42"
    import os
    assert oct(os.stat(settings.data_dir / "secret.key").st_mode)[-3:] == "600"


def test_log_redaction(caplog):
    from app.core.logging import get_logger, redact

    assert "abc123" not in redact("GET /x?apikey=abc123&y=1")
    assert "tok_ABCDEFGHIJKLMN" not in redact("Authorization: Bearer tok_ABCDEFGHIJKLMN")
    log = get_logger("t")
    with caplog.at_level(logging.INFO):
        log.info("token=%s", "abcdefghijklmnopqrstuv")
    assert "abcdefghijklmnopqrstuv" not in caplog.text


def test_backup_and_restore_roundtrip(db, settings):
    from app.core.security import get_setting, set_setting
    from app.database.session import get_engine
    from app.utils.backup import create_backup, list_backups, restore_backup

    set_setting(db, "marker", "before")
    db.commit()
    b = create_backup("t")
    assert b["integrity"] == "ok" and list_backups()
    set_setting(db, "marker", "after")
    db.commit()
    db.close()
    get_engine().dispose()
    restore_backup(settings.data_dir / "backups" / b["file"])
    from app.database.session import init_engine, new_session
    init_engine(settings.database_url)
    s = new_session()
    assert get_setting(s, "marker") == "before"
    s.close()
