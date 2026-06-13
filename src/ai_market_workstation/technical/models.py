"""Frozen dataclasses for the expanded technical analysis engine."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class IndicatorSet:
    sma_20: float | None
    sma_50: float | None
    sma_200: float | None
    ema_9: float | None
    ema_21: float | None
    rsi_14: float | None
    atr_14: float | None
    vwap: float | None
    distance_from_vwap_pct: float | None
    relative_volume: float | None
    volatility_state: str  # "expanding" | "contracting" | "neutral"


@dataclass(frozen=True)
class PatternSignal:
    name: str
    category: str  # "reversal" | "structure"
    direction: str  # "bullish" | "bearish" | "neutral"
    strength: int  # 0-100
    candle_count: int
    volume_confirmed: bool
    timeframe: str
    explanation: str
    failure_condition: str


@dataclass(frozen=True)
class PriceLevel:
    price: float
    level_type: str  # "support" | "resistance"
    source: str  # "swing_low" | "swing_high" | "repeated_touch" | "overnight" | "premarket"
    touch_count: int
    strength: int  # 0-100


@dataclass(frozen=True)
class LevelMap:
    supports: tuple[PriceLevel, ...]
    resistances: tuple[PriceLevel, ...]
    nearest_support: PriceLevel | None
    nearest_resistance: PriceLevel | None
    breakout_invalidation: float | None


@dataclass(frozen=True)
class TimeframeAnalysis:
    timeframe: str
    trend: str
    trend_strength: int  # 0-100
    indicators: IndicatorSet
    patterns: tuple[PatternSignal, ...]
    candle_count: int
    latest_close: float | None
    note: str


@dataclass(frozen=True)
class TimeframeAlignment:
    status: str  # "aligned" | "mixed" | "contradictory"
    dominant_timeframe: str
    higher_tf_trend: str
    lower_tf_trend: str
    contradiction_description: str | None


@dataclass(frozen=True)
class ConfirmationQuality:
    score: int  # 0-100
    signal_count: int
    confirmed_count: int
    penalties: tuple[str, ...]
    boosts: tuple[str, ...]
    explanation: str


@dataclass(frozen=True)
class TechnicalAnalysis:
    higher_tf: tuple[TimeframeAnalysis, ...]
    intraday: tuple[TimeframeAnalysis, ...]
    alignment: TimeframeAlignment
    reversal_signals: tuple[PatternSignal, ...]
    continuation_signals: tuple[PatternSignal, ...]
    levels: LevelMap
    confirmation: ConfirmationQuality
    # Backward-compatible summary fields
    trend: str
    latest_close: float | None
    support: float | None
    resistance: float | None
    volume_available: bool
    candle_count: int
    note: str
    technical_confidence_score: int
