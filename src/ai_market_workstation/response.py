"""Response formatting utilities."""

from __future__ import annotations

from ai_market_workstation.models import (
    AnalysisResult,
    Freshness,
    PortfolioAnalysisResult,
    PortfolioPositionAssessment,
    PortfolioRankingItem,
)
from ai_market_workstation.safety import assert_safe_response


def format_analysis(result: AnalysisResult) -> str:
    assert_safe_response(result.sections)
    lines: list[str] = []
    for title, body in result.sections.items():
        lines.append(title)
        lines.append(body)
        lines.append("")
    return "\n".join(lines).rstrip()


def format_portfolio_analysis(result: PortfolioAnalysisResult) -> str:
    sections = _portfolio_format_sections(result)
    assert_safe_response(sections)
    lines: list[str] = []
    for title, body in sections.items():
        lines.append(title)
        lines.append(body)
        lines.append("")
    return "\n".join(lines).rstrip()


def freshness_label(freshness: Freshness) -> str:
    return freshness.value.replace("_", " ")


def _portfolio_format_sections(result: PortfolioAnalysisResult) -> dict[str, str]:
    return {
        "Portfolio summary": result.summary or _section_or_unavailable(result, "Portfolio summary"),
        "Biggest risk": _format_portfolio_risk_lenses(result),
        "Attention first": _format_portfolio_ranking_item(result.attention_first),
        "Strongest holding": _format_portfolio_ranking_item(result.strongest_current_read),
        "What changed / latest session context": (
            result.changed_latest_session
            or _section_or_unavailable(result, "What changed / latest session context")
        ),
        "Rankings": _format_portfolio_rankings(result),
        "Per-position table": _format_portfolio_positions_table(result.assessments),
        "Data quality and limitations": _format_portfolio_limitations(result),
        "Confidence": _format_portfolio_confidence(result),
        "Advisory note": _section_or_default(
            result,
            "Advisory note",
            "Advisory-only portfolio risk context; this is not an instruction to trade.",
        ),
    }


def _section_or_unavailable(result: PortfolioAnalysisResult, title: str) -> str:
    return _section_or_default(result, title, "Unavailable from the current portfolio analysis result.")


def _section_or_default(result: PortfolioAnalysisResult, title: str, default: str) -> str:
    body = result.sections.get(title, "").strip()
    return body or default


def _format_portfolio_ranking_item(item: PortfolioRankingItem | None) -> str:
    if item is None:
        return "Unavailable because the required portfolio evidence was not available."
    evidence = " ".join(item.evidence[:3]).strip()
    parts = [f"{item.symbol}: {item.label}, score {item.score:.2f}."]
    if evidence:
        parts.append(evidence)
    if item.limitations:
        parts.append("Limitations: " + _join_clean(item.limitations) + ".")
    parts.append("Evidence ranking only; this is not an instruction to trade.")
    return " ".join(parts)


def _format_portfolio_risk_lenses(result: PortfolioAnalysisResult) -> str:
    rankings = result.rankings
    if rankings is None:
        return _section_or_default(result, "Biggest risk", "No portfolio risk rankings are available.")

    damage = _first_positive(rankings.biggest_loss)
    negative = _first_positive(rankings.biggest_negative_contributor)
    attention = result.attention_first
    closest = _first_available(rankings.closest_to_support)
    weakest = _first_available(rankings.weakest_technical)
    exposure = _first_positive(rankings.largest_position)
    strongest = result.strongest_current_read
    positive = _first_positive(rankings.biggest_positive_contributor)

    lens_items = tuple(
        item
        for item in (damage, negative, attention, closest, weakest, exposure, strongest, positive)
        if item is not None
    )
    if not lens_items:
        return "No portfolio risk lens is available from the current inputs."

    symbols = {item.symbol for item in lens_items}
    parts: list[str] = []
    if len(symbols) > 1:
        parts.append("Risk lenses disagree, so PI-1 does not force one single portfolio-risk winner.")
    else:
        parts.append(f"Risk lenses currently point to {lens_items[0].symbol}.")

    if damage:
        parts.append(_lens_sentence("Biggest portfolio damage", damage))
    if negative:
        parts.append(_lens_sentence("Biggest negative contributor", negative))
    if attention:
        parts.append(_lens_sentence("Attention first", attention))
    if closest:
        parts.append(_lens_sentence("Closest to support", closest))
    if weakest:
        parts.append(_lens_sentence("Weakest technical", weakest))
    if exposure:
        parts.append(_lens_sentence("Largest exposure", exposure))
    if strongest:
        parts.append(_lens_sentence("Strongest technical", strongest))
    if positive:
        parts.append(_lens_sentence("Carrying portfolio / biggest positive contributor", positive))

    parts.append("These are different risk lenses, not a single trade instruction.")
    return " ".join(parts)


def _lens_sentence(label: str, item: PortfolioRankingItem) -> str:
    evidence = item.evidence[0].rstrip(".") if item.evidence else f"score {item.score:.2f}"
    return f"{label}: {item.symbol} ({evidence}; score {item.score:.2f})."


