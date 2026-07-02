"""User-facing PI-3 report formatters.

These functions format existing structured PI-3 outputs only. They do not
select windows, compute engines, load storage, call providers, or capture
snapshots.
"""

from __future__ import annotations

from collections.abc import Iterable

from ai_market_workstation.confidence_wording import (
    compress_trader_limitations,
    format_read_quality,
)
from ai_market_workstation.models import (
    PortfolioChangeExplanationDirection,
    PortfolioChangeExplanationResult,
    PortfolioChangeMetricEvidence,
    PortfolioHealthMovement,
    PortfolioHealthMovementDirection,
    PortfolioHealthScore,
    PortfolioMetricTrend,
    PortfolioRankTrend,
    PortfolioRecurringRisk,
    PortfolioRecurringRiskResult,
    PortfolioRecurringRiskStatus,
    PortfolioReviewAssistantResult,
    PortfolioReviewQueueItem,
    PortfolioSnapshot,
    PortfolioTrendDirection,
    PortfolioTrendPoint,
    PortfolioTrendResult,
    PortfolioTrendWindowSelection,
    PortfolioWeeklySummaryResult,
)
from ai_market_workstation.safety import assert_safe_response

_RISK_REVIEW_NOTE = "Risk-review context only; not a recommendation."


def format_pi3_health_report(
    health: PortfolioHealthScore,
    *,
    movement: PortfolioHealthMovement | None = None,
    snapshot: PortfolioSnapshot | None = None,
) -> str:
    sections = {
        "Portfolio health report": (
            f"Health score {health.final_score:.2f}; band {health.band}; "
            f"score version {health.score_version}."
        ),
        "Snapshot context": _health_snapshot_context(health, snapshot),
        "Current-state risks": _health_current_state(health),
        "Stored-history trends": _health_movement_text(movement),
        "Coverage-driven changes": _health_coverage_text(health, movement),
        "Market/technical changes": _health_market_technical_text(health, movement),
        "Component scores": _health_components(health),
        "Confidence": _health_confidence(health, movement),
        "Limitations": _limitations((*health.limitations, *((movement.limitations if movement else ())))),
        "Risk-review note": _RISK_REVIEW_NOTE,
    }
    return _render_sections(sections)


def format_pi3_trend_report(result: PortfolioTrendResult) -> str:
    material_trends = tuple(trend for trend in result.metric_trends if trend.material and not trend.coverage_driven)
    coverage_trends = tuple(
        trend
        for trend in (*result.metric_trends, *((result.health_trend,) if result.health_trend else ()))
        if trend.coverage_driven or trend.direction is PortfolioTrendDirection.COVERAGE_DRIVEN
    )
    no_material = tuple(trend for trend in result.metric_trends if trend.delta_available and not trend.material)
    sections = {
        "Portfolio trend report": _trend_summary(result),
        "Snapshot context": _window_snapshot_context(result.window, result.independent_snapshot_ids),
        "Current-state risks": "Current-state risks are not inferred from the trend report alone.",
        "Stored-history trends": _metric_trend_lines(material_trends, empty=_trend_unavailable_or_empty(result)),
        "Coverage-driven changes": _coverage_trend_lines(coverage_trends),
        "Market/technical changes": _metric_trend_lines(material_trends, empty="No material market/technical trend passed thresholds."),
        "Rank movement": _rank_trend_lines(result.rank_trends),
        "No-material-change outcomes": _no_material_trend_lines(no_material),
        "Confidence": _confidence(result.confidence_caps, _confidence_from_window(result.window)),
        "Limitations": _limitations(result.limitations),
        "Risk-review note": _RISK_REVIEW_NOTE,
    }
    return _render_sections(sections)


def format_pi3_recurring_risk_report(result: PortfolioRecurringRiskResult) -> str:
    active = tuple(risk for risk in result.risks if risk.active)
    data_quality = tuple(risk for risk in active if risk.data_quality_driven)
    market_risks = tuple(risk for risk in active if not risk.data_quality_driven)
    sections = {
        "Recurring risk report": _recurring_summary(result),
        "Snapshot context": _window_snapshot_context(result.window, result.independent_snapshot_ids),
        "Current-state risks": _recurring_risk_lines(active, empty="No active recurring risks passed severity gates."),
        "Stored-history trends": _recurring_risk_lines(market_risks, empty=_recurrence_unavailable_or_empty(result)),
        "Coverage-driven changes": _recurring_risk_lines(data_quality, empty="No active data-quality recurrence passed severity gates."),
        "Market/technical changes": _recurring_risk_lines(market_risks, empty="No active market/technical recurrence passed severity gates."),
        "Confidence": _confidence(result.confidence_caps, result.confidence),
        "Limitations": _limitations(result.limitations),
        "Risk-review note": _RISK_REVIEW_NOTE,
    }
    return _render_sections(sections)


