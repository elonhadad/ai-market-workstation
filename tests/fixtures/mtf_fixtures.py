"""Multi-timeframe candle fixtures for alignment and integration tests."""

from __future__ import annotations

from ai_market_workstation.models import Candle


def _c(o: float, h: float, l: float, c: float, v: int = 1000, tf: str = "5m") -> Candle:
    return Candle(
        symbol="TEST",
        timeframe=tf,
        timestamp="2024-01-01T10:00:00",
        open=o, high=h, low=l, close=c,
        volume=v,
        extended_hours=False,
    )


def _trend_candles(start: float, step: float, count: int, tf: str) -> list[Candle]:
    """Generate trending candles."""
    candles = []
    for i in range(count):
        o = start + i * step
        c = o + step
        h = max(o, c) + abs(step) * 0.2
        l = min(o, c) - abs(step) * 0.2
        candles.append(_c(o, h, l, c, 1000 + i * 20, tf))
    return candles


# All timeframes trending up — should produce "aligned"
ALIGNED_BULLISH = {
    "daily": _trend_candles(100, 1.5, 10, "daily"),
    "1H": _trend_candles(110, 0.8, 15, "1H"),
    "15m": _trend_candles(118, 0.4, 20, "15m"),
    "5m": _trend_candles(124, 0.2, 25, "5m"),
}

# All timeframes trending down — should produce "aligned"
ALIGNED_BEARISH = {
    "daily": _trend_candles(150, -1.5, 10, "daily"),
    "1H": _trend_candles(140, -0.8, 15, "1H"),
    "15m": _trend_candles(130, -0.4, 20, "15m"),
    "5m": _trend_candles(124, -0.2, 25, "5m"),
}

# Higher TF up, intraday down — should produce "contradictory"
CONTRADICTORY = {
    "daily": _trend_candles(100, 1.5, 10, "daily"),
    "1H": _trend_candles(110, 0.8, 15, "1H"),
    "15m": _trend_candles(130, -0.6, 20, "15m"),
    "5m": _trend_candles(124, -0.4, 25, "5m"),
}

# Higher TF up, intraday sideways — should produce "mixed"
MIXED = {
    "daily": _trend_candles(100, 1.5, 10, "daily"),
    "1H": _trend_candles(110, 0.8, 15, "1H"),
    "15m": _trend_candles(130, 0.01, 20, "15m"),  # ~sideways
    "5m": _trend_candles(130, -0.01, 25, "5m"),   # ~sideways
}

# Minimal data — only 5m available
MINIMAL_DATA = {
    "daily": [],
    "1H": [],
    "15m": [],
    "5m": _trend_candles(100, 0.3, 10, "5m"),
}
