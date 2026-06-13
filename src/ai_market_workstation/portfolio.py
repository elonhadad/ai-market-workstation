"""Pure portfolio ranking helpers for PI-1.

This module intentionally has no router, provider, CLI, MCP, or symbol-analysis
dependencies. It ranks already-built portfolio assessments only.
"""

from __future__ import annotations

from collections.abc import Iterable

from ai_market_workstation.models import (
    Freshness,
    PortfolioPositionAssessment,
    PortfolioRankingItem,
    PortfolioRankings,
)

PNL_SOURCE_BROKER = "broker_reported"
PNL_SOURCE_ESTIMATED = "estimated"
PNL_SOURCE_UNAVAILABLE = "unavailable"

DATA_QUALITY_WEIGHTS = {
    "unavailable_price": 45,
    "stale_price": 35,
    "stale_candles": 30,
    "timestamp_parse_failed": 30,
    "fallback_price": 25,
    "fallback_candles": 20,
    "provider_disagreement": 20,
    "active_session_uncertain": 18,
    "delayed_stale": 18,
    "missing_pnl": 15,
    "missing_market_value": 15,
    "cached_price": 12,
    "missing_news": 12,
    "historical_only_candles": 10,
    "missing_volume": 10,
    "delayed_price": 8,
    "missing_extended_hours": 8,
}

STALE_DATA_WEIGHTS = {
    "stale_price": 40,
    "stale_candles": 35,
    "timestamp_parse_failed": 30,
    "active_session_uncertain": 25,
    "delayed_stale": 20,
}


def build_portfolio_rankings(
    assessments: Iterable[PortfolioPositionAssessment],
    *,
    limit: int | None = None,
) -> PortfolioRankings:
    items = tuple(assessments)
    return PortfolioRankings(
        biggest_loss=rank_biggest_loss(items, limit=limit),
        largest_position=rank_largest_market_value(items, limit=limit),
        closest_to_support=rank_closest_to_support(items, limit=limit),
        weakest_technical=rank_weakest_technical(items, limit=limit),
        strongest_technical=rank_strongest_technical(items, limit=limit),
        biggest_positive_contributor=rank_biggest_positive_contributor(items, limit=limit),
        biggest_negative_contributor=rank_biggest_negative_contributor(items, limit=limit),
        highest_data_quality_risk=rank_highest_data_quality_risk(items, limit=limit),
        stale_data_risk=rank_stale_data_risk(items, limit=limit),
    )


def rank_biggest_loss(
    assessments: Iterable[PortfolioPositionAssessment],
    *,
    limit: int | None = None,
) -> tuple[PortfolioRankingItem, ...]:
    ranked = [_loss_item(assessment, label="largest reported damage") for assessment in assessments]
    return _rank(ranked, limit=limit)


def rank_largest_market_value(
    assessments: Iterable[PortfolioPositionAssessment],
    *,
    limit: int | None = None,
) -> tuple[PortfolioRankingItem, ...]:
    ranked = [_market_value_item(assessment) for assessment in assessments]
    return _rank(ranked, limit=limit)


def rank_closest_to_support(
    assessments: Iterable[PortfolioPositionAssessment],
    *,
    limit: int | None = None,
) -> tuple[PortfolioRankingItem, ...]:
    ranked = [_support_item(assessment) for assessment in assessments]
    return _rank(ranked, limit=limit)


def rank_weakest_technical(
    assessments: Iterable[PortfolioPositionAssessment],
    *,
    limit: int | None = None,
) -> tuple[PortfolioRankingItem, ...]:
    ranked = [_weak_technical_item(assessment) for assessment in assessments]
    return _rank(ranked, limit=limit)


def rank_strongest_technical(
    assessments: Iterable[PortfolioPositionAssessment],
    *,
    limit: int | None = None,
) -> tuple[PortfolioRankingItem, ...]:
    ranked = [_strong_technical_item(assessment) for assessment in assessments]
    return _rank(ranked, limit=limit)


