"""Independent risk engine.

The risk engine is the final authority before any paper order. It is a
separate module with its own persisted configuration; the adaptive engine,
the research engine and the optional LLM layer have NO code path that writes
risk settings (``update_config`` only accepts the actors "user" and "admin"
coming from authenticated API calls).

Limits have two layers: user-adjustable values inside SAFE bounds, and an
ADMIN layer (requires X-Admin-Key) that can raise them up to absolute caps.
No layer can disable the drawdown/daily-loss protections entirely.
"""
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ForbiddenError, ValidationFailed
from app.core.security import get_setting, set_setting
from app.models.entities import Candle as CandleRow
from app.models.entities import EquitySnapshot, PaperAccount, PaperPosition, RiskEvent
from app.utils.events import emit


@dataclass
class RiskConfig:
    risk_per_trade: float = 0.005
    max_daily_loss: float = 0.02
    max_weekly_loss: float = 0.04
    max_drawdown: float = 0.10
    max_open_positions: int = 3
    max_correlated_risk: float = 0.0125  # combined correlated risk as fraction of equity
    max_leverage: float = 10.0  # account notional / equity
    max_consecutive_losses: int = 4
    cooldown_minutes: int = 240
    max_spread_multiple: float = 2.5  # current spread vs instrument default
    abnormal_range_atr: float = 4.0  # last bar range > k * ATR blocks new entries
    min_data_quality: float = 70.0
    max_price_age_minutes: float = 90.0
    emergency_stop: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


# (min, safe_max_without_admin, absolute_max_with_admin)
BOUNDS = {
    "risk_per_trade": (0.0005, 0.01, 0.03),
    "max_daily_loss": (0.002, 0.03, 0.08),
    "max_weekly_loss": (0.005, 0.06, 0.15),
    "max_drawdown": (0.01, 0.15, 0.30),
    "max_open_positions": (1, 10, 30),
    "max_correlated_risk": (0.001, 0.02, 0.06),
    "max_leverage": (1.0, 20.0, 50.0),
    "max_consecutive_losses": (1, 10, 25),
    "cooldown_minutes": (0, 1440, 10080),
    "max_spread_multiple": (1.0, 4.0, 10.0),
    "abnormal_range_atr": (1.5, 8.0, 20.0),
    "min_data_quality": (40.0, 100.0, 100.0),
    "max_price_age_minutes": (1.0, 240.0, 1440.0),
}
# Loosening these requires admin even inside the safe range (lower = looser).
_MIN_LOOSEN_ADMIN = {"min_data_quality": 60.0}

_KEY = "risk_config"


def load_config(db: Session) -> RiskConfig:
    raw = get_setting(db, _KEY)
    cfg = RiskConfig()
    if raw:
        data = json.loads(raw)
        for k, v in data.items():
            if hasattr(cfg, k):
                setattr(cfg, k, type(getattr(cfg, k))(v))
    return cfg


def update_config(db: Session, changes: dict, *, actor: str) -> RiskConfig:
    if actor not in ("user", "admin"):
        raise ForbiddenError("Only an authenticated user/admin may change risk limits.")
    cfg = load_config(db)
    for k, v in changes.items():
        if not hasattr(cfg, k):
            raise ValidationFailed(f"unknown risk setting {k}")
        if k == "emergency_stop":
            cfg.emergency_stop = bool(v)
            continue
        lo, safe_hi, abs_hi = BOUNDS[k]
        v = type(getattr(cfg, k))(v)
        hi = abs_hi if actor == "admin" else safe_hi
        if not (lo <= v <= hi):
            raise ForbiddenError(f"{k}={v} outside allowed range [{lo}, {hi}]"
                                 + ("" if actor == "admin" else " (admin confirmation can raise the upper bound)"))
        if k in _MIN_LOOSEN_ADMIN and v < _MIN_LOOSEN_ADMIN[k] and actor != "admin":
            raise ForbiddenError(f"lowering {k} below {_MIN_LOOSEN_ADMIN[k]} requires admin confirmation")
        setattr(cfg, k, v)
    set_setting(db, _KEY, json.dumps(cfg.to_dict()))
    log_event(db, None, "config_changed", "info", f"Risk configuration changed by {actor}", {"changes": changes})
    return cfg


def log_event(db: Session, account_id: str | None, kind: str, severity: str, message: str, details: dict | None = None):
    db.add(RiskEvent(ts=time.time(), account_id=account_id, kind=kind, severity=severity, message=message,
                     details=details or {}))
    db.flush()


# ----------------------------------------------------------------- account state
def _day_start(ts: float) -> float:
    return ts - ts % 86400


