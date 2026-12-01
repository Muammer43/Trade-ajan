"""Risk engine and paper broker tests."""
import time

import pytest

from app.core.exceptions import ForbiddenError, RiskRejected, UnknownInstrument, ValidationFailed
from app.engine import data_engine, risk_engine
from app.models.entities import Candle as CandleRow
from app.models.entities import PaperPosition
from app.paper import account as acct
from app.paper import broker
from app.providers.base import Candle


def _fresh_bars(db, symbol="XAUUSD", n=300, px=2000.0, end_offset=1):
    now = int(time.time()) // 3600 * 3600
    cs = [Candle(now - (n - i + end_offset - 1) * 3600, px, px + 2, px - 2, px, None) for i in range(n)]
    data_engine.store_candles(db, symbol, "1h", "twelve_data", cs)
    from app.engine.data_engine import load_series, quality_check, save_quality_report
    s = load_series(db, symbol, "1h")
    save_quality_report(db, s, quality_check(s))
    db.commit()
    return cs[-1].ts


def test_bounds_and_actor_restrictions(db):
    with pytest.raises(ForbiddenError):
        risk_engine.update_config(db, {"risk_per_trade": 0.02}, actor="user")  # above safe max
    cfg = risk_engine.update_config(db, {"risk_per_trade": 0.02}, actor="admin")
    assert cfg.risk_per_trade == 0.02
    with pytest.raises(ForbiddenError):
        risk_engine.update_config(db, {"risk_per_trade": 0.1}, actor="admin")  # above absolute cap
    with pytest.raises(ForbiddenError):
        risk_engine.update_config(db, {"risk_per_trade": 0.001}, actor="adaptive_engine")
    with pytest.raises(ForbiddenError):
        risk_engine.update_config(db, {"min_data_quality": 50}, actor="user")


def test_defaults_match_spec(db):
    cfg = risk_engine.load_config(db)
    assert (cfg.risk_per_trade, cfg.max_daily_loss, cfg.max_weekly_loss, cfg.max_drawdown) == (0.005, 0.02, 0.04, 0.10)


def test_market_order_sized_by_risk_and_stop_loss_mandatory(db):
    _fresh_bars(db)
    a = acct.create_account(db, "A", 10_000)
    with pytest.raises(ValidationFailed):
        broker.place_order(db, a.id, symbol="XAUUSD", side="buy", stop_loss=None)
    with pytest.raises(ValidationFailed):
        broker.place_order(db, a.id, symbol="XAUUSD", side="buy", stop_loss=2010)  # wrong side
    with pytest.raises(UnknownInstrument):
        broker.place_order(db, a.id, symbol="XYZ", side="buy", stop_loss=1)
    res = broker.place_order(db, a.id, symbol="XAUUSD", side="buy", stop_loss=1990, take_profit=2020)
    assert res["risk"]["approved"] and res["order"]["status"] == "filled"
    pos = db.get(PaperPosition, res["position"])
    assert pos.risk_amount <= 10_000 * 0.005 * 1.001
    assert pos.quantity >= 0.01


def test_stop_hit_on_new_bar_closes_position(db):
    last = _fresh_bars(db, end_offset=2)
    risk_engine.update_config(db, {"max_price_age_minutes": 200}, actor="user")
    a = acct.create_account(db, "A", 10_000)
    res = broker.place_order(db, a.id, symbol="XAUUSD", side="buy", stop_loss=1990, take_profit=2030, timeframe="1h")
    pos = db.get(PaperPosition, res["position"])
    # a new bar closes after the entry and trades through the stop
    db.add(CandleRow(symbol="XAUUSD", provider="twelve_data", timeframe="1h", ts=last + 3600, open=1995, high=1996,
                     low=1980, close=1985, volume=None))
    db.flush()
    broker.process_account(db, a)
    db.refresh(pos)
    assert pos.status == "closed" and pos.exit_reason.startswith("stop")
    assert pos.realized_pnl < 0
    assert db.get(type(a), a.id).balance < 10_000


def test_emergency_stop_and_daily_loss_block(db):
    _fresh_bars(db)
    a = acct.create_account(db, "A", 10_000)
    risk_engine.update_config(db, {"emergency_stop": True}, actor="user")
    res = broker.place_order(db, a.id, symbol="XAUUSD", side="buy", stop_loss=1990)
    assert res["order"]["status"] == "rejected" and "emergency_stop" in res["risk"]["failed"]
    risk_engine.update_config(db, {"emergency_stop": False}, actor="user")
    a.balance = 9_700  # -3% today > 2% daily limit
    res = broker.place_order(db, a.id, symbol="XAUUSD", side="buy", stop_loss=1990)
    assert "daily_loss" in res["risk"]["failed"]


def test_stale_price_blocks_trading(db):
    now = int(time.time()) // 3600 * 3600
    cs = [Candle(now - (300 - i) * 3600 - 10 * 86400, 2000, 2002, 1998, 2000, None) for i in range(300)]
    data_engine.store_candles(db, "XAUUSD", "1h", "twelve_data", cs)
    a = acct.create_account(db, "A", 10_000)
    res = broker.place_order(db, a.id, symbol="XAUUSD", side="buy", stop_loss=1990)
    assert "price_freshness" in res["risk"]["failed"]


def test_too_small_account_cannot_size(db):
    _fresh_bars(db)
    a = acct.create_account(db, "tiny", 100)
    with pytest.raises(RiskRejected):
        broker.place_order(db, a.id, symbol="XAUUSD", side="buy", stop_loss=1900)


def test_limit_order_fills_on_later_bar(db):
    last = _fresh_bars(db, end_offset=2)
    risk_engine.update_config(db, {"max_price_age_minutes": 200}, actor="user")
    a = acct.create_account(db, "A", 10_000)
    res = broker.place_order(db, a.id, symbol="XAUUSD", side="buy", order_type="limit", limit_price=1995,
                             stop_loss=1985, timeframe="1h")
    assert res["order"]["status"] == "pending"
    from app.models.entities import PaperOrder
    o = db.get(PaperOrder, res["order"]["id"])
    db.add(CandleRow(symbol="XAUUSD", provider="twelve_data", timeframe="1h", ts=last + 3600, open=1999,
                     high=2000, low=1990, close=1993, volume=None))
    db.flush()
    broker.process_account(db, a)
    db.refresh(o)
    assert o.status == "filled" and o.fill_price <= 1995


def test_correlation_is_measured_not_assumed(db):
    _fresh_bars(db, "XAUUSD")
    assert risk_engine.rolling_correlation(db, "XAUUSD", "XAUUSD") == 1.0
    assert risk_engine.rolling_correlation(db, "XAUUSD", "EURUSD") is None  # no data -> unknown (worst case used)
