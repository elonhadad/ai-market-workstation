"""Technical analysis package — TA-1 core engine.

Exports:
    analyze_candles()           — backward-compatible single-timeframe analysis
    analyze_multi_timeframe()   — full multi-timeframe TA-1 analysis
"""

from __future__ import annotations

from ai_market_workstation.models import Candle, TechnicalSummary
from ai_market_workstation.technical.confirmation import compute_confirmation
from ai_market_workstation.technical.indicators import compute_indicators
from ai_market_workstation.technical.levels import compute_levels
from ai_market_workstation.technical.models import (
    ConfirmationQuality,
    IndicatorSet,
    LevelMap,
    PatternSignal,
    PriceLevel,
    TechnicalAnalysis,
    TimeframeAlignment,
    TimeframeAnalysis,
)
from ai_market_workstation.technical.mtf import (
    HIGHER_TIMEFRAMES,
    INTRADAY_TIMEFRAMES,
    analyze_timeframe,
    compute_alignment,
)
from ai_market_workstation.technical.patterns import detect_patterns

__all__ = [
    "analyze_candles",
    "analyze_multi_timeframe",
    "compute_indicators",
    "compute_levels",
    "compute_confirmation",
    "detect_patterns",
    "analyze_timeframe",
    "compute_alignment",
    "IndicatorSet",
    "PatternSignal",
    "PriceLevel",
    "LevelMap",
    "TimeframeAnalysis",
    "TimeframeAlignment",
    "ConfirmationQuality",
    "TechnicalAnalysis",
]


def analyze_candles(candles: list[Candle] | None) -> TechnicalSummary:
    """Backward-compatible wrapper: produces a TechnicalSummary from candles."""
    if not candles:
        return TechnicalSummary(
            trend="unknown",
            latest_close=None,
            support=None,
            resistance=None,
            volume_available=False,
            candle_count=0,
            note="No candle data was available for technical analysis.",
        )

    first = candles[0]
    last = candles[-1]
    support = min(candle.low for candle in candles)
    resistance = max(candle.high for candle in candles)
    volume_available = any(candle.volume > 0 for candle in candles)
    change = last.close - first.open
    change_pct = (change / first.open) * 100 if first.open else 0.0

    if change_pct > 0.75:
        trend = "up"
    elif change_pct < -0.75:
        trend = "down"
    else:
        trend = "sideways"

    note = (
        f"{len(candles)} candles analyzed. Latest close {last.close:.2f}; "
        f"range support {support:.2f}, resistance {resistance:.2f}; "
        f"session change {change_pct:+.2f}%."
    )
    if not volume_available:
        note += " Volume is missing, so confirmation is weaker."

    return TechnicalSummary(
        trend=trend,
        latest_close=last.close,
        support=support,
        resistance=resistance,
        volume_available=volume_available,
        candle_count=len(candles),
        note=note,
    )


