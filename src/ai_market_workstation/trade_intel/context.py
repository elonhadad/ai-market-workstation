"""Pure supporting context layers for MV-TIC."""

from __future__ import annotations

import math
from datetime import UTC, datetime

from ai_market_workstation.market_session import (
    classify_et_time,
    parse_timestamp_to_eastern,
)
from ai_market_workstation.models import (
    AnalysisResult,
    DataStatus,
    Freshness,
    NewsItem,
)
from ai_market_workstation.technical.models import TechnicalAnalysis, TimeframeAnalysis
from ai_market_workstation.trade_intel.confidence import (
    compute_trade_intel_confidence,
    recognized_catalyst_contradictions,
)
from ai_market_workstation.trade_intel.models import (
    CatalystClassification,
    CatalystKind,
    LevelAnchor,
    SessionContext,
    SetupClassification,
    SetupDirection,
    SetupKind,
    SetupStatus,
    SetupStructure,
    TradeIntelContext,
    VolumeConfirmation,
    VolumeState,
)

RELATIVE_VOLUME_REQUIRED = 1.5
MIN_INTRADAY_CANDLES = 3
ANCHOR_OVERLAP_ATR_MULTIPLE = 0.25
ANCHOR_OVERLAP_PRICE_PCT = 0.5


def classify_volume(
    setup: SetupClassification,
    technical: TechnicalAnalysis | None,
    data_status: DataStatus,
) -> VolumeConfirmation:
    """Classify relative-volume context without changing setup status."""

    primary = _select_primary_timeframe(technical)
    if not data_status.volume_reliable:
        return _unavailable_volume(
            "Volume data is unreliable and cannot support setup confirmation."
        )
    if primary is None:
        return _unavailable_volume(
            "No usable 5m or 15m technical timeframe is available for volume context.",
            reliable=True,
        )

    relative_volume = primary.indicators.relative_volume
    if (
        relative_volume is None
        or not _valid_number(relative_volume)
        or relative_volume <= 0
    ):
        return _unavailable_volume(
            "Relative volume is unavailable or invalid.",
            reliable=True,
        )

    direction_aligned = _direction_alignment(setup, primary)
    evidence = (
        f"{primary.timeframe} relative volume is {relative_volume:.2f}x.",
        f"Volume threshold is {RELATIVE_VOLUME_REQUIRED:.2f}x.",
        _direction_evidence(setup, primary, direction_aligned),
    )
    limitations = (
        "Direction alignment uses the existing primary-timeframe trend because "
        "raw candle direction is not retained in TechnicalAnalysis.",
    )

    if relative_volume >= RELATIVE_VOLUME_REQUIRED:
        if direction_aligned is True:
            state = VolumeState.ALIGNED
        elif direction_aligned is False:
            state = VolumeState.CONTRADICTORY
        else:
            state = VolumeState.NEUTRAL
    elif (
        relative_volume < 1.0
        and setup.kind in {
            SetupKind.BREAKOUT,
            SetupKind.BREAKDOWN,
            SetupKind.RECLAIM,
            SetupKind.PULLBACK,
        }
        and setup.status is SetupStatus.PENDING_CONFIRMATION
    ):
        state = VolumeState.WEAK
    else:
        state = VolumeState.NEUTRAL

    return VolumeConfirmation(
        state=state,
        relative_volume=relative_volume,
        relative_volume_required=RELATIVE_VOLUME_REQUIRED,
        direction_aligned=direction_aligned,
        reliable=True,
        evidence=evidence,
        limitations=limitations,
    )