def format_pi3_change_explanation_report(result: PortfolioChangeExplanationResult) -> str:
    market_metrics = tuple(metric for metric in result.material_metrics if not metric.coverage_driven)
    coverage_metrics = tuple(metric for metric in result.material_metrics if metric.coverage_driven)
    sections = {
        "Change explanation report": _change_summary(result),
        "Snapshot context": _window_snapshot_context(result.window, result.independent_snapshot_ids),
        "Current-state risks": "Current-state risks are not inferred from a change explanation alone.",
        "Stored-history trends": _change_stored_history(result),
        "Coverage-driven changes": _metric_evidence_lines(
            coverage_metrics,
            empty="No material coverage-driven change was detected.",
        ),
        "Market/technical changes": _metric_evidence_lines(
            market_metrics,
            empty="No material market/technical change was detected.",
        ),
        "Rank context": _tuple_or_none(
            (
                *(_prefix_each("confirmed by ", result.rank_confirmations)),
                *(_prefix_each("conflicted by ", result.rank_conflicts)),
            )
        ),
        "Recurring-risk context": _tuple_or_none(
            (
                *(_prefix_each("confirmed by ", result.recurring_risk_confirmations)),
                *(_prefix_each("conflicted by ", result.recurring_risk_conflicts)),
            )
        ),
        "No-material-change outcomes": _change_no_material_text(result),
        "Confidence": _confidence(result.confidence_caps, result.confidence),
        "Limitations": _limitations(result.limitations),
        "Risk-review note": _RISK_REVIEW_NOTE,
    }
    return _render_sections(sections)


def format_pi3_weekly_summary_report(result: PortfolioWeeklySummaryResult) -> str:
    coverage_changes = tuple(
        explanation
        for explanation in result.change_explanations
        if explanation.direction is PortfolioChangeExplanationDirection.COVERAGE_DRIVEN
    )
    sections = {
        "Weekly portfolio summary": (
            f"{result.week_label}; mode {result.summary_mode.value}; "
            f"stored snapshot count {len(result.snapshot_ids)}; independent count {len(result.independent_snapshot_ids)}."
        ),
        "Week covered": _week_covered(result),
        "Snapshot context": _window_snapshot_context(result.window, result.independent_snapshot_ids),
        "Current-state risks": _review_queue_lines(result.review_queue, current_only=True),
        "Stored-history trends": _weekly_trend_text(result),
        "Coverage-driven changes": _explanation_lines(
            coverage_changes,
            empty="No material coverage-driven weekly change was detected.",
        ),
        "Market/technical changes": _weekly_market_technical_text(result),
        "No-material-change outcomes": _weekly_no_material_text(result),
        "Review queue": _review_queue_lines(result.review_queue),
        "Confidence": _confidence(result.confidence_caps, result.confidence),
        "Limitations": _limitations(result.limitations),
        "Risk-review note": _RISK_REVIEW_NOTE,
    }
    return _render_sections(sections)


def format_pi3_review_assistant_report(result: PortfolioReviewAssistantResult) -> str:
    sections = {
        "Portfolio review assistant": (
            f"Workflow {result.workflow.value}; scope {result.review_scope}; "
            f"risk-review priority basis {result.queue_priority_basis}."
        ),
        "Review scope": _review_scope(result),
        "Snapshot context": _review_snapshot_context(result),
        "Current-state risks": _review_queue_lines(result.review_queue, current_only=True),
        "Stored-history trends": _review_history_text(result),
        "Coverage-driven changes": _review_coverage_text(result),
        "Market/technical changes": _review_market_technical_text(result),
        "Review queue": _review_queue_lines(result.review_queue),
        "Confidence": _confidence(result.confidence_caps, result.confidence),
        "Limitations": _limitations(result.limitations),
        "Risk-review note": _RISK_REVIEW_NOTE,
    }
    return _render_sections(sections)


