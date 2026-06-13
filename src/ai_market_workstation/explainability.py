"""First-class explainability summaries."""

from __future__ import annotations

from ai_market_workstation.models import (
    ConfidenceBreakdown,
    Contradiction,
    DataStatus,
    ExplainabilitySummary,
    MemorySummary,
    NarrativeSummary,
    NewsSummary,
    SectorContext,
    TechnicalSummary,
)
from ai_market_workstation.response import freshness_label


def build_explainability(
    technical: TechnicalSummary,
    news: NewsSummary,
    sector: SectorContext,
    narratives: NarrativeSummary,
    memory: MemorySummary,
    data_status: DataStatus,
    confidence: ConfidenceBreakdown,
    contradictions: tuple[Contradiction, ...],
) -> ExplainabilitySummary:
    return ExplainabilitySummary(
        primary_interpretation=_primary_interpretation(technical, news, sector, narratives),
        supporting_evidence=_supporting_evidence(technical, news, sector, narratives, memory),
        why_it_may_be_wrong=_why_wrong(news, sector, data_status, contradictions),
        contradictions=tuple(item.description for item in contradictions),
        missing_data=tuple(data_status.limitations),
        freshness_impact=_freshness_impact(data_status),
        confidence_effects=tuple(confidence.penalties_applied + confidence.caps_applied),
    )


def _primary_interpretation(
    technical: TechnicalSummary,
    news: NewsSummary,
    sector: SectorContext,
    narratives: NarrativeSummary,
) -> str:
    if narratives.primary:
        return f"The current interpretation is shaped by {narratives.primary.label}."
    if news.has_strong_company_catalyst:
        return "The current interpretation is company-specific, but needs price and volume confirmation."
    if sector.sector_trend in {"weak", "strong"}:
        return f"The current interpretation is mostly sector-driven with {technical.trend} price action."
    return f"The current interpretation is a {technical.trend} technical setup with limited catalyst evidence."


def _supporting_evidence(
    technical: TechnicalSummary,
    news: NewsSummary,
    sector: SectorContext,
    narratives: NarrativeSummary,
    memory: MemorySummary,
) -> tuple[str, ...]:
    evidence = [
        f"Price action is {technical.trend}.",
        sector.note,
        news.explanation,
    ]
    if narratives.primary:
        evidence.append(
            f"Narrative evidence includes {', '.join(narratives.primary.evidence_types)}."
        )
    if memory.observations or memory.outcomes:
        evidence.append(memory.explanation)
    return tuple(evidence)


def _why_wrong(
    news: NewsSummary,
    sector: SectorContext,
    data_status: DataStatus,
    contradictions: tuple[Contradiction, ...],
) -> tuple[str, ...]:
    reasons: list[str] = []
    if contradictions:
        reasons.append("Contradictory evidence is present.")
    if news.low_quality_count:
        reasons.append("Some available headlines are weak or clickbait-like.")
    if not news.has_strong_company_catalyst:
        reasons.append("No strong company-specific catalyst was found.")
    if sector.divergence:
        reasons.append("The stock and its peer/sector context do not fully agree.")
    if not data_status.volume_reliable:
        reasons.append("Volume confirmation is incomplete.")
    return tuple(reasons or ("The read may be wrong if new company-specific data changes the setup.",))


def _freshness_impact(data_status: DataStatus) -> str:
    return (
        f"Price freshness is {freshness_label(data_status.price.freshness)}; "
        f"news freshness is {freshness_label(data_status.news.freshness)}; "
        f"volume reliable: {'yes' if data_status.volume_reliable else 'no'}."
    )