def classify_catalyst(
    analysis: AnalysisResult,
) -> CatalystClassification:
    """Classify existing news artifacts without fetching or rescoring news."""

    news_result = analysis.data_status.news
    if not news_result.available or news_result.data is None:
        return CatalystClassification(
            kind=CatalystKind.UNAVAILABLE,
            latest_age_hours=None,
            limitations=("News data is unavailable for catalyst interpretation.",),
        )

    summary = analysis.news_summary
    if summary is None:
        return CatalystClassification(
            kind=CatalystKind.UNAVAILABLE,
            latest_age_hours=None,
            limitations=(
                "News retrieval succeeded, but NewsSummary is unavailable.",
            ),
        )

    age_hours, age_limitations = _latest_news_age(
        summary.items,
        news_result.timestamp,
    )
    evidence: list[str] = []
    limitations = list(age_limitations)

    if not news_result.data and not summary.items:
        kind = CatalystKind.NONE_FOUND
        evidence.append("News retrieval succeeded with no relevant items.")
    elif (
        summary.has_strong_company_catalyst
        or summary.strong_company_specific_count > 0
    ):
        kind = CatalystKind.COMPANY_SPECIFIC
        evidence.append(
            f"Strong company-specific items: "
            f"{summary.strong_company_specific_count}."
        )
    elif summary.sector_specific_count > 0:
        kind = CatalystKind.SECTOR_DRIVEN
        evidence.append(
            f"Sector-specific items: {summary.sector_specific_count}; no strong "
            "company-specific catalyst is present."
        )
    else:
        kind = CatalystKind.GENERIC_OR_WEAK
        evidence.append(
            "Available news does not qualify as a strong company-specific or "
            "sector catalyst."
        )
        if summary.generic_count or summary.low_quality_count:
            evidence.append(
                f"Generic items: {summary.generic_count}; low-quality items: "
                f"{summary.low_quality_count}."
            )

    primary = analysis.narrative_summary.primary if analysis.narrative_summary else None
    if primary and set(primary.evidence_types).intersection(
        {"news", "earnings_events", "macro"}
    ):
        evidence.append(
            f"Existing narrative {primary.tag} includes explicit news-related evidence."
        )

    contradictions = recognized_catalyst_contradictions(analysis)
    if contradictions:
        limitations.append(
            "Recognized catalyst contradiction: " + ", ".join(contradictions) + "."
        )

    return CatalystClassification(
        kind=kind,
        latest_age_hours=age_hours,
        evidence=_dedupe_strings(tuple(evidence)),
        limitations=_dedupe_strings(tuple(limitations)),
    )


def build_session_context(
    analysis: AnalysisResult,
    setup: SetupClassification,
    structure: SetupStructure,
) -> SessionContext:
    """Copy existing extended-hours context and assess anchor overlap."""

    current_session = _session_from_price_timestamp(
        analysis.data_status.price.timestamp
    )
    candles = analysis.data_status.candles
    if candles is not None and candles.freshness in {
        Freshness.STALE_CACHE,
        Freshness.HISTORICAL_ONLY,
        Freshness.UNAVAILABLE,
    }:
        return SessionContext(
            current_session=current_session,
            premarket_detected=None,
            after_hours_detected=None,
            premarket_change_pct=None,
            abnormal_move=None,
            overnight_support=None,
            overnight_resistance=None,
            anchor_overlap=None,
            limitations=(
                "Extended-hours context is unavailable because candle context "
                f"is {candles.freshness.value.replace('_', ' ')}.",
            ),
        )

    extended = analysis.extended_hours
    if extended is None or not analysis.data_status.extended_hours_available:
        return SessionContext(
            current_session=current_session,
            premarket_detected=None,
            after_hours_detected=None,
            premarket_change_pct=None,
            abnormal_move=None,
            overnight_support=None,
            overnight_resistance=None,
            anchor_overlap=None,
            limitations=(
                "Extended-hours context is unavailable.",
            ),
        )

    limitations: list[str] = []
    premarket_change = _optional_number(
        extended.premarket_change_pct,
        "Premarket change is invalid and was not copied.",
        limitations,
    )
    overnight_support = _optional_positive_number(
        extended.overnight_support,
        "Overnight support is invalid and was not copied.",
        limitations,
    )
    overnight_resistance = _optional_positive_number(
        extended.overnight_resistance,
        "Overnight resistance is invalid and was not copied.",
        limitations,
    )

    overlap = _anchor_overlap(
        setup,
        structure,
        analysis.technical_analysis,
        abnormal_move=extended.abnormal_move,
        overnight_support=overnight_support,
        overnight_resistance=overnight_resistance,
        limitations=limitations,
    )
    if extended.abnormal_move and overlap is True:
        limitations.append(
            "Abnormal premarket movement overlaps the setup anchor; "
            "session-driven distortion risk is elevated."
        )

    evidence = (
        f"Current market session from the price timestamp is {current_session}.",
        f"Premarket detected: {str(extended.premarket_detected).lower()}.",
        f"After-hours detected: {str(extended.after_hours_detected).lower()}.",
    )
    return SessionContext(
        current_session=current_session,
        premarket_detected=extended.premarket_detected,
        after_hours_detected=extended.after_hours_detected,
        premarket_change_pct=premarket_change,
        abnormal_move=extended.abnormal_move,
        overnight_support=overnight_support,
        overnight_resistance=overnight_resistance,
        anchor_overlap=overlap,
        evidence=evidence,
        limitations=_dedupe_strings(tuple(limitations)),
    )