def _render_sections(sections: dict[str, str]) -> str:
    assert_safe_response(sections)
    lines: list[str] = []
    for title, body in sections.items():
        lines.append(title)
        lines.append(body.strip() or "Unavailable.")
        lines.append("")
    return "\n".join(lines).rstrip()


def _health_snapshot_context(health: PortfolioHealthScore, snapshot: PortfolioSnapshot | None) -> str:
    if snapshot is None:
        return (
            f"Snapshot {_snapshot_id(health.snapshot_id)}; market date unavailable; "
            "Israel time unavailable. Snapshot count: 1."
        )
    return (
        f"Snapshot {_snapshot_id(snapshot.snapshot_id)}; market date {snapshot.market_date_et}; "
        f"Israel time {snapshot.captured_at_israel}. Snapshot count: 1."
    )


def _health_current_state(health: PortfolioHealthScore) -> str:
    weakest = tuple(
        sorted(
            (component for component in health.components if component.effective_score is not None),
            key=lambda component: component.effective_score or 0.0,
        )[:3]
    )
    if not weakest:
        return "No current-state health component detail is available."
    return "\n".join(
        f"- {component.label}: score {_number(component.effective_score)}; category {component.category}."
        for component in weakest
    )


def _health_movement_text(movement: PortfolioHealthMovement | None) -> str:
    if movement is None:
        return "No stored-history health movement object was supplied."
    if not movement.movement_available:
        return f"Health movement unavailable: {_join(movement.limitations or movement.blocking_reasons)}."
    return (
        f"Health movement {movement.direction.value}; raw delta {_number(movement.raw_delta)}; "
        f"material {movement.material}; coverage-driven {movement.coverage_driven}."
    )


def _health_coverage_text(health: PortfolioHealthScore, movement: PortfolioHealthMovement | None) -> str:
    parts = [
        f"Coverage {health.coverage_pct:.2f}% from {health.available_field_count}/{health.total_field_count} fields."
    ]
    if movement and movement.direction is PortfolioHealthMovementDirection.COVERAGE_DRIVEN:
        parts.append("Health movement is coverage-driven, not market/technical movement.")
    return " ".join(parts)


def _health_market_technical_text(health: PortfolioHealthScore, movement: PortfolioHealthMovement | None) -> str:
    components = tuple(component for component in health.components if component.category in {"market", "technical", "risk"})
    lines = [
        f"- {component.label}: score {_number(component.effective_score)}; available {component.available}."
        for component in components
    ]
    if movement and movement.coverage_driven:
        lines.append("Movement is coverage-driven, so market/technical strength is not inferred.")
    return "\n".join(lines) if lines else "No market/technical health components were available."


def _health_components(health: PortfolioHealthScore) -> str:
    if not health.components:
        return "No component scores were supplied."
    return "\n".join(
        f"- {component.name}: score {_number(component.effective_score)}; weight {_number(component.weight)}; "
        f"coverage-driven {component.coverage_driven}."
        for component in health.components
    )


def _health_confidence(health: PortfolioHealthScore, movement: PortfolioHealthMovement | None) -> str:
    caps = [*health.confidence_caps]
    if movement:
        caps.extend(movement.confidence_caps)
    return _confidence(tuple(caps), None)


def _trend_summary(result: PortfolioTrendResult) -> str:
    if not result.result_available:
        return (
            "Trend unavailable. "
            f"Stored snapshot count {len(result.snapshot_ids)}; independent count {result.independent_snapshot_count}."
        )
    if not result.trend_available:
        return (
            "Delta-only or insufficient trend context. "
            f"Stored snapshot count {len(result.snapshot_ids)}; independent count {result.independent_snapshot_count}."
        )
    return (
        f"Stored-history trend report. Stored snapshot count {len(result.snapshot_ids)}; "
        f"independent count {result.independent_snapshot_count}."
    )


def _trend_unavailable_or_empty(result: PortfolioTrendResult) -> str:
    if not result.result_available:
        return "Trend unavailable because comparable independent history is insufficient."
    if not result.trend_available:
        return "Trend language unavailable; selected evidence supports only lower-confidence delta context."
    return "No material stored-history trend passed thresholds."


def _metric_trend_lines(trends: Iterable[PortfolioMetricTrend], *, empty: str) -> str:
    trends = tuple(trends)
    if not trends:
        return empty
    return "\n".join(
        f"- {trend.subject} {trend.metric_name}: {trend.direction.value}; delta {_number(trend.delta)}; "
        f"threshold {_number(trend.threshold)}; snapshots {_point_snapshot_ids(trend.points)}."
        for trend in trends[:8]
    )