def rank_biggest_positive_contributor(
    assessments: Iterable[PortfolioPositionAssessment],
    *,
    limit: int | None = None,
) -> tuple[PortfolioRankingItem, ...]:
    ranked = [_positive_contributor_item(assessment) for assessment in assessments]
    return _rank(ranked, limit=limit)


def rank_biggest_negative_contributor(
    assessments: Iterable[PortfolioPositionAssessment],
    *,
    limit: int | None = None,
) -> tuple[PortfolioRankingItem, ...]:
    ranked = [_loss_item(assessment, label="largest reported negative contributor") for assessment in assessments]
    return _rank(ranked, limit=limit)


def rank_highest_data_quality_risk(
    assessments: Iterable[PortfolioPositionAssessment],
    *,
    limit: int | None = None,
) -> tuple[PortfolioRankingItem, ...]:
    ranked = [_data_quality_item(assessment) for assessment in assessments]
    return _rank(ranked, limit=limit)


def rank_stale_data_risk(
    assessments: Iterable[PortfolioPositionAssessment],
    *,
    limit: int | None = None,
) -> tuple[PortfolioRankingItem, ...]:
    ranked = [_stale_data_item(assessment) for assessment in assessments]
    return _rank(ranked, limit=limit)


def rank_attention_first(
    assessments: Iterable[PortfolioPositionAssessment],
    *,
    limit: int | None = None,
) -> tuple[PortfolioRankingItem, ...]:
    ranked = [_attention_item(assessment) for assessment in assessments]
    return _rank(ranked, limit=limit)


def attention_first_score(assessment: PortfolioPositionAssessment) -> float:
    return _attention_components(assessment)[0]


def distance_to_support_pct(assessment: PortfolioPositionAssessment) -> float | None:
    if assessment.distance_to_support_pct is not None:
        return assessment.distance_to_support_pct
    if not assessment.latest_price or not assessment.support:
        return None
    if assessment.latest_price <= 0 or assessment.support <= 0:
        return None
    return ((assessment.latest_price - assessment.support) / assessment.latest_price) * 100


def data_quality_risk_score(assessment: PortfolioPositionAssessment) -> float:
    flags = set(assessment.data_quality_flags)
    if assessment.freshness is Freshness.STALE_CACHE:
        flags.add("stale_price")
    elif assessment.freshness is Freshness.DELAYED:
        flags.add("delayed_price")
    elif assessment.freshness is Freshness.HISTORICAL_ONLY:
        flags.add("historical_only_candles")
    elif assessment.freshness is Freshness.UNAVAILABLE:
        flags.add("unavailable_price")
    if assessment.pnl is None:
        flags.add("missing_pnl")
    if assessment.market_value is None:
        flags.add("missing_market_value")
    return float(sum(DATA_QUALITY_WEIGHTS.get(flag, 5) for flag in sorted(flags)))


def stale_data_risk_score(assessment: PortfolioPositionAssessment) -> float:
    flags = set(assessment.data_quality_flags)
    if assessment.freshness is Freshness.STALE_CACHE:
        flags.add("stale_price")
    return float(sum(STALE_DATA_WEIGHTS.get(flag, 0) for flag in sorted(flags)))


def _loss_item(assessment: PortfolioPositionAssessment, *, label: str) -> PortfolioRankingItem:
    limitations = list(assessment.limitations)
    evidence: list[str] = []
    if assessment.pnl is None:
        score = -1.0
        limitations.append("Broker-reported or estimated PnL is unavailable; missing PnL was not treated as zero.")
        evidence.append("PnL: unavailable.")
    else:
        score = max(0.0, -assessment.pnl)
        evidence.append(f"{_pnl_source_label(assessment.pnl_source)}: {_money(assessment.pnl)}{_pct_suffix(assessment.pnl_pct)}.")
    explanation = _explain(
        assessment.symbol,
        label,
        score,
        "ranked by reported negative PnL, with missing PnL limited",
        evidence,
        limitations,
    )
    return PortfolioRankingItem(
        symbol=assessment.symbol,
        score=score,
        label=label,
        explanation=explanation,
        evidence=tuple(evidence),
        method="negative_pnl_desc",
        limitations=tuple(limitations),
    )


