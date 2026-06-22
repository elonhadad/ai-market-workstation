"""Deterministic TechnicalAnalysis fixtures for MV-TIC setup tests."""

from __future__ import annotations

from ai_market_workstation.models import (
    AnalysisMode,
    AnalysisResult,
    Candle,
    ConfidenceBreakdown,
    Contradiction,
    CostTier,
    DataStatus,
    ExtendedHoursSummary,
    Freshness,
    NarrativeSignal,
    NarrativeSummary,
    NewsItem,
    NewsSummary,
    ProviderCapability,
    ProviderResult,
    Quote,
)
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
_DEFAULT_TECHNICAL = object()
_DEFAULT_NEWS_DATA = object()
_DEFAULT_NEWS_SUMMARY = object()
_DEFAULT_EXTENDED_HOURS = object()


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


def news_item(
    *,
    classification: str = "company_specific",
    published_at: str = "2026-06-22T13:00:00+00:00",
    is_generic: bool = False,
    quality_flags: tuple[str, ...] = (),
) -> NewsItem:
    return NewsItem(
        symbol="TEST",
        headline="TEST reports a company update",
        source="fixture",
        published_at=published_at,
        classification=classification,
        reliability="high",
        relevance_score=80,
        impact_score=5,
        is_generic=is_generic,
        quality_score=80,
        quality_flags=quality_flags,
    )


def news_summary(
    *,
    items: tuple[NewsItem, ...] = (),
    strong_company_specific_count: int = 0,
    sector_specific_count: int = 0,
    generic_count: int = 0,
    low_quality_count: int = 0,
) -> NewsSummary:
    return NewsSummary(
        items=items,
        top_items=items[:3],
        strong_company_specific_count=strong_company_specific_count,
        sector_specific_count=sector_specific_count,
        generic_count=generic_count,
        low_quality_count=low_quality_count,
        average_relevance=80 if items else 0,
        average_quality=80 if items else 0,
        has_strong_company_catalyst=strong_company_specific_count > 0,
        confidence_impact=0,
        explanation="Fixture news summary.",
    )


def analysis_result(
    *,
    technical: TechnicalAnalysis | None | object = _DEFAULT_TECHNICAL,
    volume_reliable: bool = True,
    news_available: bool = True,
    news_data: list[NewsItem] | None | object = _DEFAULT_NEWS_DATA,
    summary: NewsSummary | None | object = _DEFAULT_NEWS_SUMMARY,
    extended_hours_available: bool = True,
    extended_hours: ExtendedHoursSummary | None | object = _DEFAULT_EXTENDED_HOURS,
    freshness: Freshness = Freshness.REALTIME,
    candle_freshness: Freshness | None = None,
    confidence_score: int = 78,
    confidence_caps: tuple[str, ...] = (),
    contradictions: tuple[Contradiction, ...] = (),
    narrative_summary: NarrativeSummary | None = None,
    price_timestamp: str = "2026-06-22T14:00:00-04:00",
    data_limitations: tuple[str, ...] = (),
) -> AnalysisResult:
    if technical is _DEFAULT_TECHNICAL:
        technical = technical_analysis()
    if news_data is _DEFAULT_NEWS_DATA:
        news_data = []
    if summary is _DEFAULT_NEWS_SUMMARY:
        summary = news_summary(items=tuple(news_data or ()))
    if extended_hours is _DEFAULT_EXTENDED_HOURS:
        extended_hours = ExtendedHoursSummary(
            premarket_detected=True,
            after_hours_detected=False,
            regular_detected=True,
            overnight_gap_pct=1.0,
            overnight_support=99.7,
            overnight_resistance=100.3,
            abnormal_move=False,
            note="Fixture extended-hours summary.",
            prior_session_comparison_close=99.0,
            premarket_price=100.0,
            premarket_price_timestamp="2026-06-22T08:00:00-04:00",
            premarket_change_pct=1.01,
        )

    quote_result = ProviderResult(
        provider="fixture",
        capability=ProviderCapability.QUOTE,
        data=Quote(
            symbol="TEST",
            last=100.0,
            timestamp=price_timestamp,
            volume=1000 if volume_reliable else None,
            extended_hours_available=extended_hours_available,
        ),
        timestamp=price_timestamp,
        freshness=freshness,
        latency_ms=1,
        cost_tier=CostTier.CACHE,
        cached=False,
        errors=(),
    )
    news_result = ProviderResult(
        provider="fixture",
        capability=ProviderCapability.NEWS,
        data=news_data if news_available else None,
        timestamp="2026-06-22T14:00:00+00:00",
        freshness=Freshness.RECENT_CACHE if news_available else Freshness.UNAVAILABLE,
        latency_ms=1,
        cost_tier=CostTier.CACHE,
        cached=False,
        errors=() if news_available else ("News unavailable.",),
    )
    candle_result = None
    if candle_freshness is not None:
        candle_result = ProviderResult(
            provider="fixture",
            capability=ProviderCapability.CANDLES,
            data=[
                Candle(
                    symbol="TEST",
                    timeframe="5m",
                    timestamp="2026-06-22T13:55:00-04:00",
                    open=99.0,
                    high=100.0,
                    low=98.5,
                    close=99.5,
                    volume=900,
                    extended_hours=True,
                ),
                Candle(
                    symbol="TEST",
                    timeframe="5m",
                    timestamp="2026-06-22T14:00:00-04:00",
                    open=99.5,
                    high=100.5,
                    low=99.0,
                    close=100.0,
                    volume=1000,
                    extended_hours=True,
                ),
            ],
            timestamp="2026-06-22T14:00:00-04:00",
            freshness=candle_freshness,
            latency_ms=1,
            cost_tier=CostTier.CACHE,
            cached=False,
            errors=(),
        )
    data_status = DataStatus(
        price=quote_result,
        news=news_result,
        candles=candle_result,
        volume_reliable=volume_reliable,
        quote_extended_hours_available=extended_hours_available,
        candle_extended_hours_available=extended_hours_available,
        limitations=data_limitations,
    )
    confidence = ConfidenceBreakdown(
        final_score=confidence_score,
        band="Good confidence",
        technical=70,
        news=70,
        data=70,
        sector=70,
        caps_applied=confidence_caps,
    )
    return AnalysisResult(
        symbol="TEST",
        mode=AnalysisMode.DEEP,
        is_held=False,
        position=None,
        data_status=data_status,
        confidence=confidence,
        sections={"Summary": "Fixture analysis."},
        news_summary=summary,
        extended_hours=extended_hours,
        narrative_summary=narrative_summary,
        contradictions=contradictions,
        technical_analysis=(
            technical if isinstance(technical, TechnicalAnalysis) else None
        ),
    )


def news_narrative(
    *,
    tag: str = "fixture_news_narrative",
) -> NarrativeSummary:
    signal = NarrativeSignal(
        tag=tag,
        label="fixture news narrative",
        strength=70,
        evidence_types=("news", "price_action"),
        status="active",
        explanation="Fixture narrative.",
    )
    return NarrativeSummary(
        primary=signal,
        signals=(signal,),
        confidence_impact=0,
        explanation="Fixture narrative summary.",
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