def _coverage_trend_lines(trends: Iterable[PortfolioMetricTrend]) -> str:
    trends = tuple(trends)
    if not trends:
        return "No material coverage-driven change was detected."
    return (
        _metric_trend_lines(trends, empty="")
        + "\nCoverage-driven means not market/technical movement by itself."
    )


def _rank_trend_lines(ranks: Iterable[PortfolioRankTrend]) -> str:
    material = tuple(rank for rank in ranks if rank.material or rank.rank_churn)
    if not material:
        return "No material named-rank movement passed thresholds."
    return "\n".join(
        f"- {rank.ranking_name.value}: {rank.direction.value}; baseline {_text(rank.baseline_symbol)}; "
        f"current {_text(rank.current_symbol)}; snapshots {_rank_snapshot_ids(rank)}."
        for rank in material[:8]
    )


def _no_material_trend_lines(trends: Iterable[PortfolioMetricTrend]) -> str:
    trends = tuple(trends)
    if not trends:
        return "No no-material-change metric outcomes were supplied."
    return "\n".join(
        f"- {trend.subject} {trend.metric_name}: no material change; delta {_number(trend.delta)}; "
        f"threshold {_number(trend.threshold)}."
        for trend in trends[:8]
    )


def _recurring_summary(result: PortfolioRecurringRiskResult) -> str:
    if not result.result_available:
        return (
            "Recurrence unavailable. "
            f"Stored snapshot count {len(result.snapshot_ids)}; independent count {result.independent_snapshot_count}."
        )
    return (
        f"Recurring-risk report. Stored snapshot count {len(result.snapshot_ids)}; "
        f"independent count {result.independent_snapshot_count}."
    )


def _recurrence_unavailable_or_empty(result: PortfolioRecurringRiskResult) -> str:
    if not result.recurrence_available:
        return "Recurrence unavailable because fewer than two comparable independent snapshots were available."
    return "No active market/technical recurrence passed severity gates."


def _recurring_risk_lines(risks: Iterable[PortfolioRecurringRisk], *, empty: str) -> str:
    risks = tuple(risks)
    if not risks:
        return empty
    return "\n".join(
        f"- {risk.symbol} {risk.lens}: {risk.status.value}; active {risk.active}; "
        f"observed snapshots {_ids(risk.observed_snapshot_ids)}; confidence {risk.confidence}%."
        for risk in risks[:8]
    )


def _change_summary(result: PortfolioChangeExplanationResult) -> str:
    if not result.explanation_available:
        return (
            f"Change explanation unavailable for {result.subject}. "
            f"Stored snapshot count {len(result.snapshot_ids)}; independent count {len(result.independent_snapshot_ids)}."
        )
    return (
        f"{result.subject}: {result.direction.value}; scope {result.explanation_scope.value}; "
        f"stored snapshot count {len(result.snapshot_ids)}; independent count {len(result.independent_snapshot_ids)}."
    )


def _change_stored_history(result: PortfolioChangeExplanationResult) -> str:
    if not result.explanation_available:
        return "Change explanation unavailable from stored comparable snapshots."
    if result.direction is PortfolioChangeExplanationDirection.NO_MATERIAL_CHANGE:
        return "No material change was detected under configured thresholds."
    return (
        f"Stored-history explanation uses snapshots {_ids(result.independent_snapshot_ids)}; "
        f"material metric count {result.material_metric_count}."
    )


def _metric_evidence_lines(metrics: Iterable[PortfolioChangeMetricEvidence], *, empty: str) -> str:
    metrics = tuple(metrics)
    if not metrics:
        return empty
    return "\n".join(
        f"- {metric.subject} {metric.metric_name}: {metric.contribution}; delta {_number(metric.delta)}; "
        f"threshold {_number(metric.threshold)}; coverage-driven {metric.coverage_driven}."
        for metric in metrics
    )


def _change_no_material_text(result: PortfolioChangeExplanationResult) -> str:
    if result.direction is PortfolioChangeExplanationDirection.NO_MATERIAL_CHANGE:
        return "No material change was detected under configured thresholds."
    below = tuple(metric for metric in result.all_metric_evidence if not metric.material)
    if not below:
        return "No below-threshold metric evidence was supplied."
    return _metric_evidence_lines(below[:8], empty="")


