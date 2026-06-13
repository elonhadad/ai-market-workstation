"""Multi-timeframe analysis and alignment detection.

Supports: daily, 1H, 15m, 5m.
Alignment states: aligned, mixed, contradictory.
"""

from __future__ import annotations

from ai_market_workstation.models import Candle
from ai_market_workstation.technical.indicators import compute_indicators
from ai_market_workstation.technical.models import (
    TimeframeAlignment,
    TimeframeAnalysis,
)
from ai_market_workstation.technical.patterns import detect_patterns

HIGHER_TIMEFRAMES = ("daily", "1H")
INTRADAY_TIMEFRAMES = ("15m", "5m")


def analyze_timeframe(candles: list[Candle], timeframe: str) -> TimeframeAnalysis:
    """Analyze a single timeframe's candles."""
    if not candles:
        return TimeframeAnalysis(
            timeframe=timeframe,
            trend="unknown",
            trend_strength=0,
            indicators=compute_indicators([]),
            patterns=(),
            candle_count=0,
            latest_close=None,
            note=f"No data available for {timeframe}.",
        )

    indicators = compute_indicators(candles)
    patterns = detect_patterns(candles, timeframe)
    trend, strength = _determine_trend(candles, indicators)

    latest_close = candles[-1].close
    note = _build_note(timeframe, trend, strength, patterns, indicators)

    return TimeframeAnalysis(
        timeframe=timeframe,
        trend=trend,
        trend_strength=strength,
        indicators=indicators,
        patterns=patterns,
        candle_count=len(candles),
        latest_close=latest_close,
        note=note,
    )


def compute_alignment(
    higher_tf: tuple[TimeframeAnalysis, ...],
    intraday: tuple[TimeframeAnalysis, ...],
) -> TimeframeAlignment:
    """Determine alignment between higher and lower timeframes."""
    higher_trends = [tf.trend for tf in higher_tf if tf.trend != "unknown"]
    intraday_trends = [tf.trend for tf in intraday if tf.trend != "unknown"]

    if not higher_trends and not intraday_trends:
        return TimeframeAlignment(
            status="mixed",
            dominant_timeframe="none",
            higher_tf_trend="unknown",
            lower_tf_trend="unknown",
            contradiction_description="Insufficient data across all timeframes.",
        )

    higher_trend = _consensus_trend(higher_trends) if higher_trends else "unknown"
    lower_trend = _consensus_trend(intraday_trends) if intraday_trends else "unknown"

    # Determine dominant timeframe (highest available)
    dominant = "none"
    for tf in higher_tf:
        if tf.trend != "unknown":
            dominant = tf.timeframe
            break
    if dominant == "none":
        for tf in intraday:
            if tf.trend != "unknown":
                dominant = tf.timeframe
                break

    # Check alignment
    if higher_trend == "unknown" or lower_trend == "unknown":
        return TimeframeAlignment(
            status="mixed",
            dominant_timeframe=dominant,
            higher_tf_trend=higher_trend,
            lower_tf_trend=lower_trend,
            contradiction_description=None,
        )

    if higher_trend == lower_trend:
        return TimeframeAlignment(
            status="aligned",
            dominant_timeframe=dominant,
            higher_tf_trend=higher_trend,
            lower_tf_trend=lower_trend,
            contradiction_description=None,
        )

    if higher_trend == "sideways" or lower_trend == "sideways":
        return TimeframeAlignment(
            status="mixed",
            dominant_timeframe=dominant,
            higher_tf_trend=higher_trend,
            lower_tf_trend=lower_trend,
            contradiction_description=None,
        )

    # Opposing directions
    return TimeframeAlignment(
        status="contradictory",
        dominant_timeframe=dominant,
        higher_tf_trend=higher_trend,
        lower_tf_trend=lower_trend,
        contradiction_description=(
            f"Higher timeframes show {higher_trend} while intraday shows {lower_trend}."
        ),
    )


def _determine_trend(candles: list[Candle], indicators) -> tuple[str, int]:
    """Determine trend direction and strength from price action and indicators."""
    if len(candles) < 3:
        return "unknown", 0

    first = candles[0]
    last = candles[-1]
    change_pct = ((last.close - first.open) / first.open * 100) if first.open else 0

    # Base trend from price change
    if change_pct > 1.5:
        trend = "up"
        base_strength = min(80, int(40 + abs(change_pct) * 8))
    elif change_pct < -1.5:
        trend = "down"
        base_strength = min(80, int(40 + abs(change_pct) * 8))
    elif change_pct > 0.5:
        trend = "up"
        base_strength = 35
    elif change_pct < -0.5:
        trend = "down"
        base_strength = 35
    else:
        trend = "sideways"
        base_strength = 30

    # MA confirmation: price above/below key MAs
    strength = base_strength
    if indicators.ema_9 is not None and indicators.ema_21 is not None:
        if trend == "up" and indicators.ema_9 > indicators.ema_21:
            strength = min(90, strength + 10)
        elif trend == "down" and indicators.ema_9 < indicators.ema_21:
            strength = min(90, strength + 10)
        elif trend == "up" and indicators.ema_9 < indicators.ema_21:
            strength = max(20, strength - 10)
        elif trend == "down" and indicators.ema_9 > indicators.ema_21:
            strength = max(20, strength - 10)

    # RSI confirmation
    if indicators.rsi_14 is not None:
        if trend == "up" and indicators.rsi_14 > 55:
            strength = min(90, strength + 5)
        elif trend == "down" and indicators.rsi_14 < 45:
            strength = min(90, strength + 5)

    return trend, strength


def _consensus_trend(trends: list[str]) -> str:
    """Get consensus trend from a list of trend strings."""
    if not trends:
        return "unknown"
    up = sum(1 for t in trends if t == "up")
    down = sum(1 for t in trends if t == "down")
    if up > down:
        return "up"
    if down > up:
        return "down"
    return "sideways"


def _build_note(
    timeframe: str,
    trend: str,
    strength: int,
    patterns,
    indicators,
) -> str:
    parts: list[str] = [f"{timeframe}: trend {trend} (strength {strength})"]
    if patterns:
        names = [p.name for p in patterns[:3]]
        parts.append(f"patterns: {', '.join(names)}")
    if indicators.rsi_14 is not None:
        parts.append(f"RSI {indicators.rsi_14:.1f}")
    if indicators.volatility_state != "neutral":
        parts.append(f"volatility {indicators.volatility_state}")
    return "; ".join(parts) + "."
