import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture()
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv("QF_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("QF_LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.delenv("TWELVE_DATA_API_KEY", raising=False)
    monkeypatch.setenv("QF_ADMIN_KEY", "test-admin-key-123")
    from app.core import config, security

    config.override_settings(None)
    security.reset_crypto_cache()
    security.auth_limiter.reset()
    s = config.get_settings()
    yield s
    config.override_settings(None)
    security.reset_crypto_cache()


@pytest.fixture()
def db(settings):
    """Fresh database created through the real Alembic migrations."""
    from app.database.migrate import upgrade_database
    from app.database.session import init_engine, new_session

    upgrade_database(settings.database_url)
    init_engine(settings.database_url)
    s = new_session()
    yield s
    s.close()


@pytest.fixture()
def demo_series():
    from app.providers.base import CandleSeries
    from app.providers.mock_provider import synthetic_candles

    def make(symbol="XAUUSD", tf="1h", n=3000, seed=5):
        return CandleSeries.from_candles(symbol, tf, "demo", synthetic_candles(symbol, tf, n, seed=seed), is_demo=True)

    return make


@pytest.fixture()
def demo_db(db):
    """Database with demo mode on and labelled demo candles stored."""
    from app.core.security import set_setting
    from app.engine import data_engine
    from app.providers.mock_provider import synthetic_candles

    set_setting(db, "demo_mode", "true")
    for sym in ("XAUUSD", "EURUSD", "BTCUSDT"):
        data_engine.store_candles(db, sym, "1h", "demo", synthetic_candles(sym, "1h", 2500, seed=11), is_demo=True)
    db.commit()
    return db


os.environ.setdefault("QF_SCHEDULER_ENABLED", "false")
