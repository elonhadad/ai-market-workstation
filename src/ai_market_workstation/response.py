"""Response formatting utilities."""

from __future__ import annotations

from ai_market_workstation.confidence_wording import (
    compress_trader_limitations,
    format_read_quality,
    format_trader_confidence_limits,
    trader_provider_label,
)
from ai_market_workstation.market_session import format_israel_time
from ai_market_workstation.models import (
    AnalysisResult,
    Freshness,
    PortfolioComparisonResult,
    PortfolioPositionChangeStatus,
    PortfolioAnalysisResult,
    PortfolioPositionAssessment,
    PortfolioQuestionKind,
    PortfolioRankingItem,
)
from ai_market_workstation.safety import assert_safe_response


_ANALYSIS_SECTION_TITLES = {
    "Quote/candle consistency": "Price/candle check",
    "News intelligence": "News",
    "Narrative intelligence": "Narrative",
    "Explainability": "Why this read may be wrong",
    "Risk notes": "Risk context",
}


def format_analysis(result: AnalysisResult) -> str:
    assert_safe_response(result.sections)
    lines: list[str] = []
    for title, body in result.sections.items():
        lines.append(_ANALYSIS_SECTION_TITLES.get(title, title))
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


def format_portfolio_comparison(result: PortfolioComparisonResult, *, verbose: bool = False) -> str:
    sections = _portfolio_comparison_sections(result, verbose=verbose)
    assert_safe_response(sections)
    lines: list[str] = []
    for title, body in sections.items():
        lines.append(title)
        lines.append(body)
        lines.append("")
    return "\n".join(lines).rstrip()


def freshness_label(freshness: Freshness) -> str:
    return freshness.value.replace("_", " ")


def _portfolio_comparison_sections(result: PortfolioComparisonResult, *, verbose: bool) -> dict[str, str]:
    return {
        "Comparison summary": _format_comparison_summary(result),
        "Baseline/current snapshots": _format_comparison_snapshots(result),
        "Portfolio health direction": _format_health_direction(result),
        "Biggest improvements": _format_position_changes(
            _improvements(result),
            empty="No stored broker PnL improvement is available from comparable snapshots.",
        ),
        "Biggest deteriorations": _format_position_changes(
            _deteriorations(result),
            empty="No stored broker PnL deterioration is available from comparable snapshots.",
        ),
        "Rank movement": _format_rank_movement(result),
        "Added/removed positions": _format_added_removed(result),
        "Quantity changes": _format_quantity_changes(result),
        "Data/compatibility limitations": _format_comparison_limitations(result, verbose=verbose),
        "Confidence": _format_comparison_confidence(result),
        "Advisory note": "Advisory portfolio history context; this is not an instruction.",
    }


def _format_comparison_summary(result: PortfolioComparisonResult) -> str:
    if not result.comparable:
        return result.summary or "Portfolio history comparison is unavailable."
    return (
        result.summary
        or (
            f"Compared stored portfolio snapshot {result.baseline_snapshot_id} "
            f"to {result.current_snapshot_id} using {result.comparison_interval}."
        )
    )


def _format_comparison_snapshots(result: PortfolioComparisonResult) -> str:
    return (
        f"Baseline snapshot: {_id_or_unavailable(result.baseline_snapshot_id)} "
        f"market date {_text_or_unavailable(result.baseline_market_date_et)}. "
        f"Current snapshot: {_id_or_unavailable(result.current_snapshot_id)} "
        f"market date {_text_or_unavailable(result.current_market_date_et)}. "
        f"Interval: {result.comparison_interval}. "
        f"Snapshots used: {result.snapshot_count_used}."
    )