def _market_value_item(assessment: PortfolioPositionAssessment) -> PortfolioRankingItem:
    limitations = list(assessment.limitations)
    evidence: list[str] = []
    if assessment.market_value is None:
        score = -1.0
        limitations.append("Market value is unavailable; missing market value was not treated as zero.")
        evidence.append("Market value: unavailable.")
    else:
        score = max(0.0, assessment.market_value)
        evidence.append(f"Market value: {_money(assessment.market_value)}.")
    label = "largest reported market value"
    explanation = _explain(
        assessment.symbol,
        label,
        score,
        "ranked by broker-reported market value, with missing values limited",
        evidence,
        limitations,
    )
    return PortfolioRankingItem(
        symbol=assessment.symbol,
        score=score,
        label=label,
        explanation=explanation,
        evidence=tuple(evidence),
        method="market_value_desc",
        limitations=tuple(limitations),
    )


def _support_item(assessment: PortfolioPositionAssessment) -> PortfolioRankingItem:
    limitations = list(assessment.limitations)
    evidence: list[str] = []
    distance = distance_to_support_pct(assessment)
    if distance is None:
        score = -1.0
        limitations.append("Support distance is unavailable because price or modeled support is missing.")
        evidence.append("Support distance: unavailable.")
    elif distance < 0:
        score = 200.0 + abs(distance)
        evidence.append(f"Price is {_pct(abs(distance))} below modeled support.")
    else:
        score = max(0.0, 100.0 - min(distance, 100.0))
        evidence.append(f"Price is {_pct(distance)} above modeled support.")
    if assessment.latest_price is not None:
        evidence.append(f"Latest available price: {assessment.latest_price:.2f}.")
    if assessment.support is not None:
        evidence.append(f"Modeled support: {assessment.support:.2f}.")
    _append_freshness_evidence(assessment, evidence, limitations)
    label = "closest to modeled support"
    explanation = _explain(
        assessment.symbol,
        label,
        score,
        "ranked by distance from latest available price to modeled support",
        evidence,
        limitations,
    )
    return PortfolioRankingItem(
        symbol=assessment.symbol,
        score=score,
        label=label,
        explanation=explanation,
        evidence=tuple(evidence),
        method="support_distance_asc",
        limitations=tuple(limitations),
    )


def _weak_technical_item(assessment: PortfolioPositionAssessment) -> PortfolioRankingItem:
    score = _technical_weakness_score(assessment)
    limitations = list(assessment.limitations)
    evidence = _technical_evidence(assessment)
    if assessment.technical_score is None:
        limitations.append("Technical score is unavailable; weakness ranking is partial.")
    _append_freshness_evidence(assessment, evidence, limitations)
    label = "weakest current technical picture"
    explanation = _explain(
        assessment.symbol,
        label,
        score,
        "ranked by trend, technical score, support proximity, PnL pressure, and data quality",
        evidence,
        limitations,
    )
    return PortfolioRankingItem(
        symbol=assessment.symbol,
        score=score,
        label=label,
        explanation=explanation,
        evidence=tuple(evidence),
        method="technical_weakness_desc",
        limitations=tuple(limitations),
    )


def _strong_technical_item(assessment: PortfolioPositionAssessment) -> PortfolioRankingItem:
    score = _technical_strength_score(assessment)
    limitations = list(assessment.limitations)
    evidence = _technical_evidence(assessment)
    if assessment.technical_score is None:
        limitations.append("Technical score is unavailable; strength ranking is partial.")
    _append_freshness_evidence(assessment, evidence, limitations)
    label = "strongest current technical read"
    explanation = _explain(
        assessment.symbol,
        label,
        score,
        "ranked by technical score, trend, support cushion, PnL contribution, and data quality",
        evidence,
        limitations,
    )
    return PortfolioRankingItem(
        symbol=assessment.symbol,
        score=score,
        label=label,
        explanation=explanation,
        evidence=tuple(evidence),
        method="technical_strength_desc",
        limitations=tuple(limitations),
    )