def _week_start(ts: float) -> float:
    d = _day_start(ts)
    weekday = int((d // 86400 + 3) % 7)
    return d - weekday * 86400


def _equity_at(db: Session, account_id: str, ts: float) -> float | None:
    row = db.execute(select(EquitySnapshot).where(EquitySnapshot.account_id == account_id, EquitySnapshot.ts <= ts)
                     .order_by(EquitySnapshot.ts.desc()).limit(1)).scalar_one_or_none()
    return row.equity if row else None


def account_state(db: Session, account: PaperAccount, equity_now: float) -> dict:
    now = time.time()
    day_eq = _equity_at(db, account.id, _day_start(now)) or account.initial_balance
    week_eq = _equity_at(db, account.id, _week_start(now)) or account.initial_balance
    # account created during the period -> use initial balance as the start reference
    if account.created_at > _day_start(now):
        day_eq = account.initial_balance
    if account.created_at > _week_start(now):
        week_eq = account.initial_balance
    peak = max(account.peak_equity, equity_now)
    closed = db.execute(select(PaperPosition).where(PaperPosition.account_id == account.id,
                                                    PaperPosition.status == "closed")
                        .order_by(PaperPosition.closed_at.desc()).limit(50)).scalars().all()
    consec = 0
    for p in closed:
        if p.realized_pnl < 0:
            consec += 1
        else:
            break
    last_loss = next((p.closed_at for p in closed if p.realized_pnl < 0), None)
    open_pos = db.execute(select(PaperPosition).where(PaperPosition.account_id == account.id,
                                                      PaperPosition.status == "open")).scalars().all()
    return {
        "equity": equity_now, "day_start_equity": day_eq, "week_start_equity": week_eq, "peak_equity": peak,
        "daily_pnl_pct": (equity_now - day_eq) / day_eq if day_eq else 0.0,
        "weekly_pnl_pct": (equity_now - week_eq) / week_eq if week_eq else 0.0,
        "drawdown_pct": (peak - equity_now) / peak if peak else 0.0,
        "consecutive_losses": consec, "last_loss_at": last_loss, "open_positions": open_pos,
    }


# ----------------------------------------------------------------- correlation
def rolling_correlation(db: Session, a: str, b: str, timeframe: str = "1h", bars: int = 200) -> float | None:
    """Correlation of returns over the most recent common bars (changes over time)."""
    if a == b:
        return 1.0

    def closes(sym: str) -> dict[int, float]:
        rows = db.execute(select(CandleRow.ts, CandleRow.close).where(CandleRow.symbol == sym,
                                                                      CandleRow.timeframe == timeframe,
                                                                      CandleRow.is_demo.is_(False))
                          .order_by(CandleRow.ts.desc()).limit(bars * 2)).all()
        return {int(t): float(c) for t, c in rows}

    ca, cb = closes(a), closes(b)
    common = sorted(set(ca) & set(cb))[-bars:]
    if len(common) < 50:
        return None
    xa = np.diff(np.log([ca[t] for t in common]))
    xb = np.diff(np.log([cb[t] for t in common]))
    if xa.std() == 0 or xb.std() == 0:
        return None
    return float(np.corrcoef(xa, xb)[0, 1])


def correlated_risk(db: Session, symbol: str, direction: int, risk_amount: float, open_positions: list[PaperPosition]) -> dict:
    total = risk_amount
    parts = []
    for p in open_positions:
        corr = rolling_correlation(db, symbol, p.symbol)
        assumed = corr is None
        c = 1.0 if assumed else corr  # unknown correlation -> conservative
        d2 = 1 if p.side == "long" else -1
        contrib = (p.risk_amount or 0.0) * c * direction * d2
        if contrib > 0:
            total += contrib
        parts.append({"symbol": p.symbol, "side": p.side, "correlation": None if assumed else round(c, 3),
                      "assumed_worst_case": assumed, "contribution": round(contrib, 2)})
    return {"total": total, "components": parts}


# ----------------------------------------------------------------- checks
def pre_trade_check(db: Session, account: PaperAccount, *, equity_now: float, symbol: str, direction: int,
                    risk_amount: float, notional_usd: float, current_spread: float | None, default_spread: float,
                    data_quality: float | None, price_age_min: float | None, last_range_atr: float | None,
                    open_notional_usd: float) -> dict:
    cfg = load_config(db)
    st = account_state(db, account, equity_now)
    checks: list[dict] = []

    def add(name: str, ok: bool, detail: str):
        checks.append({"check": name, "passed": bool(ok), "detail": detail})

    add("emergency_stop", not cfg.emergency_stop, "emergency stop is " + ("ON" if cfg.emergency_stop else "off"))
    add("risk_per_trade", risk_amount <= equity_now * cfg.risk_per_trade * 1.001,
        f"risk {risk_amount:.2f} vs limit {equity_now * cfg.risk_per_trade:.2f}")
    add("daily_loss", st["daily_pnl_pct"] > -cfg.max_daily_loss,
        f"today {st['daily_pnl_pct']:.2%} (limit -{cfg.max_daily_loss:.2%})")
    add("weekly_loss", st["weekly_pnl_pct"] > -cfg.max_weekly_loss,
        f"week {st['weekly_pnl_pct']:.2%} (limit -{cfg.max_weekly_loss:.2%})")
    add("max_drawdown", st["drawdown_pct"] < cfg.max_drawdown,
        f"drawdown {st['drawdown_pct']:.2%} (limit {cfg.max_drawdown:.2%})")
    add("max_open_positions", len(st["open_positions"]) < cfg.max_open_positions,
        f"{len(st['open_positions'])} open (limit {cfg.max_open_positions})")
    cr = correlated_risk(db, symbol, direction, risk_amount, st["open_positions"])
    add("correlated_exposure", cr["total"] <= equity_now * cfg.max_correlated_risk,
        f"correlated risk {cr['total']:.2f} vs limit {equity_now * cfg.max_correlated_risk:.2f}")
    lev = (open_notional_usd + notional_usd) / equity_now if equity_now > 0 else float("inf")
    add("leverage", lev <= cfg.max_leverage, f"leverage {lev:.2f}x (limit {cfg.max_leverage}x)")
    in_cooldown = (st["consecutive_losses"] >= cfg.max_consecutive_losses and st["last_loss_at"] is not None
                   and time.time() - st["last_loss_at"] < cfg.cooldown_minutes * 60)
    add("consecutive_losses", not in_cooldown,
        f"{st['consecutive_losses']} consecutive losses" + (" – cooldown active" if in_cooldown else ""))
    add("data_quality", data_quality is not None and data_quality >= cfg.min_data_quality,
        f"data quality {data_quality} (min {cfg.min_data_quality})")
    add("price_freshness", price_age_min is not None and price_age_min <= cfg.max_price_age_minutes,
        f"price age {price_age_min if price_age_min is None else round(price_age_min, 1)} min")
    spread_ok = current_spread is None or current_spread <= default_spread * cfg.max_spread_multiple
    add("spread", spread_ok, f"spread {current_spread} vs max {default_spread * cfg.max_spread_multiple:.6g}")
    add("abnormal_volatility", last_range_atr is None or last_range_atr <= cfg.abnormal_range_atr,
        f"last bar range {last_range_atr if last_range_atr is None else round(last_range_atr, 2)}×ATR")
    failed = [c for c in checks if not c["passed"]]
    approved = not failed
    if not approved:
        log_event(db, account.id, "trade_rejected", "warning",
                  f"{symbol}: " + "; ".join(c["check"] for c in failed), {"checks": checks})
    return {"approved": approved, "checks": checks, "failed": [c["check"] for c in failed],
            "correlation": cr, "state": {k: v for k, v in st.items() if k != "open_positions"}}


def post_trade_monitor(db: Session, account: PaperAccount, equity_now: float) -> list[str]:
    """Alerts when limits are approached/breached (called after each paper tick)."""
    cfg = load_config(db)
    st = account_state(db, account, equity_now)
    alerts = []
    for name, value, limit in (("daily loss", -st["daily_pnl_pct"], cfg.max_daily_loss),
                               ("weekly loss", -st["weekly_pnl_pct"], cfg.max_weekly_loss),
                               ("drawdown", st["drawdown_pct"], cfg.max_drawdown)):
        if value >= limit:
            alerts.append(f"{name} limit breached ({value:.2%} ≥ {limit:.2%})")
        elif value >= 0.8 * limit:
            alerts.append(f"{name} at {value / limit:.0%} of limit")
    key = f"risk_alert_{account.id}"
    last = get_setting(db, key, "")
    joined = " | ".join(alerts)
    if alerts and joined != last:
        breached = any("breached" in a for a in alerts)
        log_event(db, account.id, "limit_alert", "critical" if breached else "warning", joined)
        emit(db, "risk", "Risk limit breached" if breached else "Approaching risk limit", f"{account.name}: {joined}",
             severity="critical" if breached else "warning", notify=True, details={"account_id": account.id})
    set_setting(db, key, joined)
    return alerts