def _format_health_direction(result: PortfolioComparisonResult) -> str:
    if not result.comparable:
        return "Unavailable because no comparable stored baseline was available."
    improvements = len(_improvements(result))
    deteriorations = len(_deteriorations(result))
    if improvements and deteriorations:
        direction = "mixed"
    elif improvements:
        direction = "stronger"
    elif deteriorations:
        direction = "weaker"
    else:
        direction = "unchanged or unavailable"
    return f"{direction}. Based only on comparable stored broker PnL changes."


def _format_position_changes(changes, *, empty: str) -> str:
    if not changes:
        return empty
    lines = []
    for change in changes[:5]:
        parts = [
            change.canonical_symbol,
            f"broker PnL change {_money_or_unavailable(change.broker_pnl_change)}",
            f"market value change {_money_or_unavailable(change.market_value_change)}",
        ]
        if change.broker_pnl_pct_change is not None:
            parts.append(f"broker PnL pct change {change.broker_pnl_pct_change:+.2f}%")
        if change.limitations:
            parts.append("limitations: " + _join_clean(change.limitations))
        lines.append("- " + "; ".join(parts) + ".")
    return "\n".join(lines)


def _format_rank_movement(result: PortfolioComparisonResult) -> str:
    if not result.ranking_changes:
        return "Rank movement is unavailable because no stored named ranks were compared."
    lines = []
    for change in result.ranking_changes:
        label = change.ranking_name.value.replace("_", " ")
        if not change.movement_available:
            limitations = _join_clean(change.limitations) if change.limitations else "not comparable"
            lines.append(f"- {label}: unavailable ({limitations}).")
            continue
        if change.changed_holder:
            lines.append(
                f"- {label}: top symbol changed from "
                f"{_text_or_unavailable(change.baseline_symbol)} to {_text_or_unavailable(change.current_symbol)}."
            )
        else:
            lines.append(
                f"- {label}: top symbol unchanged at {_text_or_unavailable(change.current_symbol)}."
            )
    return "\n".join(lines)


def _format_added_removed(result: PortfolioComparisonResult) -> str:
    added = [
        change.canonical_symbol
        for change in result.position_changes
        if change.status is PortfolioPositionChangeStatus.ADDED
    ]
    removed = [
        change.canonical_symbol
        for change in result.position_changes
        if change.status is PortfolioPositionChangeStatus.REMOVED
    ]
    if not added and not removed:
        return "No added or removed positions were found in the compared stored snapshots."
    parts = []
    if added:
        parts.append("Added: " + ", ".join(added) + ".")
    if removed:
        parts.append("Removed: " + ", ".join(removed) + ".")
    return " ".join(parts)


def _format_quantity_changes(result: PortfolioComparisonResult) -> str:
    changed = [change for change in result.position_changes if change.quantity_changed]
    if not changed:
        return "No quantity changes were found in comparable stored positions."
    lines = []
    for change in changed:
        lines.append(
            f"- {change.canonical_symbol}: quantity changed from "
            f"{_number_or_unavailable(change.baseline_quantity)} to "
            f"{_number_or_unavailable(change.current_quantity)}. "
            "PnL and market-value movement may include position-size effects."
        )
    return "\n".join(lines)


def _format_comparison_limitations(result: PortfolioComparisonResult, *, verbose: bool) -> str:
    limitations = list(result.limitations)
    if result.confidence:
        limitations.extend(result.confidence.limitations)
    for change in result.position_changes:
        limitations.extend(change.limitations)
    for change in result.ranking_changes:
        limitations.extend(change.limitations)
    limitations = list(_dedupe_strings(limitations))
    if not limitations:
        base = "No compatibility limitations were reported by the comparison engine."
    else:
        base = _join_clean(tuple(limitations)) + "."
    if verbose and result.confidence and result.confidence.caps_applied:
        cap_text = format_trader_confidence_limits(result.confidence.caps_applied)
        if cap_text:
            base += " " + cap_text
    return base


