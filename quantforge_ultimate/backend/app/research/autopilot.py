"""Research Autopilot: turns a natural-language research goal into a bounded research job.

The parser is deterministic and rule-based (works without any LLM). It
recognises symbols, timeframes, regimes, families and objectives in Turkish
and English. Anything it does not understand is reported back, not guessed.
"""
from __future__ import annotations

import re

from app.utils.instruments import INSTRUMENTS, TIMEFRAME_SECONDS

_TF_PATTERNS = [
    (r"\b1\s*(m|min|dk|dakika)\b", "1m"), (r"\b5\s*(m|min|dk|dakika)", "5m"), (r"\b15\s*(m|min|dk|dakika)", "15m"),
    (r"\b30\s*(m|min|dk|dakika)", "30m"), (r"\b1\s*(h|saat|saatlik|hour)", "1h"), (r"\b4\s*(h|saat|hour)", "4h"),
    (r"\b(1d|günlük|gunluk|daily)\b", "1d"),
]
_REGIME_WORDS = {
    "high_volatility": ["yüksek volatilite", "yuksek volatilite", "high volatility", "volatil"],
    "low_volatility": ["düşük volatilite", "dusuk volatilite", "low volatility", "sakin"],
    "strong_trend": ["güçlü trend", "guclu trend", "strong trend"],
    "weak_trend": ["zayıf trend", "zayif trend", "weak trend"],
    "sideways": ["yatay", "sideways", "range", "ranging"],
    "volatility_expansion": ["volatilite genişle", "expansion", "breakout", "kırılım", "kirilim"],
    "volatility_contraction": ["sıkışma", "sikisma", "contraction", "compression"],
}
_FAMILY_WORDS = {
    "mean_reversion": ["mean reversion", "ortalamaya dönüş", "ortalamaya donus"],
    "momentum_persistence": ["momentum"],
    "liquidity_sweep": ["likidite", "liquidity", "sweep"],
    "volatility_expansion": ["volatilite genişlemesi", "breakout", "kırılım"],
    "time_anomaly": ["saat", "zaman anomali", "time anomaly", "seasonality"],
    "multi_timeframe": ["çoklu zaman", "multi timeframe", "multi-timeframe"],
    "lead_lag": ["lead-lag", "lead lag", "öncü"],
    "stat_arb": ["arbitraj", "stat arb", "pairs"],
}
_ALIASES = {"altın": "XAUUSD", "altin": "XAUUSD", "gold": "XAUUSD", "bitcoin": "BTCUSDT", "btc": "BTCUSDT",
            "ethereum": "ETHUSDT", "eth": "ETHUSDT", "solana": "SOLUSDT", "eurusd": "EURUSD", "eur/usd": "EURUSD",
            "usdjpy": "USDJPY", "usd/jpy": "USDJPY", "gbpusd": "GBPUSD", "xau/usd": "XAUUSD"}


def parse_goal(text: str) -> dict:
    t = text.lower()
    out: dict = {"raw": text, "understood": [], "not_understood": []}
    symbol = next((s for s in INSTRUMENTS if s.lower() in t), None)
    if symbol is None:
        symbol = next((v for k, v in _ALIASES.items() if k in t), None)
    if symbol:
        out["symbol"] = symbol
        out["understood"].append(f"symbol={symbol}")
    for pat, tf in _TF_PATTERNS:
        if re.search(pat, t):
            out["timeframe"] = tf
            out["understood"].append(f"timeframe={tf}")
            break
    regimes = [r for r, words in _REGIME_WORDS.items() if any(w in t for w in words)]
    if regimes:
        out["regimes"] = regimes
        out["understood"].append(f"regimes={','.join(regimes)}")
    fams = [f for f, words in _FAMILY_WORDS.items() if any(w in t for w in words)]
    if fams:
        out["families"] = fams
        out["understood"].append(f"families={','.join(fams)}")
    if any(w in t for w in ("drawdown", "düşük risk", "dusuk risk", "daha düşük drawdown", "low drawdown")):
        out["objective"] = "low_drawdown"
        out["understood"].append("objective=low_drawdown")
    if "symbol" not in out:
        out["not_understood"].append("no symbol recognised (e.g. XAUUSD, EURUSD, BTCUSDT)")
    if "timeframe" not in out:
        out["not_understood"].append("no timeframe recognised; default 1h will be used")
        out["timeframe"] = "1h"
    assert out["timeframe"] in TIMEFRAME_SECONDS
    return out
