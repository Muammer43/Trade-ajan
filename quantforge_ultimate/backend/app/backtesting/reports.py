"""Performance metrics. Small samples are flagged, never presented as reliable."""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import datetime, timezone

import numpy as np

from app.utils.instruments import timeframe_seconds

MIN_RELIABLE_TRADES = 30


def _streaks(pnls: list[float]) -> tuple[int, int]:
    best_w = best_l = cw = cl = 0
    for p in pnls:
        if p > 0:
            cw += 1
            cl = 0
        else:
            cl += 1
            cw = 0
        best_w, best_l = max(best_w, cw), max(best_l, cl)
    return best_w, best_l


def max_drawdown(equity: np.ndarray) -> tuple[float, float, np.ndarray]:
    """Returns (max drawdown fraction, max drawdown in currency, drawdown series fraction)."""
    if equity.size == 0:
        return 0.0, 0.0, equity
    peak = np.maximum.accumulate(equity)
    dd = (equity - peak) / np.where(peak > 0, peak, 1)
    dd_abs = peak - equity
    return float(-dd.min()), float(dd_abs.max()), dd


def daily_returns(equity: np.ndarray, ts: np.ndarray) -> np.ndarray:
    if equity.size < 2:
        return np.array([])
    days = ts // 86400
    last_idx = np.flatnonzero(np.diff(days, append=days[-1] + 1))
    daily_eq = equity[last_idx]
    if daily_eq.size < 2:
        return np.array([])
    return np.diff(daily_eq) / daily_eq[:-1]


def _side_stats(trades: list[dict], side: str) -> dict:
    ts = [t for t in trades if t["side"] == side]
    if not ts:
        return {"trades": 0, "net": 0.0, "win_rate": None, "expectancy": None}
    pn = [t["pnl"] for t in ts]
    return {"trades": len(ts), "net": round(sum(pn), 2), "win_rate": round(sum(p > 0 for p in pn) / len(pn), 4),
            "expectancy": round(sum(pn) / len(pn), 4)}