def _format_comparison_confidence(result: PortfolioComparisonResult) -> str:
    if result.confidence is None:
        return "Unavailable."
    parts = [f"{result.confidence.score}% - {result.confidence.band}."]
    if result.confidence.caps_applied:
        parts.append(format_trader_confidence_limits(result.confidence.caps_applied))
    return " ".join(parts)


def _improvements(result: PortfolioComparisonResult):
    return tuple(
        sorted(
            (
                change
                for change in result.position_changes
                if change.broker_pnl_change is not None and change.broker_pnl_change > 0
            ),
            key=lambda change: change.broker_pnl_change or 0,
            reverse=True,
        )
    )


def _deteriorations(result: PortfolioComparisonResult):
    return tuple(
        sorted(
            (
                change
                for change in result.position_changes
                if change.broker_pnl_change is not None and change.broker_pnl_change < 0
            ),
            key=lambda change: change.broker_pnl_change or 0,
        )
    )


def _id_or_unavailable(value: int | None) -> str:
    return "unavailable" if value is None else str(value)


def _text_or_unavailable(value: str | None) -> str:
    return value or "unavailable"


def _portfolio_format_sections(result: PortfolioAnalysisResult) -> dict[str, str]:
    if result.request.kind in {
        PortfolioQuestionKind.PREMARKET,
        PortfolioQuestionKind.AFTER_HOURS,
        PortfolioQuestionKind.EXTENDED_HOURS,
    }:
        return _portfolio_session_format_sections(result)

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


def _portfolio_session_format_sections(result: PortfolioAnalysisResult) -> dict[str, str]:
    advisory_note = "Advisory-only current-session context; this is not an instruction to trade."
    if result.request.kind is PortfolioQuestionKind.PREMARKET:
        advisory_note += (
            " Premarket movement is measured against data-source prior-session comparison closes, "
            "which are not guaranteed to be literal raw final RTH trades."
        )
    return {
        "Portfolio session summary": _format_portfolio_session_summary(result),
        "Detected session activity": _format_detected_session_activity(result),
        "Abnormal extended-hours flags": _format_abnormal_session_flags(result),
        "Per-position session table": _format_portfolio_session_table(result),
        "Session notes": _format_portfolio_session_notes(result),
        "Data quality and limitations": _format_portfolio_limitations(result),
        "Confidence": _format_portfolio_confidence(result),
        "Advisory note": advisory_note,
    }


