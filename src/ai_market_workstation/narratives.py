"""Narrative intelligence v1.

This module uses deterministic evidence rules. It adds context and
explainability, not automated prediction.
"""

from __future__ import annotations

from ai_market_workstation.models import (
    ExtendedHoursSummary,
    NarrativeSignal,
    NarrativeSummary,
    NewsSummary,
    SectorContext,
    TaxonomyProfile,
    TechnicalSummary,
)

NARRATIVE_LABELS = {
    "semiconductor_weakness": "semiconductor weakness",
    "ai_infrastructure_rotation": "AI infrastructure rotation",
    "memory_recovery_cycle": "memory recovery cycle",
    "risk_off_rotation": "risk-off rotation",
    "bitcoin_linked_momentum": "bitcoin-linked momentum",
    "post_earnings_panic": "post-earnings panic",
    "macro_driven_selloff": "macro-driven selloff",
}


def detect_narratives(
    symbol: str,
    taxonomy: TaxonomyProfile,
    technical: TechnicalSummary,
    news: NewsSummary,
    sector: SectorContext,
    extended_hours: ExtendedHoursSummary,
) -> NarrativeSummary:
    raw_signals = tuple(
        sorted(
            (
                signal
                for signal in (
                    _semiconductor_weakness(taxonomy, technical, sector),
                    _ai_infrastructure_rotation(taxonomy, technical, news, sector),
                    _memory_recovery_cycle(taxonomy, technical, news, sector),
                    _risk_off_rotation(technical, news, sector),
                    _bitcoin_linked_momentum(taxonomy, technical, news, sector),
                    _post_earnings_panic(technical, news, extended_hours),
                    _macro_driven_selloff(news, sector),
                )
                if signal is not None
            ),
            key=lambda item: item.strength,
            reverse=True,
        )
    )
    primary = raw_signals[0] if raw_signals else None
    secondary = tuple(
        signal
        for signal in raw_signals[1:]
        if _is_durable_secondary(signal, news, primary)
    )
    signals = ((primary,) if primary else ()) + secondary
    impact = 3 if primary and primary.strength >= 70 else 1 if primary else 0
    explanation = (
        f"Primary narrative: {primary.label}."
        if primary
        else f"No durable narrative was detected for {symbol.upper()} from at least two evidence types."
    )
    return NarrativeSummary(primary=primary, signals=signals, confidence_impact=impact, explanation=explanation)


def _is_durable_secondary(
    signal: NarrativeSignal,
    news: NewsSummary,
    primary: NarrativeSignal | None,
) -> bool:
    evidence = set(signal.evidence_types)
    if len(evidence) < 2:
        return False
    if signal.tag == "risk_off_rotation" and primary is not None:
        return False
    if evidence.intersection({"news", "earnings_events", "macro"}):
        if news.average_relevance < 50 or news.average_quality < 55:
            return False
        if news.items and (news.generic_count + news.low_quality_count) >= len(news.items) / 2:
            return False
    return True


def _semiconductor_weakness(
    taxonomy: TaxonomyProfile,
    technical: TechnicalSummary,
    sector: SectorContext,
) -> NarrativeSignal | None:
    if "semiconductor_weakness" not in taxonomy.narrative_tags:
        return None
    evidence = []
    if sector.sector_trend == "weak":
        evidence.append("sector_movement")
    if technical.trend == "down":
        evidence.append("price_action")
    if len(evidence) < 2:
        return None
    return _signal(
        "semiconductor_weakness",
        72,
        tuple(evidence),
        "Broad chip-related weakness is supported by weak peer/ETF action and bearish price action.",
    )


def _ai_infrastructure_rotation(
    taxonomy: TaxonomyProfile,
    technical: TechnicalSummary,
    news: NewsSummary,
    sector: SectorContext,
) -> NarrativeSignal | None:
    if "ai_infrastructure_rotation" not in taxonomy.narrative_tags:
        return None
    headline_text = _headline_text(news)
    evidence = []
    if any(term in headline_text for term in ("ai", "gpu", "compute", "data center", "hpc")):
        evidence.append("news")
    if technical.trend == "up":
        evidence.append("price_action")
    if sector.sector_trend in {"strong", "weak"}:
        evidence.append("sector_movement")
    if len(evidence) < 2:
        return None
    return _signal(
        "ai_infrastructure_rotation",
        68,
        tuple(evidence),
        "AI/HPC infrastructure context is visible across news, price action, or peer movement.",
    )