def _format_portfolio_rankings(result: PortfolioAnalysisResult) -> str:
    rankings = result.rankings
    if rankings is None:
        return _section_or_default(result, "Rankings", "No portfolio rankings are available.")

    rows = [
        _ranking_line("Biggest portfolio damage", _first_positive(rankings.biggest_loss)),
        _ranking_line("Largest exposure", _first_positive(rankings.largest_position)),
        _ranking_line("Closest to support", _first_available(rankings.closest_to_support)),
        _ranking_line("Weakest technical", _first_available(rankings.weakest_technical)),
        _ranking_line("Strongest technical", _first_available(rankings.strongest_technical)),
        _ranking_line("Carrying portfolio / biggest positive contributor", _first_positive(rankings.biggest_positive_contributor)),
        _ranking_line("Biggest negative contributor", _first_positive(rankings.biggest_negative_contributor)),
        _ranking_line("Highest data-quality risk", _first_positive(rankings.highest_data_quality_risk)),
        _ranking_line("Highest stale-data risk", _first_positive(rankings.stale_data_risk)),
    ]
    rendered = [row for row in rows if row]
    if not rendered:
        return "No portfolio rankings are available from the current inputs."
    rendered.append("Evidence rankings only; these are not instructions to trade.")
    return "\n".join(rendered)


def _ranking_line(label: str, item: PortfolioRankingItem | None) -> str:
    if item is None:
        return ""
    return f"- {label}: {item.symbol} ({item.score:.2f})"


def _first_positive(items: tuple[PortfolioRankingItem, ...]) -> PortfolioRankingItem | None:
    for item in items:
        if item.score > 0:
            return item
    return None


def _first_available(items: tuple[PortfolioRankingItem, ...]) -> PortfolioRankingItem | None:
    return items[0] if items else None


def _format_portfolio_positions_table(assessments: tuple[PortfolioPositionAssessment, ...]) -> str:
    if not assessments:
        return "No positions are available for table output."

    lines = [
        "Symbol | Qty | Market value | PnL | PnL label | Support distance | Technical | Freshness | Data quality"
    ]
    for assessment in assessments:
        lines.append(
            " | ".join(
                (
                    assessment.symbol,
                    _number_or_unavailable(assessment.quantity),
                    _money_or_unavailable(assessment.market_value),
                    _money_or_unavailable(assessment.pnl),
                    _portfolio_pnl_source_label(assessment.pnl_source),
                    _distance_or_unavailable(assessment.distance_to_support_pct),
                    _technical_or_unavailable(assessment),
                    freshness_label(assessment.freshness),
                    _flags_or_freshness(assessment),
                )
            )
        )
    return "\n".join(lines)


def _format_portfolio_limitations(result: PortfolioAnalysisResult) -> str:
    parts = [
        f"Portfolio provider: {result.positions_provider}.",
        f"Portfolio freshness: {freshness_label(result.positions_freshness)}.",
    ]
    if result.positions_timestamp:
        parts.append(f"Portfolio timestamp: {result.positions_timestamp}.")

    limitations = list(result.limitations)
    for assessment in result.assessments:
        limitations.extend(assessment.limitations)
        limitations.extend(flag.replace("_", " ") for flag in assessment.data_quality_flags)

    if limitations:
        parts.append("Limitations: " + _join_clean(_dedupe_strings(limitations)) + ".")
    else:
        parts.append("No major portfolio-level limitations were detected.")
    return " ".join(parts)


def _format_portfolio_confidence(result: PortfolioAnalysisResult) -> str:
    confidence = result.confidence
    parts = [
        f"{confidence.final_score}% - {confidence.band}.",
        confidence.reason,
        (
            f"Data {confidence.data}%, portfolio {confidence.portfolio}%, technical {confidence.technical}%, "
            f"freshness {confidence.freshness}%, coverage {confidence.coverage}%."
        ),
    ]
    if confidence.caps_applied:
        parts.append("Caps applied: " + ", ".join(confidence.caps_applied) + ".")
    if confidence.penalties_applied:
        parts.append("Penalties applied: " + ", ".join(confidence.penalties_applied) + ".")
    return " ".join(part for part in parts if part)


def _portfolio_pnl_source_label(source: str) -> str:
    normalized = source.strip().lower().replace("-", "_").replace(" ", "_")
    if normalized in {"broker", "broker_reported", "provider", "provider_reported"}:
        return "Broker-reported PnL"
    if normalized in {"estimated", "estimate", "quote_derived"}:
        return "Estimated PnL"
    if normalized in {"unavailable", "missing", "none", ""}:
        return "PnL unavailable"
    return "PnL unavailable"


def _number_or_unavailable(value: float | None) -> str:
    return "unavailable" if value is None else f"{value:.2f}"


def _money_or_unavailable(value: float | None) -> str:
    return "unavailable" if value is None else f"{value:+.2f}"


def _distance_or_unavailable(value: float | None) -> str:
    return "unavailable" if value is None else f"{value:+.1f}%"


def _technical_or_unavailable(assessment: PortfolioPositionAssessment) -> str:
    if assessment.technical_score is None:
        return "unavailable"
    trend = assessment.technical_trend or "unknown"
    return f"{trend} {assessment.technical_score}/100"


def _flags_or_freshness(assessment: PortfolioPositionAssessment) -> str:
    if assessment.data_quality_flags:
        return ", ".join(flag.replace("_", " ") for flag in assessment.data_quality_flags)
    return freshness_label(assessment.freshness)


def _dedupe_strings(values: list[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return tuple(result)


def _join_clean(values: tuple[str, ...]) -> str:
    return "; ".join(value.rstrip(".") for value in values)