def _format_portfolio_session_summary(result: PortfolioAnalysisResult) -> str:
    summary = result.session_summary
    if summary is None:
        return "Portfolio session intelligence is unavailable from the current portfolio analysis result."

    session_label = _session_label(summary.requested_session)
    if summary.summaries_available == 0:
        return (
            f"No existing symbol extended-hours summaries were available for {session_label} review "
            f"across {summary.holdings_total} held positions."
        )

    if result.request.kind is PortfolioQuestionKind.PREMARKET:
        movement_count = summary.weighted_positions_count
        market_date = summary.requested_market_date_et or "the current ET market date"
        if summary.session_started is False:
            parts = [
                f"Premarket has not begun for {market_date}; no current-date "
                "movement is available."
            ]
            if summary.latest_observed_market_date_et is not None:
                parts.append(
                    "The newest available premarket observations are from "
                    f"{summary.latest_observed_market_date_et}."
                )
            if summary.limitations:
                parts.append("Limitations: " + _join_clean(summary.limitations) + ".")
            return " ".join(parts)
        if movement_count == 0:
            parts = [
                f"Current premarket movement is unavailable for {market_date} "
                f"across {summary.holdings_total} held positions."
            ]
            if summary.latest_observed_market_date_et is not None:
                parts.append(
                    "The newest available premarket observations are from "
                    f"{summary.latest_observed_market_date_et}."
                )
            if summary.limitations:
                parts.append("Limitations: " + _join_clean(summary.limitations) + ".")
            return " ".join(parts)
        parts = [
            f"Premarket movement for {market_date} versus a prior-session "
            "comparison close is available for "
            f"{movement_count}/{summary.holdings_total} held positions."
        ]
        if summary.biggest_premarket_gainer is None:
            parts.append(
                "No covered holding is positive premarket versus its prior-session comparison close."
            )
        else:
            parts.append(
                f"Biggest covered gainer: {summary.biggest_premarket_gainer.symbol} "
                f"{_pct_or_unavailable(summary.biggest_premarket_gainer.premarket_change_pct)}."
            )
        if summary.biggest_premarket_loser is None:
            parts.append(
                "No covered holding is negative premarket versus its prior-session comparison close."
            )
        else:
            parts.append(
                f"Biggest covered loser: {summary.biggest_premarket_loser.symbol} "
                f"{_pct_or_unavailable(summary.biggest_premarket_loser.premarket_change_pct)}."
            )
        move_label = (
            "Portfolio premarket move"
            if movement_count == summary.holdings_total
            else "Covered portfolio premarket move"
        )
        if summary.weighted_premarket_move_pct is None:
            parts.append(f"{move_label} vs prior-session comparison close: unavailable.")
        else:
            coverage = ""
            if summary.weighted_market_value_coverage_pct is not None:
                coverage = (
                    f" ({summary.weighted_market_value_coverage_pct:.0f}% of available broker market value)"
                )
            parts.append(
                f"{move_label} vs prior-session comparison close: "
                f"{_pct_or_unavailable(summary.weighted_premarket_move_pct)} across "
                f"{movement_count}/{summary.holdings_total} holdings{coverage}."
            )
        if summary.limitations:
            parts.append("Movement limitations: " + _join_clean(summary.limitations) + ".")
        return " ".join(parts)

    text = (
        f"{session_label.capitalize()} activity was detected for "
        f"{len(summary.activity_symbols)}/{summary.holdings_total} held positions. "
        f"Existing extended-hours summaries were available for "
        f"{summary.summaries_available}/{summary.holdings_total} holdings. "
        "This report surfaces existing detection, overnight levels, gap fields, and abnormal-move flags only."
    )
    if summary.limitations:
        text += " Missing summaries: " + _join_clean(summary.limitations) + "."
    return text


def _format_detected_session_activity(result: PortfolioAnalysisResult) -> str:
    summary = result.session_summary
    if summary is None:
        return "Unavailable."
    if not summary.activity_symbols:
        return f"No holdings have detected {_session_label(summary.requested_session)} activity."
    return (
        f"Holdings with detected {_session_label(summary.requested_session)} activity: "
        + ", ".join(summary.activity_symbols)
        + "."
    )


def _format_abnormal_session_flags(result: PortfolioAnalysisResult) -> str:
    summary = result.session_summary
    if summary is None:
        return "Unavailable."
    if not summary.abnormal_symbols:
        return "No holding is marked abnormal_move by the existing symbol analysis."
    return "Holdings marked abnormal_move: " + ", ".join(summary.abnormal_symbols) + "."