def _week_covered(result: PortfolioWeeklySummaryResult) -> str:
    label = "week-to-date" if result.week_to_date else "completed week"
    return (
        f"{label}. Market dates: {_text(result.week_start_market_date_et)} to {_text(result.week_end_market_date_et)}. "
        f"Expected dates: {_tuple_text(result.expected_market_dates_et)}. "
        f"No-capture dates: {_tuple_text(result.no_capture_market_dates_et)}."
    )


def _weekly_trend_text(result: PortfolioWeeklySummaryResult) -> str:
    if result.weekly_trend_available:
        return f"Weekly trend allowed from {len(result.independent_snapshot_ids)} independent snapshots."
    if result.summary_mode.value == "current_status_only":
        return "One snapshot supports current weekly status only; trend unavailable."
    if result.low_confidence:
        return "Two snapshots support low-confidence start-to-end context only; trend unavailable."
    return "Weekly trend unavailable."


def _weekly_market_technical_text(result: PortfolioWeeklySummaryResult) -> str:
    lines = []
    if result.material_improvements:
        lines.append("Material improvements: " + ", ".join(item.subject for item in result.material_improvements) + ".")
    if result.material_deteriorations:
        lines.append("Material deteriorations: " + ", ".join(item.subject for item in result.material_deteriorations) + ".")
    if result.mixed_explanations:
        lines.append("Mixed market/technical evidence: " + ", ".join(item.subject for item in result.mixed_explanations) + ".")
    return " ".join(lines) if lines else "No material market/technical movers were detected."


def _weekly_no_material_text(result: PortfolioWeeklySummaryResult) -> str:
    if result.no_material_movers:
        return "No material movers. No material improvements or deteriorations were detected."
    if len(result.independent_snapshot_ids) < 2:
        return "No material-change outcome is available because fewer than two independent snapshots were available."
    if result.material_improvements or result.material_deteriorations or result.mixed_explanations:
        return "At least one material mover or mixed material signal was detected under configured thresholds."
    return "No material-change outcome is available from the selected weekly evidence."


def _explanation_lines(
    explanations: Iterable[PortfolioChangeExplanationResult],
    *,
    empty: str,
) -> str:
    explanations = tuple(explanations)
    if not explanations:
        return empty
    return "\n".join(
        f"- {item.subject}: {item.direction.value}; scope {item.explanation_scope.value}; "
        f"snapshots {_ids(item.independent_snapshot_ids)}."
        for item in explanations
    )


def _review_scope(result: PortfolioReviewAssistantResult) -> str:
    current = _snapshot_id(result.current_snapshot_id)
    baseline = _snapshot_id(result.baseline_review_snapshot_id)
    return (
        f"Scope {result.review_scope}; current snapshot {current}; baseline review snapshot {baseline}; "
        f"fresh snapshot suggested {result.fresh_snapshot_suggested}; capture attempted {result.snapshot_capture_attempted}."
    )


def _review_snapshot_context(result: PortfolioReviewAssistantResult) -> str:
    if result.trend_result is not None:
        return _window_snapshot_context(result.trend_result.window, result.trend_result.independent_snapshot_ids)
    if result.window is not None:
        return _window_snapshot_context(result.window, tuple(result.window.selected_snapshot_ids))
    if result.weekly_summary is not None:
        return _window_snapshot_context(result.weekly_summary.window, result.weekly_summary.independent_snapshot_ids)
    return (
        f"Current snapshot {_snapshot_id(result.current_snapshot_id)}; baseline review snapshot "
        f"{_snapshot_id(result.baseline_review_snapshot_id)}. Snapshot count: 0."
    )


def _review_history_text(result: PortfolioReviewAssistantResult) -> str:
    if result.trend_result is None or not result.trend_result.result_available:
        return "Stored-history trend context unavailable."
    return (
        f"Stored-history trend context uses {result.trend_result.independent_snapshot_count} "
        "independent snapshots."
    )


def _review_coverage_text(result: PortfolioReviewAssistantResult) -> str:
    coverage_items = tuple(
        item
        for item in result.review_queue
        if item.signal_kind.value == "data_quality" or item.trend_direction is PortfolioTrendDirection.COVERAGE_DRIVEN
    )
    return _review_queue_lines(coverage_items, empty="No coverage-driven review item was present.")


