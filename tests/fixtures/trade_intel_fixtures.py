"""Deterministic TechnicalAnalysis fixtures for MV-TIC setup tests."""

from __future__ import annotations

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
from ai_market_workstation.trade_intel.models import (
    SetupClassification,
    SetupDirection,
    SetupKind,
    SetupStatus,
)

_DEFAULT_SUPPORT = object()
_DEFAULT_RESISTANCE = object()


def setup_classification(
    kind: SetupKind,
    status: SetupStatus,
    direction: SetupDirection,
) -> SetupClassification:
    return SetupClassification(
        kind=kind,
        status=status,
        direction=direction,
    )


def pattern(
    name: str,
    *,
    direction: str,
    category: str = "structure",
    strength: int = 70,
    timeframe: str = "5m",
) -> PatternSignal:
    return PatternSignal(
        name=name,
        category=category,
        direction=direction,
        strength=strength,
        candle_count=2,
        volume_confirmed=False,
        timeframe=timeframe,
        explanation=f"Fixture {name}.",
        failure_condition="Fixture failure condition.",
    )


def price_level(
    price: float,
    level_type: str,
    *,
    source: str = "repeated_touch",
    touch_count: int = 4,
    strength: int = 70,
) -> PriceLevel:
    return PriceLevel(
        price=price,
        level_type=level_type,
        source=source,
        touch_count=touch_count,
        strength=strength,
    )


def technical_analysis(
    *,
    latest: float = 100.0,
    higher_trend: str = "up",
    lower_trend: str = "up",
    alignment_status: str | None = None,
    support: PriceLevel | None | object = _DEFAULT_SUPPORT,
    resistance: PriceLevel | None | object = _DEFAULT_RESISTANCE,
    atr: float | None = 1.0,
    relative_volume: float | None = 1.2,
    volatility_state: str = "neutral",
    patterns: tuple[PatternSignal, ...] = (),
    five_minute_candles: int = 20,
    fifteen_minute_candles: int = 20,
    higher_timeframe_candles: int = 20,
) -> TechnicalAnalysis:
    if support is _DEFAULT_SUPPORT:
        support = price_level(95.0, "support")
    if resistance is _DEFAULT_RESISTANCE:
        resistance = price_level(105.0, "resistance")

    status = alignment_status or _alignment_status(higher_trend, lower_trend)
    by_timeframe = {
        timeframe: tuple(item for item in patterns if item.timeframe == timeframe)
        for timeframe in ("daily", "1H", "15m", "5m")
    }

    higher_tf = (
        _timeframe(
            "daily",
            higher_trend,
            latest,
            atr,
            relative_volume,
            volatility_state,
            by_timeframe["daily"],
            higher_timeframe_candles,
        ),
        _timeframe(
            "1H",
            higher_trend,
            latest,
            atr,
            relative_volume,
            volatility_state,
            by_timeframe["1H"],
            higher_timeframe_candles,
        ),
    )
    intraday = (
        _timeframe(
            "15m",
            lower_trend,
            latest,
            atr,
            relative_volume,
            volatility_state,
            by_timeframe["15m"],
            fifteen_minute_candles,
        ),
        _timeframe(
            "5m",
            lower_trend,
            latest,
            atr,
            relative_volume,
            volatility_state,
            by_timeframe["5m"],
            five_minute_candles,
        ),
    )

    supports = (support,) if isinstance(support, PriceLevel) else ()
    resistances = (
        (resistance,) if isinstance(resistance, PriceLevel) else ()
    )
    reversal_signals = tuple(
        item for item in patterns if item.category == "reversal"
    )

    return TechnicalAnalysis(
        higher_tf=higher_tf,
        intraday=intraday,
        alignment=TimeframeAlignment(
            status=status,
            dominant_timeframe="daily",
            higher_tf_trend=higher_trend,
            lower_tf_trend=lower_trend,
            contradiction_description=(
                f"Higher timeframes show {higher_trend} while intraday shows "
                f"{lower_trend}."
                if status == "contradictory"
                else None
            ),
        ),
        reversal_signals=reversal_signals,
        continuation_signals=(),
        levels=LevelMap(
            supports=supports,
            resistances=resistances,
            nearest_support=support if isinstance(support, PriceLevel) else None,
            nearest_resistance=(
                resistance if isinstance(resistance, PriceLevel) else None
            ),
            breakout_invalidation=None,
        ),
        confirmation=ConfirmationQuality(
            score=50,
            signal_count=len(patterns),
            confirmed_count=0,
            penalties=(),
            boosts=(),
            explanation="Fixture confirmation.",
        ),
        trend=higher_trend,
        latest_close=latest,
        support=support.price if isinstance(support, PriceLevel) else None,
        resistance=(
            resistance.price if isinstance(resistance, PriceLevel) else None
        ),
        volume_available=relative_volume is not None,
        candle_count=(
            five_minute_candles
            + fifteen_minute_candles
            + higher_timeframe_candles * 2
        ),
        note="Fixture technical analysis.",
        technical_confidence_score=50,
    )


def _timeframe(
    timeframe: str,
    trend: str,
    latest: float,
    atr: float | None,
    relative_volume: float | None,
    volatility_state: str,
    patterns: tuple[PatternSignal, ...],
    candle_count: int,
) -> TimeframeAnalysis:
    available_latest = latest if candle_count else None
    return TimeframeAnalysis(
        timeframe=timeframe,
        trend=trend if candle_count else "unknown",
        trend_strength=60 if candle_count else 0,
        indicators=IndicatorSet(
            sma_20=latest - 1 if candle_count else None,
            sma_50=None,
            sma_200=None,
            ema_9=latest - 0.2 if candle_count else None,
            ema_21=latest - 0.5 if candle_count else None,
            rsi_14=55.0 if candle_count else None,
            atr_14=atr if candle_count else None,
            vwap=latest - 0.1 if candle_count else None,
            distance_from_vwap_pct=0.1 if candle_count else None,
            relative_volume=relative_volume if candle_count else None,
            volatility_state=volatility_state,
        ),
        patterns=patterns if candle_count else (),
        candle_count=candle_count,
        latest_close=available_latest,
        note=f"Fixture {timeframe}.",
    )


def _alignment_status(higher: str, lower: str) -> str:
    if higher == lower:
        return "aligned"
    if "sideways" in {higher, lower}:
        return "mixed"
    return "contradictory"