def _format_portfolio_session_table(result: PortfolioAnalysisResult) -> str:
    summary = result.session_summary
    if summary is None or not summary.items:
        return "No per-position extended-hours summaries are available."

    if result.request.kind is PortfolioQuestionKind.PREMARKET:
        lines = [
            (
                "Symbol | Prior-session comparison close | Premarket price | "
                "Premarket change vs prior-session comparison close | Premarket as of | "
                "Baseline source/semantics | Premarket range | abnormal_move"
            )
        ]
        for item in summary.items:
            current_date_valid = item.session_date_valid is not False
            lines.append(
                " | ".join(
                    (
                        item.symbol,
                        _price_or_unavailable(
                            item.prior_session_comparison_close
                            if current_date_valid
                            else None
                        ),
                        _price_or_unavailable(
                            item.premarket_price if current_date_valid else None
                        ),
                        _pct_or_unavailable(
                            item.premarket_change_pct if current_date_valid else None
                        ),
                        (
                            format_israel_time(item.premarket_price_timestamp)
                            if item.premarket_price_timestamp
                            else "unavailable"
                        ),
                        _comparison_close_provenance(item),
                        (
                            f"{_price_or_unavailable(item.overnight_support if current_date_valid else None)}/"
                            f"{_price_or_unavailable(item.overnight_resistance if current_date_valid else None)}"
                        ),
                        _yes_no(item.abnormal_move) if current_date_valid else "unavailable",
                    )
                )
            )
        return "\n".join(lines)

    lines = [
        (
            "Symbol | Premarket | After-hours | Regular | Overnight gap | "
            "Overnight support/resistance | abnormal_move"
        )
    ]
    for item in summary.items:
        lines.append(
            " | ".join(
                (
                    item.symbol,
                    _yes_no(item.premarket_detected),
                    _yes_no(item.after_hours_detected),
                    _yes_no(item.regular_detected),
                    _pct_or_unavailable(item.overnight_gap_pct),
                    (
                        f"{_price_or_unavailable(item.overnight_support)}/"
                        f"{_price_or_unavailable(item.overnight_resistance)}"
                    ),
                    _yes_no(item.abnormal_move),
                )
            )
        )
    return "\n".join(lines)


def _format_portfolio_session_notes(result: PortfolioAnalysisResult) -> str:
    summary = result.session_summary
    if summary is None or not summary.items:
        return "No session notes are available."
    return "\n".join(
        (
            f"- {item.symbol}: {item.note}"
            if item.session_date_valid is not False
            else f"- {item.symbol}: {item.session_validation_reason}"
        )
        for item in summary.items
    )


def _session_label(value: str) -> str:
    if value == PortfolioQuestionKind.AFTER_HOURS.value:
        return "after-hours"
    if value == PortfolioQuestionKind.PREMARKET.value:
        return "premarket"
    return "extended-hours"


def _yes_no(value: bool) -> str:
    return "yes" if value else "no"


def _pct_or_unavailable(value: float | None) -> str:
    return "unavailable" if value is None else f"{value:+.2f}%"


def _price_or_unavailable(value: float | None) -> str:
    return "unavailable" if value is None else f"{value:.2f}"


def _comparison_close_provenance(item) -> str:
    source = item.prior_session_comparison_close_source
    semantics = item.prior_session_comparison_close_semantics
    if source is None or semantics is None:
        return "unavailable"
    mode = ""
    if source.actual_market_data_type is not None:
        mode = f", actual mode {_market_data_type_label(source.actual_market_data_type)}"
    return f"{source.source}{mode}; {semantics}"


def _market_data_type_label(value: int) -> str:
    return {
        1: "live",
        2: "frozen",
        3: "delayed",
        4: "delayed frozen",
    }.get(value, str(value))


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
        parts.append("Risk lenses disagree, so this read does not force one single portfolio-risk winner.")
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
        f"Portfolio data source: {trader_provider_label(result.positions_provider)}.",
        f"Portfolio freshness: {freshness_label(result.positions_freshness)}.",
    ]
    if result.positions_timestamp:
        parts.append(f"Portfolio timestamp: {result.positions_timestamp}.")

    limitations = list(result.limitations)
    for assessment in result.assessments:
        limitations.extend(assessment.limitations)
        limitations.extend(flag.replace("_", " ") for flag in assessment.data_quality_flags)

    if limitations:
        parts.append(
            "Limitations: "
            + _join_clean(compress_trader_limitations(_dedupe_strings(limitations)))
            + "."
        )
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
        parts.append(format_trader_confidence_limits(confidence.caps_applied))
    if confidence.penalties_applied:
        penalty_summary = compress_trader_limitations(confidence.penalties_applied)
        if penalty_summary:
            parts.append("Other pressure on confidence: " + "; ".join(penalty_summary) + ".")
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