def _review_market_technical_text(result: PortfolioReviewAssistantResult) -> str:
    market_items = tuple(
        item
        for item in result.review_queue
        if item.signal_kind.value not in {"current_status", "data_quality"}
        and item.trend_direction is not PortfolioTrendDirection.COVERAGE_DRIVEN
    )
    return _review_queue_lines(market_items, empty="No market/technical review item was present.")


def _review_queue_lines(
    items: Iterable[PortfolioReviewQueueItem],
    *,
    current_only: bool = False,
    empty: str = "No review queue items were produced.",
) -> str:
    selected = tuple(
        item
        for item in items
        if not current_only or item.signal_kind.value == "current_status"
    )
    if not selected:
        return "No current-state risk-review items were produced." if current_only else empty
    return "\n".join(
        f"- risk-review priority {item.risk_review_priority}: {item.subject} ({item.review_reason}); "
        f"signal {item.signal_kind.value}; evidence snapshots {_ids(item.evidence_snapshot_ids)}; "
        f"current rank or metric {item.current_rank_or_metric}; trend {item.trend_direction.value}; "
        f"confidence {item.confidence}%; question: {item.suggested_review_question}"
        for item in selected[:8]
    )


def _window_snapshot_context(
    window: PortfolioTrendWindowSelection,
    independent_snapshot_ids: tuple[int | None, ...],
) -> str:
    start, end = _window_market_dates(window)
    lines = [
        f"Market dates: {_text(start)} to {_text(end)}. "
        f"Snapshot count: {len(window.selected_snapshot_ids)} selected; "
        f"{len(independent_snapshot_ids)} independent."
    ]
    for snapshot in window.snapshots:
        marker = "independent" if snapshot.snapshot_id in set(independent_snapshot_ids) else "excluded"
        lines.append(
            f"- snapshot {_snapshot_id(snapshot.snapshot_id)}; market date {snapshot.market_date_et}; "
            f"Israel time {snapshot.captured_at_israel}; {marker}."
        )
    if not window.snapshots:
        lines.append("- no stored snapshots selected.")
    return "\n".join(lines)


def _window_market_dates(window: PortfolioTrendWindowSelection) -> tuple[str | None, str | None]:
    if window.start_market_date_et or window.end_market_date_et:
        return window.start_market_date_et, window.end_market_date_et
    dates = tuple(snapshot.market_date_et for snapshot in window.snapshots)
    if not dates:
        return None, None
    return dates[0], dates[-1]


def _point_snapshot_ids(points: tuple[PortfolioTrendPoint, ...]) -> str:
    return _ids(tuple(point.snapshot_id for point in points))


def _rank_snapshot_ids(rank: PortfolioRankTrend) -> str:
    return _ids(tuple(point.snapshot_id for point in rank.points))


def _confidence(caps: tuple[str, ...], score: int | None) -> str:
    return format_read_quality(
        score,
        None,
        caps,
        context="Use this as a portfolio review read, not as a trading instruction.",
    )


def _confidence_from_window(window: PortfolioTrendWindowSelection) -> int | None:
    if not window.snapshots:
        return 0
    return min(snapshot.portfolio_confidence for snapshot in window.snapshots)


def _limitations(limitations: Iterable[str]) -> str:
    values = compress_trader_limitations(_dedupe_strings(tuple(item for item in limitations if item)))
    return _join(values) if values else "No limitations were reported."


def _tuple_or_none(values: Iterable[str]) -> str:
    values = tuple(item for item in values if item)
    return "\n".join(f"- {item}" for item in values) if values else "No confirming or conflicting context was reported."


def _prefix_each(prefix: str, values: Iterable[str]) -> tuple[str, ...]:
    return tuple(prefix + value for value in values)


def _join(values: Iterable[str]) -> str:
    values = tuple(values)
    return "; ".join(values) + "." if values else "Unavailable."


def _ids(values: Iterable[int | None]) -> str:
    ids = tuple(_snapshot_id(value) for value in values)
    return ", ".join(ids) if ids else "unavailable"


def _tuple_text(values: Iterable[str]) -> str:
    values = tuple(values)
    return ", ".join(values) if values else "none"


def _snapshot_id(value: int | None) -> str:
    return "unavailable" if value is None else str(value)


def _text(value: str | None) -> str:
    return value or "unavailable"


def _number(value: float | int | None) -> str:
    return "unavailable" if value is None else f"{float(value):.4f}"


def _dedupe_strings(values: Iterable[str]) -> tuple[str, ...]:
    seen = set()
    result = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return tuple(result)