def _positive_contributor_item(assessment: PortfolioPositionAssessment) -> PortfolioRankingItem:
    limitations = list(assessment.limitations)
    evidence: list[str] = []
    if assessment.pnl is None:
        score = -1.0
        limitations.append("Broker-reported or estimated PnL is unavailable; contribution cannot be confirmed.")
        evidence.append("PnL: unavailable.")
    else:
        score = max(0.0, assessment.pnl)
        evidence.append(f"{_pnl_source_label(assessment.pnl_source)}: {_money(assessment.pnl)}{_pct_suffix(assessment.pnl_pct)}.")
    label = "largest reported positive contributor"
    explanation = _explain(
        assessment.symbol,
        label,
        score,
        "ranked by positive reported PnL, with missing PnL limited",
        evidence,
        limitations,
    )
    return PortfolioRankingItem(
        symbol=assessment.symbol,
        score=score,
        label=label,
        explanation=explanation,
        evidence=tuple(evidence),
        method="positive_pnl_desc",
        limitations=tuple(limitations),
    )


def _data_quality_item(assessment: PortfolioPositionAssessment) -> PortfolioRankingItem:
    score = data_quality_risk_score(assessment)
    limitations = list(assessment.limitations)
    evidence = _data_quality_evidence(assessment)
    if not evidence:
        evidence.append("No major data-quality flags.")
    label = "highest data-quality risk"
    explanation = _explain(
        assessment.symbol,
        label,
        score,
        "ranked by stale, delayed, fallback, missing-field, and provider-quality flags",
        evidence,
        limitations,
    )
    return PortfolioRankingItem(
        symbol=assessment.symbol,
        score=score,
        label=label,
        explanation=explanation,
        evidence=tuple(evidence),
        method="data_quality_risk_desc",
        limitations=tuple(limitations),
    )


def _stale_data_item(assessment: PortfolioPositionAssessment) -> PortfolioRankingItem:
    score = stale_data_risk_score(assessment)
    limitations = list(assessment.limitations)
    evidence = [f"Stale-data flag: {flag.replace('_', ' ')}." for flag in sorted(assessment.data_quality_flags) if flag in STALE_DATA_WEIGHTS]
    if assessment.freshness is Freshness.STALE_CACHE:
        evidence.append("Price freshness: stale cache.")
    if not evidence:
        evidence.append("No stale-data flags.")
    label = "stale-data risk"
    explanation = _explain(
        assessment.symbol,
        label,
        score,
        "ranked by stale price, stale candle, timestamp, and active-session freshness flags",
        evidence,
        limitations,
    )
    return PortfolioRankingItem(
        symbol=assessment.symbol,
        score=score,
        label=label,
        explanation=explanation,
        evidence=tuple(evidence),
        method="stale_data_risk_desc",
        limitations=tuple(limitations),
    )


def _attention_item(assessment: PortfolioPositionAssessment) -> PortfolioRankingItem:
    score, included, omitted, component_evidence = _attention_components(assessment)
    limitations = list(assessment.limitations)
    limitations.extend(f"Omitted {component} from attention score." for component in omitted)
    evidence = list(component_evidence)
    evidence.append("Included components: " + ", ".join(included) + ".")
    if omitted:
        evidence.append("Omitted components: " + ", ".join(omitted) + ".")
    label = "review priority"
    explanation = _explain(
        assessment.symbol,
        label,
        score,
        "weighted support proximity, negative contribution, technical weakness, data quality, and concentration when available",
        evidence,
        limitations,
    )
    return PortfolioRankingItem(
        symbol=assessment.symbol,
        score=score,
        label=label,
        explanation=explanation,
        evidence=tuple(evidence),
        method="attention_first_weighted_desc",
        limitations=tuple(limitations),
    )


