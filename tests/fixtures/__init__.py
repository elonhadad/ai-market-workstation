"""Test fixtures: deterministic candle lists for pattern and indicator testing."""

from __future__ import annotations

from ai_market_workstation.models import Candle


def _c(o: float, h: float, l: float, c: float, v: int = 1000, tf: str = "5m") -> Candle:
    """Shorthand candle constructor."""
    return Candle(
        symbol="TEST",
        timeframe=tf,
        timestamp="2024-01-01T10:00:00",
        open=o, high=h, low=l, close=c,
        volume=v,
        extended_hours=False,
    )


# -- Bullish engulfing: bearish candle followed by larger bullish candle
BULLISH_ENGULFING = [
    _c(50, 51, 48, 48.5, 800),   # bearish: O=50, C=48.5
    _c(48, 52, 47.5, 51.5, 1200),  # bullish: body 3.5, prior body 1.5, engulfs
]

# -- Bearish engulfing: bullish candle followed by larger bearish candle
BEARISH_ENGULFING = [
    _c(48, 51, 47.5, 50.5, 800),   # bullish: O=48, C=50.5
    _c(51, 51.5, 47, 47.5, 1200),  # bearish: body 3.5, prior body 2.5, engulfs
]

# -- Hammer: small body at top, long lower wick (>=2x body), tiny upper wick
HAMMER = [
    _c(52, 52, 49, 50, 800),  # downtrend context
    _c(51, 51, 48, 49, 800),
    _c(50, 50, 47, 48, 800),
    _c(49, 49, 46, 47, 800),
    _c(48, 48, 45, 46, 800),  # clear downtrend
    _c(45.8, 46.5, 42, 46.4, 1200),  # hammer: body=0.6, range=4.5, lower=3.8, upper=0.1

]

# -- Shooting star: small body at bottom, long upper wick (>=2x body), tiny lower wick
SHOOTING_STAR = [
    _c(46, 48, 46, 47.5, 800),  # uptrend context
    _c(47.5, 49, 47, 48.5, 800),
    _c(48.5, 50, 48, 49.5, 800),
    _c(49.5, 51, 49, 50.5, 800),
    _c(50.5, 52, 50, 51.5, 800),  # clear uptrend
    _c(51.5, 55, 51.3, 52.0, 1200),  # shooting star: body=0.5, range=3.7, upper=3.0, lower=0.2
]

# -- Doji: body <= 10% of range
DOJI = [
    _c(50, 50, 49, 50, 800),
    _c(50.0, 52.0, 48.0, 50.05, 1000),  # body=0.05, range=4, ratio=1.25%
]

# -- Long upper wick rejection: upper wick > 60% of range and > 2.5x body
LONG_UPPER_WICK = [
    _c(50, 50, 49, 50, 800),
    _c(50.0, 54.0, 49.8, 50.3, 1000),  # body=0.3, upper_wick=3.7, range=4.2
]

# -- Long lower wick rejection: lower wick > 60% of range and > 2.5x body
LONG_LOWER_WICK = [
    _c(50, 50, 49, 50, 800),
    _c(50.0, 50.2, 46.0, 49.7, 1000),  # body=0.3, lower_wick=3.7, range=4.2
]

# -- Gap up reversal: open above prior high, close below prior close
GAP_UP_REVERSAL = [
    _c(50, 50, 49, 50, 800),
    _c(49, 51, 48, 50, 800),  # prior: high=51, close=50
    _c(52, 52.5, 48, 49, 1200),  # open=52 > prior high 51, close=49 < prior close 50
]

# -- Gap down reversal: open below prior low, close above prior close
GAP_DOWN_REVERSAL = [
    _c(50, 50, 49, 50, 800),
    _c(49, 51, 48, 50, 800),  # prior: low=48, close=50
    _c(47, 52, 46.5, 51, 1200),  # open=47 < prior low 48, close=51 > prior close 50
]

# -- Failed breakout: prev broke above resistance, current closed back below
FAILED_BREAKOUT = [
    # 10+ candles establishing resistance at ~52
    _c(50, 52, 49, 50, 800),
    _c(50, 51.5, 49, 50.5, 800),
    _c(50.5, 52, 49.5, 51, 800),
    _c(51, 52, 50, 50.5, 800),
    _c(50.5, 51.5, 49.5, 50, 800),
    _c(50, 52, 49, 51, 800),
    _c(51, 52, 50, 50.5, 800),
    _c(50.5, 51.5, 49.5, 51, 800),
    _c(51, 52, 50, 51.5, 800),
    _c(51.5, 52, 50.5, 51, 800),
    # Break above 52 (resistance)
    _c(51.5, 53, 51, 52.5, 1200),  # prev: broke above and closed above 52
    _c(52, 52.5, 50, 51, 1200),    # curr: closed back below 52
]

# -- Failed breakdown: prev broke below support, current closed back above
FAILED_BREAKDOWN = [
    # 10+ candles establishing support at ~48
    _c(50, 51, 48, 50, 800),
    _c(50, 51, 48.5, 49.5, 800),
    _c(49.5, 50.5, 48, 49, 800),
    _c(49, 50, 48, 49.5, 800),
    _c(49.5, 50.5, 48.5, 50, 800),
    _c(50, 51, 48, 49, 800),
    _c(49, 50, 48, 49.5, 800),
    _c(49.5, 50, 48.5, 49, 800),
    _c(49, 50, 48, 49.5, 800),
    _c(49.5, 50, 48.5, 50, 800),
    # Break below 48 (support)
    _c(48.5, 49, 47, 47.5, 1200),  # prev: broke below and closed below 48
    _c(47.5, 50, 47, 49, 1200),    # curr: closed back above 48
]

# -- No signal: sideways action with no clear pattern
NO_SIGNAL_SIDEWAYS = [
    _c(50, 50.5, 49.5, 50.1, 800),
    _c(50.1, 50.6, 49.6, 50.2, 800),
    _c(50.2, 50.7, 49.7, 50.0, 800),
    _c(50.0, 50.5, 49.5, 50.3, 800),
    _c(50.3, 50.8, 49.8, 50.1, 800),
]

# -- Strong uptrend (for indicator tests)
STRONG_UPTREND_30 = [
    _c(100 + i * 0.5, 100 + i * 0.5 + 0.3, 100 + i * 0.5 - 0.2, 100 + (i + 1) * 0.5, 1000 + i * 50)
    for i in range(30)
]

# -- Strong downtrend (for indicator tests)
STRONG_DOWNTREND_30 = [
    _c(120 - i * 0.5, 120 - i * 0.5 + 0.2, 120 - i * 0.5 - 0.3, 120 - (i + 1) * 0.5, 1000 + i * 50)
    for i in range(30)
]
