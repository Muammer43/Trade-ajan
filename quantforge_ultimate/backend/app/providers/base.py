"""Provider abstraction and the in-memory candle series used by every engine."""
from __future__ import annotations

import threading
import time
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass, field

import numpy as np


@dataclass(frozen=True)
class Candle:
    ts: int  # bar open time, UTC epoch seconds
    open: float
    high: float
    low: float
    close: float
    volume: float | None = None


@dataclass
class CandleSeries:
    """Column-oriented OHLCV series (sorted, unique timestamps)."""

    symbol: str
    timeframe: str
    provider: str
    ts: np.ndarray
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    volume: np.ndarray  # NaN when the provider has no volume (spot FX)
    is_demo: bool = False
    meta: dict = field(default_factory=dict)

    def __len__(self) -> int:
        return int(self.ts.shape[0])

    @property
    def has_volume(self) -> bool:
        return bool(len(self) and np.isfinite(self.volume).mean() > 0.9 and np.nansum(self.volume) > 0)

    def slice(self, start: int, end: int) -> "CandleSeries":
        return CandleSeries(
            symbol=self.symbol, timeframe=self.timeframe, provider=self.provider,
            ts=self.ts[start:end], open=self.open[start:end], high=self.high[start:end],
            low=self.low[start:end], close=self.close[start:end], volume=self.volume[start:end],
            is_demo=self.is_demo, meta=dict(self.meta),
        )

    @classmethod
    def from_candles(cls, symbol: str, timeframe: str, provider: str, candles: list[Candle], is_demo: bool = False) -> "CandleSeries":
        candles = sorted({c.ts: c for c in candles}.values(), key=lambda c: c.ts)
        n = len(candles)
        arr = lambda f: np.fromiter((f(c) for c in candles), dtype=float, count=n)  # noqa: E731
        return cls(
            symbol=symbol, timeframe=timeframe, provider=provider,
            ts=np.fromiter((c.ts for c in candles), dtype=np.int64, count=n),
            open=arr(lambda c: c.open), high=arr(lambda c: c.high), low=arr(lambda c: c.low),
            close=arr(lambda c: c.close),
            volume=arr(lambda c: np.nan if c.volume is None else c.volume),
            is_demo=is_demo,
        )

    def to_candles(self) -> list[Candle]:
        return [
            Candle(int(self.ts[i]), float(self.open[i]), float(self.high[i]), float(self.low[i]),
                   float(self.close[i]), None if not np.isfinite(self.volume[i]) else float(self.volume[i]))
            for i in range(len(self))
        ]


class ProviderError(Exception):
    def __init__(self, message: str, *, retryable: bool = True):
        super().__init__(message)
        self.retryable = retryable


class RateLimiter:
    """Sliding-window limiter (thread safe). Blocks up to ``max_wait`` seconds."""

    def __init__(self, max_calls: int, per_seconds: float):
        self.max_calls = max_calls
        self.per_seconds = per_seconds
        self._calls: deque[float] = deque()
        self._lock = threading.Lock()

    def acquire(self, max_wait: float = 70.0) -> None:
        deadline = time.monotonic() + max_wait
        while True:
            with self._lock:
                now = time.monotonic()
                while self._calls and now - self._calls[0] > self.per_seconds:
                    self._calls.popleft()
                if len(self._calls) < self.max_calls:
                    self._calls.append(now)
                    return
                wait = self.per_seconds - (now - self._calls[0]) + 0.05
            if time.monotonic() + wait > deadline:
                raise ProviderError("client-side rate limit: provider quota exhausted for this minute")
            time.sleep(min(wait, 5.0))


class MarketDataProvider(ABC):
    name: str = "base"
    is_demo: bool = False
    # 'ohlc' for real candles, 'close_only' for reference fixings.
    data_kind: str = "ohlc"
    description: str = ""
    terms_note: str = ""

    @abstractmethod
    def configured(self) -> bool: ...

    @abstractmethod
    def supports(self, symbol: str, timeframe: str) -> bool: ...

    @abstractmethod
    def fetch(self, symbol: str, timeframe: str, start_ts: int | None = None,
              end_ts: int | None = None, limit: int = 1000) -> list[Candle]: ...

    def info(self) -> dict:
        return {
            "name": self.name,
            "configured": self.configured(),
            "is_demo": self.is_demo,
            "data_kind": self.data_kind,
            "description": self.description,
            "terms": self.terms_note,
        }