def _attention_components(assessment: PortfolioPositionAssessment) -> tuple[float, tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    components: list[tuple[str, float, float, str]] = []
    omitted: list[str] = []

    support_risk = _support_proximity_risk(assessment)
    if support_risk is None:
        omitted.append("support proximity")
    else:
        components.append(("support proximity", 0.30, support_risk, f"Support proximity risk: {support_risk:.1f}/100."))

    if assessment.pnl is None:
        omitted.append("negative contribution")
    else:
        pnl_risk = max(0.0, min(100.0, -assessment.pnl_pct if assessment.pnl_pct is not None and assessment.pnl < 0 else 0.0))
        components.append(("negative contribution", 0.25, pnl_risk, f"Negative contribution risk: {pnl_risk:.1f}/100."))

    if assessment.technical_score is None and not assessment.technical_trend:
        omitted.append("technical weakness")
    else:
        tech_risk = _technical_weakness_score(assessment)
        components.append(("technical weakness", 0.20, tech_risk, f"Technical weakness risk: {tech_risk:.1f}/100."))

    data_risk = min(100.0, data_quality_risk_score(assessment))
    components.append(("data quality", 0.15, data_risk, f"Data-quality risk: {data_risk:.1f}/100."))

    if assessment.concentration_pct is None:
        omitted.append("concentration")
    else:
        concentration_risk = max(0.0, min(100.0, assessment.concentration_pct))
        components.append(("concentration", 0.10, concentration_risk, f"Concentration risk: {concentration_risk:.1f}/100."))

    if not components:
        return 0.0, (), tuple(omitted), ()

    total_weight = sum(weight for _, weight, _, _ in components)
    score = sum(weight * value for _, weight, value, _ in components) / total_weight
    included = tuple(name for name, _, _, _ in components)
    evidence = tuple(text for _, _, _, text in components)
    return round(score, 4), included, tuple(omitted), evidence


def _technical_strength_score(assessment: PortfolioPositionAssessment) -> float:
    score = float(assessment.technical_score if assessment.technical_score is not None else 40)
    trend = (assessment.technical_trend or "").lower()
    if trend == "up":
        score += 12
    elif trend == "down":
        score -= 18
    elif trend in {"mixed", "sideways"}:
        score -= 4

    distance = distance_to_support_pct(assessment)
    if distance is not None:
        if distance < 0:
            score -= 20
        else:
            score += min(8.0, distance / 2)
    if assessment.pnl_pct is not None:
        score += max(-8.0, min(8.0, assessment.pnl_pct / 4))
    score -= min(25.0, data_quality_risk_score(assessment) / 4)
    return round(max(0.0, min(100.0, score)), 4)


def _technical_weakness_score(assessment: PortfolioPositionAssessment) -> float:
    tech = float(assessment.technical_score if assessment.technical_score is not None else 50)
    score = 100.0 - tech
    trend = (assessment.technical_trend or "").lower()
    if trend == "down":
        score += 25
    elif trend in {"mixed", "sideways"}:
        score += 10
    elif trend == "up":
        score -= 8

    support_risk = _support_proximity_risk(assessment)
    if support_risk is not None:
        score += support_risk * 0.25
    if assessment.pnl_pct is not None and assessment.pnl is not None and assessment.pnl < 0:
        score += min(15.0, abs(assessment.pnl_pct) / 2)
    score += min(20.0, data_quality_risk_score(assessment) / 5)
    return round(max(0.0, min(100.0, score)), 4)


def _support_proximity_risk(assessment: PortfolioPositionAssessment) -> float | None:
    distance = distance_to_support_pct(assessment)
    if distance is None:
        return None
    if distance < 0:
        return 100.0
    if distance <= 2:
        return 85.0
    if distance <= 5:
        return 65.0
    if distance <= 10:
        return 35.0
    return 10.0


def _technical_evidence(assessment: PortfolioPositionAssessment) -> list[str]:
    evidence: list[str] = []
    if assessment.technical_score is not None:
        evidence.append(f"Technical score: {assessment.technical_score}/100.")
    else:
        evidence.append("Technical score: unavailable.")
    if assessment.technical_trend:
        evidence.append(f"Technical trend: {assessment.technical_trend}.")
    distance = distance_to_support_pct(assessment)
    if distance is not None:
        if distance < 0:
            evidence.append(f"Price is {_pct(abs(distance))} below modeled support.")
        else:
            evidence.append(f"Price is {_pct(distance)} above modeled support.")
    if assessment.pnl is not None:
        evidence.append(f"{_pnl_source_label(assessment.pnl_source)}: {_money(assessment.pnl)}{_pct_suffix(assessment.pnl_pct)}.")
    return evidence


def _data_quality_evidence(assessment: PortfolioPositionAssessment) -> list[str]:
    flags = sorted(set(assessment.data_quality_flags))
    evidence = [f"Data-quality flag: {flag.replace('_', ' ')}." for flag in flags]
    if assessment.freshness is Freshness.STALE_CACHE:
        evidence.append("Price freshness: stale cache.")
    elif assessment.freshness is Freshness.DELAYED:
        evidence.append("Price freshness: delayed.")
    elif assessment.freshness is Freshness.HISTORICAL_ONLY:
        evidence.append("Price freshness: historical only.")
    elif assessment.freshness is Freshness.UNAVAILABLE:
        evidence.append("Price freshness: unavailable.")
    if assessment.pnl is None:
        evidence.append("PnL is unavailable.")
    if assessment.market_value is None:
        evidence.append("Market value is unavailable.")
    return evidence


def _append_freshness_evidence(
    assessment: PortfolioPositionAssessment,
    evidence: list[str],
    limitations: list[str],
) -> None:
    if assessment.freshness is Freshness.STALE_CACHE:
        evidence.append("Price freshness: stale cache.")
        limitations.append("Price data is stale; ranking may have changed.")
    elif assessment.freshness is Freshness.DELAYED:
        evidence.append("Price freshness: delayed.")
        limitations.append("Price data is delayed; ranking may have changed.")
    elif assessment.freshness is Freshness.HISTORICAL_ONLY:
        evidence.append("Price freshness: historical only.")
        limitations.append("Price data is historical only.")
    elif assessment.freshness is Freshness.UNAVAILABLE:
        evidence.append("Price freshness: unavailable.")
        limitations.append("Price data is unavailable.")


def _rank(items: list[PortfolioRankingItem], *, limit: int | None) -> tuple[PortfolioRankingItem, ...]:
    ranked = sorted(items, key=lambda item: (-item.score, item.symbol))
    if limit is not None:
        ranked = ranked[:limit]
    return tuple(ranked)


def _explain(
    symbol: str,
    label: str,
    score: float,
    method: str,
    evidence: list[str],
    limitations: list[str],
) -> str:
    main_evidence = evidence[0] if evidence else "No dominant evidence is available."
    parts = [
        f"{symbol} ranks for {label} because {main_evidence}",
        f"Score {score:.2f} used {method}.",
    ]
    if limitations:
        parts.append("Limitations: " + "; ".join(_dedupe(limitations)) + ".")
    parts.append("This is an evidence ranking, not an instruction to trade.")
    return " ".join(parts)


def _pnl_source_label(source: str) -> str:
    normalized = source.strip().lower().replace("-", "_").replace(" ", "_")
    if normalized in {"broker", "broker_reported", "provider_reported", "provider"}:
        return "Broker-reported PnL"
    if normalized in {"estimated", "estimate", "quote_derived"}:
        return "Estimated PnL"
    return "PnL"


def _money(value: float) -> str:
    return f"{value:+.2f}"


def _pct(value: float) -> str:
    return f"{value:.1f}%"


def _pct_suffix(value: float | None) -> str:
    return "" if value is None else f" ({value:+.1f}%)"


def _dedupe(values: Iterable[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return tuple(result)

