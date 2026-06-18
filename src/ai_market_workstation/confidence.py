"""Minimal Phase 1 confidence scoring with hard caps."""

from __future__ import annotations

from ai_market_workstation.models import (
    ConfidenceBreakdown,
    Contradiction,
    DataStatus,
    ExtendedHoursSummary,
    Freshness,
    MemorySummary,
    NarrativeSummary,
    NewsSummary,
    SectorContext,
)


def confidence_band(score: int) -> str:
    if score < 40:
        return "Low confidence"
    if score < 65:
        return "Medium confidence"
    if score < 80:
        return "Good confidence"
    return "High confidence"


def compute_confidence(
    data_status: DataStatus,
    *,
    is_held: bool,
    provider_disagreement: bool = False,
    news_summary: NewsSummary | None = None,
    contradictions: tuple[Contradiction, ...] = (),
    sector_context: SectorContext | None = None,
    extended_hours: ExtendedHoursSummary | None = None,
    narrative_summary: NarrativeSummary | None = None,
    memory_summary: MemorySummary | None = None,
    technical_score: int | None = None,
    technical_levels_available: bool = True,
) -> ConfidenceBreakdown:
    score = 78
    caps: list[str] = []
    penalties: list[str] = []

    if not technical_levels_available:
        caps.append("missing_technical_levels:55")
        penalties.append("missing_technical_levels:-12")
        score -= 12

    if data_status.price.freshness is Freshness.DELAYED:
        caps.append("delayed_data_only:85")
    if provider_disagreement:
        caps.append("significant_provider_disagreement:80")
        penalties.append("provider_disagreement:-10")
        score -= 10
    if not data_status.volume_reliable:
        caps.append("no_fresh_volume:75")
        penalties.append("missing_volume_confirmation:-6")
        score -= 6
    if data_status.price.freshness is Freshness.STALE_CACHE:
        caps.append("stale_cache_primary_source:65")
        penalties.append("stale_cache:-12")
        score -= 12
    if data_status.price.is_fallback:
        penalties.append("fallback_provider:-8")
        score -= 8
    if data_status.candles and data_status.candles.is_fallback:
        penalties.append("fallback_candles:-5")
        score -= 5
    if data_status.candles and not data_status.candles.available:
        penalties.append("missing_candles:-10")
        score -= 10
    if not data_status.news.available:
        penalties.append("missing_news:-8")
        score -= 8
    if news_summary:
        score += news_summary.confidence_impact
        if news_summary.generic_count:
            penalties.append("generic_news:-4")
            score -= 4
        if news_summary.low_quality_count:
            weak_penalty = min(8, news_summary.low_quality_count * 2)
            penalties.append(f"weak_news_quality:-{weak_penalty}")
            score -= weak_penalty
        if not news_summary.has_strong_company_catalyst:
            penalties.append("no_company_specific_catalyst:-5")
            score -= 5
    if narrative_summary and narrative_summary.primary:
        score += narrative_summary.confidence_impact
    if memory_summary and memory_summary.confidence_impact:
        score += memory_summary.confidence_impact
        if memory_summary.confidence_impact < 0:
            penalties.append(f"mixed_historical_outcomes:{memory_summary.confidence_impact}")
    if not data_status.quote_extended_hours_available and not data_status.candle_extended_hours_available:
        penalties.append("missing_extended_hours:-3")
        score -= 3
    if extended_hours and extended_hours.abnormal_move:
        penalties.append("abnormal_overnight_move:-4")
        score -= 4
    if sector_context and sector_context.divergence:
        penalties.append("sector_divergence:-6")
        score -= 6
    for contradiction in contradictions:
        penalties.append(f"{contradiction.kind}:{contradiction.penalty}")
        score += contradiction.penalty

    # Combined cap: both news AND sector context are missing/insufficient
    news_weak = (
        not data_status.news.available
        or (news_summary is not None and not news_summary.has_strong_company_catalyst and news_summary.average_quality < 40)
    )
    sector_insufficient = sector_context is None or sector_context.average_peer_change_pct is None
    if news_weak and sector_insufficient:
        caps.append("missing_news_and_sector_context:70")

    cap_values = [_cap_value(cap) for cap in caps]
    if cap_values:
        score = min(score, min(cap_values))

    score = max(0, min(100, score))
    position_score = 80 if is_held else None
    reason = _reason(data_status, caps, penalties)

    return ConfidenceBreakdown(
        final_score=score,
        band=confidence_band(score),
        technical=technical_score if technical_score is not None else (70 if score >= 65 else 62),
        news=64 if data_status.news.available else 45,
        data=76 if data_status.price.available and not data_status.price.is_fallback else 52,
        sector=68,
        narrative=66 if narrative_summary and narrative_summary.primary else None,
        memory=60 if memory_summary and (memory_summary.observations or memory_summary.outcomes) else None,
        position=position_score,
        news_relevance=news_summary.average_relevance if news_summary else None,
        news_quality=news_summary.average_quality if news_summary else None,
        caps_applied=tuple(caps),
        penalties_applied=tuple(penalties),
        reason=reason,
    )


def _cap_value(cap: str) -> int:
    return int(cap.rsplit(":", 1)[1])


def _reason(data_status: DataStatus, caps: list[str], penalties: list[str]) -> str:
    if data_status.price.is_fallback:
        return "Confidence is capped because primary data is unavailable and fallback data is being used."

    limits: list[str] = []
    if data_status.price.freshness is Freshness.DELAYED:
        limits.append("delayed price data")
    if not data_status.volume_reliable:
        limits.append("incomplete volume confirmation")
    if not data_status.news.available:
        limits.append("missing fresh news")
    if not data_status.quote_extended_hours_available and not data_status.candle_extended_hours_available:
        limits.append("missing extended-hours context")
    elif not data_status.quote_extended_hours_available:
        limits.append("no explicit extended-hours quote snapshot")

    if limits:
        return "Confidence is moderate because of " + ", ".join(limits) + "."
    if caps or penalties:
        return "Confidence reflects available data with some conflicting signals."
    return "Confidence reflects available price, news, and volume context."