def compute_metrics(trades: list[dict], equity: np.ndarray, ts: np.ndarray, initial: float, timeframe: str,
                    asset_class: str) -> dict:
    n = len(trades)
    pnls = [t["pnl"] for t in trades]
    rs = [t["r_multiple"] for t in trades]
    gross_profit = sum(p for p in pnls if p > 0)
    gross_loss = -sum(p for p in pnls if p <= 0)
    net = sum(pnls)
    wins = sum(1 for p in pnls if p > 0)
    pf = gross_profit / gross_loss if gross_loss > 0 else (math.inf if gross_profit > 0 else 0.0)
    mdd, mdd_abs, _ = max_drawdown(equity) if equity.size else (0.0, 0.0, None)
    dr = daily_returns(equity, ts)
    ann = 365 if asset_class == "crypto" else 252
    sharpe = sortino = None
    if dr.size >= 20 and np.std(dr, ddof=1) > 0:
        sharpe = float(np.mean(dr) / np.std(dr, ddof=1) * math.sqrt(ann))
        downside = dr[dr < 0]
        if downside.size >= 2:
            dd_std = math.sqrt(float(np.mean(np.minimum(dr, 0) ** 2)))
            sortino = float(np.mean(dr) / dd_std * math.sqrt(ann)) if dd_std > 0 else None
    years = max((ts[-1] - ts[0]) / (365.25 * 86400), 1e-9) if ts.size > 1 else 0
    final = float(equity[-1]) if equity.size else initial
    cagr = (final / initial) ** (1 / years) - 1 if years > 0.05 and final > 0 else None
    calmar = cagr / mdd if (cagr is not None and mdd > 0) else None
    best_w, best_l = _streaks(pnls)
    step = timeframe_seconds(timeframe)
    avg_hold_bars = float(np.mean([t["bars_held"] for t in trades])) if n else 0.0
    monthly: dict[str, float] = {}
    if equity.size:
        month_keys = [datetime.fromtimestamp(int(x), tz=timezone.utc).strftime("%Y-%m") for x in ts]
        last_by_month: dict[str, float] = {}
        first_by_month: dict[str, float] = {}
        prev = initial
        for i, mk in enumerate(month_keys):
            if mk not in first_by_month:
                first_by_month[mk] = prev
            last_by_month[mk] = float(equity[i])
            prev = float(equity[i])
        monthly = {mk: round(last_by_month[mk] / first_by_month[mk] - 1, 6) for mk in last_by_month}
    exit_reasons: dict[str, int] = defaultdict(int)
    for t in trades:
        exit_reasons[t["exit_reason"]] += 1
    reliable = n >= MIN_RELIABLE_TRADES
    out = {
        "total_trades": n, "net_profit": round(net, 2), "net_return": round(net / initial, 6),
        "gross_profit": round(gross_profit, 2), "gross_loss": round(gross_loss, 2),
        "win_rate": round(wins / n, 4) if n else None,
        "profit_factor": (round(pf, 4) if math.isfinite(pf) else None),
        "profit_factor_infinite": bool(n and not math.isfinite(pf)),
        "expectancy": round(net / n, 4) if n else None,
        "expectancy_r": round(float(np.mean(rs)), 4) if n else None,
        "average_r": round(float(np.mean(rs)), 4) if n else None,
        "r_std": round(float(np.std(rs, ddof=1)), 4) if n > 1 else None,
        "max_drawdown": round(mdd, 6), "max_drawdown_abs": round(mdd_abs, 2),
        "sharpe": round(sharpe, 4) if sharpe is not None else None,
        "sortino": round(sortino, 4) if sortino is not None else None,
        "calmar": round(calmar, 4) if calmar is not None else None,
        "cagr": round(cagr, 6) if cagr is not None else None,
        "recovery_factor": round(net / mdd_abs, 4) if mdd_abs > 0 else None,
        "avg_holding_bars": round(avg_hold_bars, 2), "avg_holding_hours": round(avg_hold_bars * step / 3600, 2),
        "max_consecutive_wins": best_w, "max_consecutive_losses": best_l,
        "long": _side_stats(trades, "long"), "short": _side_stats(trades, "short"),
        "total_commission": round(sum(t["commission"] for t in trades), 2),
        "total_spread_cost": round(sum(t.get("spread_cost", 0.0) for t in trades), 2),
        "final_equity": round(final, 2), "monthly_returns": monthly, "exit_reasons": dict(exit_reasons),
        "reliable": reliable,
        "reliability_note": None if reliable else
        f"Only {n} trades (< {MIN_RELIABLE_TRADES}); statistics are not reliable.",
    }
    return out


def downsample(ts: np.ndarray, values: np.ndarray, max_points: int = 400) -> list[list[float]]:
    n = len(values)
    if n == 0:
        return []
    step = max(1, n // max_points)
    idx = list(range(0, n, step))
    if idx[-1] != n - 1:
        idx.append(n - 1)
    return [[int(ts[i]), round(float(values[i]), 4)] for i in idx]


def regime_breakdown(trades: list[dict]) -> dict:
    groups: dict[str, list[float]] = defaultdict(list)
    for t in trades:
        groups[t.get("regime") or "unknown"].append(t["r_multiple"])
    out = {}
    for k, rs in groups.items():
        arr = np.array(rs)
        out[k] = {"trades": len(rs), "expectancy_r": round(float(arr.mean()), 4),
                  "win_rate": round(float((arr > 0).mean()), 4),
                  "t_stat": round(float(arr.mean() / (arr.std(ddof=1) / math.sqrt(len(arr)))), 3)
                  if len(arr) > 2 and arr.std(ddof=1) > 0 else None,
                  "reliable": len(rs) >= MIN_RELIABLE_TRADES}
    return out


def trade_distribution(trades: list[dict], bins: int = 15) -> dict:
    if not trades:
        return {"bins": [], "counts": []}
    rs = np.array([t["r_multiple"] for t in trades])
    lo, hi = float(np.floor(rs.min())), float(np.ceil(rs.max()))
    if hi <= lo:
        hi = lo + 1
    counts, edges = np.histogram(rs, bins=bins, range=(lo, hi))
    return {"bins": [round(float(e), 3) for e in edges], "counts": counts.tolist()}