def analyze_multi_timeframe(
    candle_sets: dict[str, list[Candle] | None],
    *,
    overnight_close: float | None = None,
    overnight_high: float | None = None,
    overnight_low: float | None = None,
    premarket_high: float | None = None,
    premarket_low: float | None = None,
) -> TechnicalAnalysis:
    """Full multi-timeframe analysis (TA-1).

    Args:
        candle_sets: dict mapping timeframe label to candle list.
            Keys should be from: "daily", "1H", "15m", "5m".
        overnight_close/high/low: overnight session levels.
        premarket_high/low: premarket session levels.
    """
    # Analyze each timeframe
    higher_tf_analyses: list[TimeframeAnalysis] = []
    intraday_analyses: list[TimeframeAnalysis] = []

    for tf_label in HIGHER_TIMEFRAMES:
        candles = candle_sets.get(tf_label)
        analysis = analyze_timeframe(candles or [], tf_label)
        higher_tf_analyses.append(analysis)

    for tf_label in INTRADAY_TIMEFRAMES:
        candles = candle_sets.get(tf_label)
        analysis = analyze_timeframe(candles or [], tf_label)
        intraday_analyses.append(analysis)

    higher_tf = tuple(higher_tf_analyses)
    intraday = tuple(intraday_analyses)

    # Alignment
    alignment = compute_alignment(higher_tf, intraday)

    # Collect all patterns
    all_patterns: list[PatternSignal] = []
    for tfa in higher_tf_analyses + intraday_analyses:
        all_patterns.extend(tfa.patterns)

    reversal_signals = tuple(p for p in all_patterns if p.category == "reversal")
    continuation_signals = ()  # Empty in TA-1

    # Levels — use the most granular available candles
    level_candles = _best_candles_for_levels(candle_sets)
    levels = compute_levels(
        level_candles,
        overnight_close=overnight_close,
        overnight_high=overnight_high,
        overnight_low=overnight_low,
        premarket_high=premarket_high,
        premarket_low=premarket_low,
    )

    # Confirmation
    volume_available = any(
        c.volume > 0
        for cs in candle_sets.values()
        if cs
        for c in cs
    )
    confirmation = compute_confirmation(
        tuple(all_patterns),
        alignment,
        volume_available,
    )

    # Backward-compatible summary fields
    trend = _overall_trend(higher_tf_analyses, intraday_analyses)
    latest_close = _latest_close(intraday_analyses, higher_tf_analyses)
    support_price = levels.nearest_support.price if levels.nearest_support else None
    resistance_price = levels.nearest_resistance.price if levels.nearest_resistance else None
    candle_count = sum(
        len(cs) for cs in candle_sets.values() if cs
    )

    note = _summary_note(alignment, reversal_signals, confirmation)

    return TechnicalAnalysis(
        higher_tf=higher_tf,
        intraday=intraday,
        alignment=alignment,
        reversal_signals=reversal_signals,
        continuation_signals=continuation_signals,
        levels=levels,
        confirmation=confirmation,
        trend=trend,
        latest_close=latest_close,
        support=support_price,
        resistance=resistance_price,
        volume_available=volume_available,
        candle_count=candle_count,
        note=note,
        technical_confidence_score=confirmation.score,
    )


def _best_candles_for_levels(candle_sets: dict[str, list[Candle] | None]) -> list[Candle]:
    """Pick best candles for level detection: prefer 5m, then 15m, then 1H, then daily."""
    for tf in ("5m", "15m", "1H", "daily"):
        candles = candle_sets.get(tf)
        if candles and len(candles) >= 5:
            return candles
    # Fallback: combine what we have
    all_candles: list[Candle] = []
    for cs in candle_sets.values():
        if cs:
            all_candles.extend(cs)
    return all_candles


def _overall_trend(
    higher: list[TimeframeAnalysis],
    intraday: list[TimeframeAnalysis],
) -> str:
    """Determine overall trend, preferring higher timeframes."""
    for tfa in higher:
        if tfa.trend != "unknown":
            return tfa.trend
    for tfa in intraday:
        if tfa.trend != "unknown":
            return tfa.trend
    return "unknown"


def _latest_close(
    intraday: list[TimeframeAnalysis],
    higher: list[TimeframeAnalysis],
) -> float | None:
    """Get most recent close, preferring most granular timeframe."""
    for tfa in reversed(intraday):
        if tfa.latest_close is not None:
            return tfa.latest_close
    for tfa in reversed(higher):
        if tfa.latest_close is not None:
            return tfa.latest_close
    return None


def _summary_note(
    alignment: TimeframeAlignment,
    reversal_signals: tuple[PatternSignal, ...],
    confirmation: ConfirmationQuality,
) -> str:
    parts: list[str] = []
    parts.append(f"Timeframes {alignment.status}")
    if alignment.contradiction_description:
        parts.append(f"({alignment.contradiction_description})")
    if reversal_signals:
        names = [s.name for s in reversal_signals[:3]]
        parts.append(f"Reversal signals: {', '.join(names)}")
    parts.append(f"Confirmation quality: {confirmation.score}/100")
    return ". ".join(parts) + "."