def build_trade_intel_context(
    analysis: AnalysisResult,
    setup: SetupClassification,
    structure: SetupStructure,
) -> TradeIntelContext:
    """Build all Phase 4 context from already-produced analysis artifacts."""

    if structure.setup != setup:
        raise ValueError(
            "SetupStructure.setup must match the supplied SetupClassification."
        )

    volume = classify_volume(
        setup,
        analysis.technical_analysis,
        analysis.data_status,
    )
    catalyst = classify_catalyst(analysis)
    session = build_session_context(analysis, setup, structure)
    confidence = compute_trade_intel_confidence(
        analysis,
        setup,
        structure,
        volume,
        catalyst,
        session,
    )

    limitations = _dedupe_strings(
        volume.limitations
        + catalyst.limitations
        + session.limitations
        + structure.limitations
    )
    return TradeIntelContext(
        setup=setup,
        structure=structure,
        volume_confirmation=volume,
        catalyst=catalyst,
        session_context=session,
        confidence=confidence,
        limitations=limitations,
    )


def _select_primary_timeframe(
    technical: TechnicalAnalysis | None,
) -> TimeframeAnalysis | None:
    if technical is None:
        return None
    by_timeframe = {item.timeframe: item for item in technical.intraday}
    for timeframe in ("5m", "15m"):
        item = by_timeframe.get(timeframe)
        if (
            item is not None
            and item.candle_count >= MIN_INTRADAY_CANDLES
            and item.latest_close is not None
            and _valid_number(item.latest_close)
            and item.latest_close > 0
        ):
            return item
    return None


def _direction_alignment(
    setup: SetupClassification,
    primary: TimeframeAnalysis,
) -> bool | None:
    if setup.direction is SetupDirection.BULLISH:
        if primary.trend == "up":
            return True
        if primary.trend == "down":
            return False
    elif setup.direction is SetupDirection.BEARISH:
        if primary.trend == "down":
            return True
        if primary.trend == "up":
            return False
    return None


def _direction_evidence(
    setup: SetupClassification,
    primary: TimeframeAnalysis,
    aligned: bool | None,
) -> str:
    if aligned is True:
        state = "aligned"
    elif aligned is False:
        state = "contradictory"
    else:
        state = "unresolved"
    return (
        f"Setup direction is {setup.direction.value}; {primary.timeframe} trend "
        f"is {primary.trend}; direction alignment is {state}."
    )


def _unavailable_volume(
    limitation: str,
    *,
    reliable: bool = False,
) -> VolumeConfirmation:
    return VolumeConfirmation(
        state=VolumeState.UNAVAILABLE,
        relative_volume=None,
        relative_volume_required=RELATIVE_VOLUME_REQUIRED,
        direction_aligned=None,
        reliable=reliable,
        limitations=(limitation,),
    )