def _memory_recovery_cycle(
    taxonomy: TaxonomyProfile,
    technical: TechnicalSummary,
    news: NewsSummary,
    sector: SectorContext,
) -> NarrativeSignal | None:
    if "memory_recovery_cycle" not in taxonomy.narrative_tags:
        return None
    headline_text = _headline_text(news)
    evidence = []
    if any(term in headline_text for term in ("memory", "dram", "nand", "pricing", "inventory")):
        evidence.append("news")
    if technical.trend == "up":
        evidence.append("price_action")
    if sector.sector_trend == "strong":
        evidence.append("sector_movement")
    if len(evidence) < 2:
        return None
    return _signal(
        "memory_recovery_cycle",
        66,
        tuple(evidence),
        "Memory-cycle language is supported by price or peer confirmation.",
    )


def _risk_off_rotation(
    technical: TechnicalSummary,
    news: NewsSummary,
    sector: SectorContext,
) -> NarrativeSignal | None:
    evidence = []
    if sector.sector_trend == "weak":
        evidence.append("sector_movement")
    if technical.trend == "down":
        evidence.append("price_action")
    if not news.has_strong_company_catalyst:
        evidence.append("missing_company_catalyst")
    if len(evidence) < 2:
        return None
    return _signal(
        "risk_off_rotation",
        62,
        tuple(evidence),
        "Weak price/sector action without a strong company catalyst can fit a risk-off rotation.",
    )


def _bitcoin_linked_momentum(
    taxonomy: TaxonomyProfile,
    technical: TechnicalSummary,
    news: NewsSummary,
    sector: SectorContext,
) -> NarrativeSignal | None:
    if "bitcoin_linked_momentum" not in taxonomy.narrative_tags:
        return None
    headline_text = _headline_text(news)
    evidence = []
    if any(term in headline_text for term in ("bitcoin", "btc", "mining", "hashrate")):
        evidence.append("news")
    if technical.trend == "up":
        evidence.append("price_action")
    if sector.sector_trend == "strong":
        evidence.append("sector_movement")
    if len(evidence) < 2:
        return None
    return _signal(
        "bitcoin_linked_momentum",
        74,
        tuple(evidence),
        "Bitcoin-linked infrastructure momentum is supported by price and related peer/ETF movement.",
    )


def _post_earnings_panic(
    technical: TechnicalSummary,
    news: NewsSummary,
    extended_hours: ExtendedHoursSummary,
) -> NarrativeSignal | None:
    if technical.trend != "down":
        return None
    headline_text = _headline_text(news)
    evidence = []
    if any(term in headline_text for term in ("earnings", "guidance", "margin")):
        evidence.append("earnings_events")
    if technical.trend == "down":
        evidence.append("price_action")
    if extended_hours.abnormal_move:
        evidence.append("volatility")
    if "earnings_events" not in evidence:
        return None
    if len(evidence) < 2:
        return None
    return _signal(
        "post_earnings_panic",
        70,
        tuple(evidence),
        "Earnings or guidance language is paired with weak price action or abnormal overnight movement.",
    )


def _macro_driven_selloff(news: NewsSummary, sector: SectorContext) -> NarrativeSignal | None:
    headline_text = _headline_text(news)
    evidence = []
    if any(term in headline_text for term in ("fed", "rates", "inflation", "yields", "macro")):
        evidence.append("news")
    if sector.sector_trend == "weak":
        evidence.append("sector_movement")
    if len(evidence) < 2:
        return None
    return _signal(
        "macro_driven_selloff",
        60,
        tuple(evidence),
        "Macro terms are present while the peer/sector basket is weak.",
    )


def _signal(tag: str, strength: int, evidence_types: tuple[str, ...], explanation: str) -> NarrativeSignal:
    return NarrativeSignal(
        tag=tag,
        label=NARRATIVE_LABELS[tag],
        strength=strength,
        evidence_types=evidence_types,
        status="active",
        explanation=explanation,
    )


def _headline_text(news: NewsSummary) -> str:
    return " ".join(item.headline.lower() for item in news.items)