def _latest_news_age(
    items: tuple[NewsItem, ...],
    reference_timestamp: str | None,
) -> tuple[float | None, tuple[str, ...]]:
    reference = _parse_timestamp(reference_timestamp)
    published = tuple(
        parsed
        for item in items
        if (parsed := _parse_timestamp(item.published_at)) is not None
    )
    if reference is None:
        return None, ("News reference timestamp is unavailable or invalid.",)
    if not published:
        if items:
            return None, ("News item timestamps are unavailable or invalid.",)
        return None, ()

    latest = max(published)
    age = (reference - latest).total_seconds() / 3600
    if age == 0:
        return None, (
            "Latest news age is unavailable because the provider reference "
            "timestamp matches the latest item timestamp.",
        )
    if age < 0:
        return None, (
            "Latest news timestamp is after the provider reference timestamp; "
            "age is unavailable.",
        )
    return round(age, 2), ()


def _session_from_price_timestamp(timestamp: str | None) -> str:
    parsed = parse_timestamp_to_eastern(timestamp)
    if parsed is None:
        return "unavailable"
    return classify_et_time(parsed).value


def _anchor_overlap(
    setup: SetupClassification,
    structure: SetupStructure,
    technical: TechnicalAnalysis | None,
    *,
    abnormal_move: bool,
    overnight_support: float | None,
    overnight_resistance: float | None,
    limitations: list[str],
) -> bool | None:
    if not abnormal_move:
        return False

    comparisons: list[tuple[LevelAnchor, float]] = []
    missing_required = False
    if setup.kind is SetupKind.BREAKOUT:
        missing_required = not _append_comparison(
            comparisons,
            structure.resistance_anchor,
            overnight_resistance,
        )
    elif setup.kind in {
        SetupKind.BREAKDOWN,
        SetupKind.RECLAIM,
        SetupKind.PULLBACK,
    }:
        missing_required = not _append_comparison(
            comparisons,
            structure.support_anchor,
            overnight_support,
        )
    elif setup.kind is SetupKind.RANGE:
        support_available = _append_comparison(
            comparisons,
            structure.support_anchor,
            overnight_support,
        )
        resistance_available = _append_comparison(
            comparisons,
            structure.resistance_anchor,
            overnight_resistance,
        )
        missing_required = not (support_available and resistance_available)
    else:
        return None

    if not comparisons:
        limitations.append(
            "Abnormal premarket overlap is unavailable because required setup "
            "or overnight anchors are missing."
        )
        return None

    atr_value = _primary_atr(technical)
    if atr_value is None:
        limitations.append(
            "ATR is unavailable; anchor overlap uses a 0.5% price tolerance."
        )

    results = [
        abs(anchor.price - session_level)
        <= max(
            (atr_value or 0) * ANCHOR_OVERLAP_ATR_MULTIPLE,
            anchor.price * ANCHOR_OVERLAP_PRICE_PCT / 100,
        )
        for anchor, session_level in comparisons
    ]
    if any(results):
        return True
    if missing_required:
        limitations.append(
            "Abnormal premarket overlap cannot be ruled out because some "
            "required overnight anchors are missing."
        )
        return None
    return False


def _append_comparison(
    comparisons: list[tuple[LevelAnchor, float]],
    anchor: LevelAnchor | None,
    session_level: float | None,
) -> bool:
    if anchor is None or session_level is None:
        return False
    comparisons.append((anchor, session_level))
    return True


def _primary_atr(technical: TechnicalAnalysis | None) -> float | None:
    primary = _select_primary_timeframe(technical)
    if primary is None:
        return None
    value = primary.indicators.atr_14
    if value is None or not _valid_number(value) or value <= 0:
        return None
    return value


def _optional_number(
    value: float | None,
    limitation: str,
    limitations: list[str],
) -> float | None:
    if value is None:
        return None
    if not _valid_number(value):
        limitations.append(limitation)
        return None
    return value


def _optional_positive_number(
    value: float | None,
    limitation: str,
    limitations: list[str],
) -> float | None:
    parsed = _optional_number(value, limitation, limitations)
    if parsed is None:
        return None
    if parsed <= 0:
        limitations.append(limitation)
        return None
    return parsed


def _parse_timestamp(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def _dedupe_strings(values: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(value for value in values if value))


def _valid_number(value: float) -> bool:
    return math.isfinite(value)
