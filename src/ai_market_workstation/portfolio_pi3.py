"""PI-3 portfolio intelligence foundations.

Phase 1 defines request/result contracts, deterministic trend-window selection,
and compatibility validation. Phase 2 adds deterministic portfolio health
scoring and health movement classification. Phase 3 adds conservative stored
snapshot trend detection. Phase 4 adds recurring-risk detection. Phase 5 adds
stored-evidence change explanations. Phase 6 adds structured weekly summaries
and review queues. This module intentionally does not add CLI, MCP, routing, or
formatted responses.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Iterable

from ai_market_workstation.models import (
    Freshness,
    PortfolioChangeExplanationDirection,
    PortfolioChangeExplanationResult,
    PortfolioChangeExplanationScope,
    PortfolioChangeMetricEvidence,
    PortfolioHealthComponent,
    PortfolioHealthComponentDelta,
    PortfolioHealthMovement,
    PortfolioHealthMovementDirection,
    PortfolioHealthScore,
    PortfolioMetricTrend,
    PortfolioPI3CompatibilityValidation,
    PortfolioPI3Request,
    PortfolioPI3VersionMetadata,
    PortfolioRankTrend,
    PortfolioRankTrendPoint,
    PortfolioReviewAssistantResult,
    PortfolioReviewQueueItem,
    PortfolioReviewSignalKind,
    PortfolioReviewWorkflow,
    PortfolioRecurringRisk,
    PortfolioRecurringRiskResult,
    PortfolioRecurringRiskStatus,
    PortfolioSnapshot,
    PortfolioSnapshotPosition,
    PortfolioSnapshotRankName,
    PortfolioSnapshotRanking,
    PortfolioTrendDirection,
    PortfolioTrendPoint,
    PortfolioTrendResult,
    PortfolioTrendWindowPolicy,
    PortfolioTrendWindowRequest,
    PortfolioTrendWindowSelection,
    PortfolioWeeklySummaryMode,
    PortfolioWeeklySummaryResult,
    SnapshotKind,
)

PORTFOLIO_PI3_VERSION = "pi-3"
PORTFOLIO_TREND_WINDOW_POLICY_VERSION = "portfolio_trend_window_v1"
PORTFOLIO_PI3_COMPATIBILITY_MODEL_VERSION = "portfolio_pi3_compatibility_v1"
PORTFOLIO_MATERIALITY_MODEL_VERSION = "portfolio_materiality_v1"
PORTFOLIO_HEALTH_SCORE_VERSION = "portfolio_health_score_v1"

HEALTH_SCORE_MATERIALITY_THRESHOLD = 5.0
HEALTH_COMPONENT_MATERIALITY_THRESHOLD = 5.0
HEALTH_BAND_HYSTERESIS_MARGIN = 3.0
COVERAGE_PCT_MATERIALITY_THRESHOLD = 10.0
COVERAGE_FIELD_COUNT_MATERIALITY_THRESHOLD = 2
UNKNOWN_HEALTH_COMPONENT_SCORE = 50.0
NEAR_DUPLICATE_CAPTURE_MINUTES = 60
RANK_SCORE_MATERIALITY_THRESHOLD = 5.0
RANK_SCORE_CHURN_THRESHOLD = 3.0
RECURRENCE_PERSISTENCE_RATIO = 0.70
ATTENTION_RECURRENCE_THRESHOLD = 70.0
TECHNICAL_WEAKNESS_THRESHOLD = 40.0
SUPPORT_PRESSURE_THRESHOLD = 7.0
CONFIDENCE_WEAKNESS_THRESHOLD = 50
DATA_QUALITY_RECURRENCE_THRESHOLD = 50.0

_HEALTH_COMPONENT_WEIGHTS = {
    "pnl_contribution_quality": 15.0,
    "concentration_exposure_pressure": 15.0,
    "technical_structure": 20.0,
    "support_downside_pressure": 15.0,
    "recurring_trend_persistence": 15.0,
    "confidence_data_quality": 10.0,
    "diversification_correlation": 10.0,
}

_NON_COVERAGE_CATEGORIES = {"market", "technical", "exposure", "risk"}
_COVERAGE_CATEGORIES = {"coverage"}
_TRENDABLE_POSITION_METRICS = (
    "broker_pnl",
    "broker_pnl_pct",
    "market_value",
    "support_distance",
    "technical_score",
    "attention_score",
    "confidence_score",
    "data_quality_score",
)
_LOWER_IS_BETTER_METRICS = {"attention_score", "data_quality_score"}
_NEUTRAL_METRICS = {"market_value"}
_RANK_RECURRENCE_LENSES = {
    "attention_first": PortfolioSnapshotRankName.ATTENTION_FIRST,
    "biggest_damage": PortfolioSnapshotRankName.BIGGEST_DAMAGE,
    "closest_to_support": PortfolioSnapshotRankName.CLOSEST_TO_SUPPORT,
    "weakest_technical": PortfolioSnapshotRankName.WEAKEST_TECHNICAL,
    "largest_exposure": PortfolioSnapshotRankName.LARGEST_EXPOSURE,
}
_NON_RANK_RECURRENCE_LENSES = (
    "negative_pnl_drag",
    "support_pressure",
    "technical_weakness",
    "confidence_weakness",
    "data_quality_recurrence",
)
_EXPLANATION_COVERAGE_METRICS = {"confidence_score", "data_quality_score"}
_RISK_RANK_NAMES = {
    PortfolioSnapshotRankName.ATTENTION_FIRST,
    PortfolioSnapshotRankName.BIGGEST_DAMAGE,
    PortfolioSnapshotRankName.CLOSEST_TO_SUPPORT,
    PortfolioSnapshotRankName.WEAKEST_TECHNICAL,
    PortfolioSnapshotRankName.LARGEST_EXPOSURE,
}


class PortfolioPI3WindowSelectionError(ValueError):
    """Raised when a PI-3 trend window request is internally inconsistent."""


@dataclass(frozen=True)
class _IndependentSnapshotSelection:
    snapshots: tuple[PortfolioSnapshot, ...]
    excluded_duplicate_snapshot_ids: tuple[int | None, ...]
    excluded_near_duplicate_snapshot_ids: tuple[int | None, ...]
    limitations: tuple[str, ...]


@dataclass(frozen=True)
class _RecurringRiskObservation:
    present: bool
    rank_churn: bool = False
    evidence: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()


def default_pi3_version_metadata() -> PortfolioPI3VersionMetadata:
    return PortfolioPI3VersionMetadata(
        pi_version=PORTFOLIO_PI3_VERSION,
        trend_window_policy_version=PORTFOLIO_TREND_WINDOW_POLICY_VERSION,
        compatibility_model_version=PORTFOLIO_PI3_COMPATIBILITY_MODEL_VERSION,
        materiality_model_version=PORTFOLIO_MATERIALITY_MODEL_VERSION,
        health_score_version=PORTFOLIO_HEALTH_SCORE_VERSION,
    )


def classify_health_band(score: float) -> str:
    if score < 40.0:
        return "weak"
    if score < 60.0:
        return "pressured_or_mixed"
    if score < 75.0:
        return "stable"
    return "strong"


def score_portfolio_health(snapshot: PortfolioSnapshot) -> PortfolioHealthScore:
    """Compute a deterministic PI-3 portfolio health score for one snapshot."""

    positions = snapshot.positions
    components = (
        _pnl_component(snapshot),
        _concentration_component(snapshot),
        _technical_component(snapshot),
        _support_component(snapshot),
        _recurring_trend_component(),
        _confidence_data_component(snapshot),
        _diversification_component(snapshot),
    )
    available_components = tuple(
        component for component in components if component.available and component.score is not None
    )
    limitations = [limitation for component in components for limitation in component.limitations]
    confidence_caps = []
    if len(available_components) < len(components):
        confidence_caps.append("missing_health_inputs")
        limitations.append(
            "Unavailable health components use unknown-risk neutral contribution in the PI-3 Phase 2 score."
        )
    total_weight = sum(component.weight for component in components)
    if not available_components or total_weight <= 0:
        final_score = 0.0
        limitations.append("Portfolio health score unavailable because no health components were available.")
    else:
        final_score = sum(
            (
                component.effective_score
                if component.effective_score is not None
                else UNKNOWN_HEALTH_COMPONENT_SCORE
            )
            * component.weight
            for component in components
        )
        final_score = final_score / total_weight

    available_fields, total_fields = _coverage_counts(positions)
    coverage_pct = (available_fields / total_fields * 100.0) if total_fields else 0.0
    score_weight = total_weight if available_components else 0.0
    components_with_weighted = tuple(_with_weighted_score(component, score_weight) for component in components)
    return PortfolioHealthScore(
        snapshot_id=snapshot.snapshot_id,
        score_version=PORTFOLIO_HEALTH_SCORE_VERSION,
        final_score=round(_clamp(final_score), 4),
        band=classify_health_band(final_score),
        components=components_with_weighted,
        coverage_pct=round(coverage_pct, 4),
        available_field_count=available_fields,
        total_field_count=total_fields,
        confidence_caps=tuple(confidence_caps),
        limitations=tuple(_dedupe_strings(limitations)),
    )


def classify_health_movement(
    *,
    current: PortfolioHealthScore,
    baseline: PortfolioHealthScore,
    compatibility: PortfolioPI3CompatibilityValidation | None = None,
) -> PortfolioHealthMovement:
    """Classify health movement between two computed health scores."""

    blocking_reasons: list[str] = []
    limitations: list[str] = []
    confidence_caps: list[str] = []
    if compatibility is not None:
        confidence_caps.extend(compatibility.confidence_caps)
        limitations.extend(compatibility.limitations)
        if not compatibility.comparable:
            blocking_reasons.extend(compatibility.blocking_reasons or ("compatibility_unavailable",))
    if current.score_version != baseline.score_version:
        blocking_reasons.append("health_score_version_mismatch")
        limitations.append("Health movement is unavailable because health-score versions differ.")
    if blocking_reasons:
        return PortfolioHealthMovement(
            direction=PortfolioHealthMovementDirection.UNAVAILABLE,
            movement_available=False,
            material=False,
            raw_delta=None,
            baseline_band=baseline.band,
            current_band=current.band,
            band_changed=baseline.band != current.band,
            band_change_confirmed=False,
            coverage_driven=False,
            confidence_caps=tuple(_dedupe_strings(confidence_caps)),
            blocking_reasons=tuple(_dedupe_strings(blocking_reasons)),
            limitations=tuple(_dedupe_strings(limitations)),
        )

    raw_delta = current.final_score - baseline.final_score
    component_deltas = _component_deltas(current, baseline)
    material = abs(raw_delta) >= HEALTH_SCORE_MATERIALITY_THRESHOLD
    coverage_driven = _is_coverage_driven(current, baseline, raw_delta, component_deltas)
    band_changed = current.band != baseline.band
    band_change_confirmed = True
    if band_changed:
        band_change_confirmed = _band_change_hysteresis_confirmed(baseline.final_score, current.final_score)
    if not material:
        limitations.append("Health score movement is below materiality thresholds.")
        return PortfolioHealthMovement(
            direction=PortfolioHealthMovementDirection.UNCHANGED,
            movement_available=True,
            material=False,
            raw_delta=round(raw_delta, 4),
            baseline_band=baseline.band,
            current_band=current.band,
            band_changed=band_changed,
            band_change_confirmed=band_change_confirmed,
            coverage_driven=coverage_driven,
            component_deltas=component_deltas,
            confidence_caps=tuple(_dedupe_strings(confidence_caps)),
            limitations=tuple(_dedupe_strings(limitations)),
        )
    if band_changed and not band_change_confirmed:
        limitations.append("Health band movement is unchanged after hysteresis.")
        return PortfolioHealthMovement(
            direction=PortfolioHealthMovementDirection.UNCHANGED,
            movement_available=True,
            material=False,
            raw_delta=round(raw_delta, 4),
            baseline_band=baseline.band,
            current_band=current.band,
            band_changed=True,
            band_change_confirmed=False,
            coverage_driven=coverage_driven,
            component_deltas=component_deltas,
            confidence_caps=tuple(_dedupe_strings(confidence_caps)),
            limitations=tuple(_dedupe_strings(limitations)),
        )
    if coverage_driven:
        limitations.append("Health score movement is coverage-driven, not market-driven.")
        return PortfolioHealthMovement(
            direction=PortfolioHealthMovementDirection.COVERAGE_DRIVEN,
            movement_available=True,
            material=True,
            raw_delta=round(raw_delta, 4),
            baseline_band=baseline.band,
            current_band=current.band,
            band_changed=band_changed,
            band_change_confirmed=band_change_confirmed,
            coverage_driven=True,
            component_deltas=component_deltas,
            confidence_caps=tuple(_dedupe_strings(confidence_caps)),
            limitations=tuple(_dedupe_strings(limitations)),
        )

    non_coverage_deltas = tuple(
        delta
        for delta in component_deltas
        if delta.category in _NON_COVERAGE_CATEGORIES and delta.delta is not None
    )
    direction_sign = 1 if raw_delta > 0 else -1
    supporting = tuple(
        delta
        for delta in non_coverage_deltas
        if delta.material and ((delta.delta or 0.0) * direction_sign > 0.0)
    )
    opposing = tuple(
        delta
        for delta in non_coverage_deltas
        if delta.material and ((delta.delta or 0.0) * direction_sign < 0.0)
    )
    strong_single = any(
        abs(delta.delta or 0.0) >= HEALTH_COMPONENT_MATERIALITY_THRESHOLD * 2.0
        for delta in supporting
    )
    if opposing:
        limitations.append("Health movement is mixed because non-coverage components conflict.")
        direction = PortfolioHealthMovementDirection.MIXED
    elif len(supporting) >= 2 or strong_single:
        direction = (
            PortfolioHealthMovementDirection.STRONGER
            if raw_delta > 0.0
            else PortfolioHealthMovementDirection.WEAKER
        )
    else:
        limitations.append("Health movement lacks enough non-coverage component confirmation.")
        direction = PortfolioHealthMovementDirection.UNCHANGED
        material = False

    return PortfolioHealthMovement(
        direction=direction,
        movement_available=True,
        material=material,
        raw_delta=round(raw_delta, 4),
        baseline_band=baseline.band,
        current_band=current.band,
        band_changed=band_changed,
        band_change_confirmed=band_change_confirmed,
        coverage_driven=False,
        component_deltas=component_deltas,
        confidence_caps=tuple(_dedupe_strings(confidence_caps)),
        limitations=tuple(_dedupe_strings(limitations)),
    )


def compute_portfolio_trends(
    window: PortfolioTrendWindowSelection,
    *,
    compatibility: PortfolioPI3CompatibilityValidation | None = None,
) -> PortfolioTrendResult:
    """Compute conservative PI-3 trends from a selected stored snapshot window."""

    selected_snapshots = _sort_snapshots(window.snapshots)
    validation = compatibility or validate_pi3_snapshot_compatibility(
        selected_snapshots,
        portfolio_scope_id=window.portfolio_scope_id,
    )
    confidence_caps = list(validation.confidence_caps)
    limitations = [*window.limitations, *validation.limitations]
    independent = _select_independent_snapshots(
        selected_snapshots,
        include_intraday_duplicates=window.request.include_intraday_duplicates,
    )
    limitations.extend(independent.limitations)
    independent_count = len(independent.snapshots)
    snapshot_ids = tuple(snapshot.snapshot_id for snapshot in selected_snapshots)
    independent_snapshot_ids = tuple(snapshot.snapshot_id for snapshot in independent.snapshots)

    if independent_count == 0:
        limitations.append("Trend is unavailable because insufficient independent snapshot history was selected.")
    elif independent_count == 1:
        limitations.append("Trend is unavailable because fewer than two independent snapshots were selected.")
    elif independent_count == 2:
        confidence_caps.append("two_snapshots_delta_only:60")
        limitations.append("Two independent snapshots support delta language only, not trend language.")

    if not validation.comparable:
        limitations.append("Trend is unavailable because selected snapshots are not comparable.")
        return PortfolioTrendResult(
            window=window,
            compatibility=validation,
            result_available=False,
            trend_available=False,
            snapshot_ids=snapshot_ids,
            independent_snapshot_ids=independent_snapshot_ids,
            independent_snapshot_count=independent_count,
            excluded_duplicate_snapshot_ids=independent.excluded_duplicate_snapshot_ids,
            excluded_near_duplicate_snapshot_ids=independent.excluded_near_duplicate_snapshot_ids,
            confidence_caps=tuple(_dedupe_strings(confidence_caps)),
            limitations=tuple(_dedupe_strings(limitations)),
        )

    metric_trends = _compute_metric_trends(independent.snapshots, validation)
    health_trend = _compute_health_trend(independent.snapshots, validation)
    rank_trends = _compute_rank_trends(independent.snapshots, validation)
    result_available = independent_count >= 2
    trend_available = independent_count >= 3

    return PortfolioTrendResult(
        window=window,
        compatibility=validation,
        result_available=result_available,
        trend_available=trend_available,
        snapshot_ids=snapshot_ids,
        independent_snapshot_ids=independent_snapshot_ids,
        independent_snapshot_count=independent_count,
        excluded_duplicate_snapshot_ids=independent.excluded_duplicate_snapshot_ids,
        excluded_near_duplicate_snapshot_ids=independent.excluded_near_duplicate_snapshot_ids,
        metric_trends=metric_trends,
        rank_trends=rank_trends,
        health_trend=health_trend,
        confidence_caps=tuple(_dedupe_strings(confidence_caps)),
        limitations=tuple(_dedupe_strings(limitations)),
    )


def compute_recurring_risks(
    window: PortfolioTrendWindowSelection,
    *,
    compatibility: PortfolioPI3CompatibilityValidation | None = None,
) -> PortfolioRecurringRiskResult:
    """Compute conservative recurring-risk states from stored snapshot history."""

    selected_snapshots = _sort_snapshots(window.snapshots)
    validation = compatibility or validate_pi3_snapshot_compatibility(
        selected_snapshots,
        portfolio_scope_id=window.portfolio_scope_id,
    )
    confidence_caps = list(validation.confidence_caps)
    limitations = [*window.limitations, *validation.limitations]
    independent = _select_independent_snapshots(
        selected_snapshots,
        include_intraday_duplicates=window.request.include_intraday_duplicates,
    )
    limitations.extend(independent.limitations)
    independent_count = len(independent.snapshots)
    snapshot_ids = tuple(snapshot.snapshot_id for snapshot in selected_snapshots)
    independent_snapshot_ids = tuple(snapshot.snapshot_id for snapshot in independent.snapshots)

    if independent_count == 0:
        limitations.append("Recurrence is unavailable because insufficient independent snapshot history was selected.")
    elif independent_count == 1:
        limitations.append("Recurrence is unavailable because fewer than two independent snapshots were selected.")
    elif independent_count == 2:
        confidence_caps.append("two_snapshots_recurring_only:60")
        limitations.append("Two independent snapshots can identify recurrence but not persistent risk.")
    if independent.excluded_near_duplicate_snapshot_ids:
        confidence_caps.append("near_duplicate_snapshots_excluded:55")

    recurrence_available = validation.comparable and independent_count >= 2
    if not validation.comparable:
        limitations.append("Recurrence is unavailable because selected snapshots are not comparable.")

    risks = (
        _compute_recurring_risk_items(independent.snapshots, confidence_caps)
        if recurrence_available
        else ()
    )
    confidence = _confidence_score_for_snapshots(independent.snapshots, confidence_caps)
    return PortfolioRecurringRiskResult(
        window=window,
        compatibility=validation,
        result_available=recurrence_available,
        recurrence_available=recurrence_available,
        snapshot_ids=snapshot_ids,
        independent_snapshot_ids=independent_snapshot_ids,
        independent_snapshot_count=independent_count,
        excluded_duplicate_snapshot_ids=independent.excluded_duplicate_snapshot_ids,
        excluded_near_duplicate_snapshot_ids=independent.excluded_near_duplicate_snapshot_ids,
        risks=risks,
        confidence=confidence,
        confidence_caps=tuple(_dedupe_strings(confidence_caps)),
        limitations=tuple(_dedupe_strings(limitations)),
    )


def explain_portfolio_change(
    window: PortfolioTrendWindowSelection,
    *,
    subject: str = "portfolio",
    compatibility: PortfolioPI3CompatibilityValidation | None = None,
) -> PortfolioChangeExplanationResult:
    """Build an evidence-chain explanation from stored PI-3 trend and recurrence outputs."""

    validation = compatibility or validate_pi3_snapshot_compatibility(
        window.snapshots,
        portfolio_scope_id=window.portfolio_scope_id,
    )
    trend_result = compute_portfolio_trends(window, compatibility=validation)
    recurring_result = compute_recurring_risks(window, compatibility=validation)
    confidence_caps = [
        *validation.confidence_caps,
        *trend_result.confidence_caps,
        *recurring_result.confidence_caps,
    ]
    limitations = [
        *window.limitations,
        *validation.limitations,
        *trend_result.limitations,
        *recurring_result.limitations,
    ]
    if not validation.comparable or trend_result.independent_snapshot_count < 2:
        limitations.append("Change explanation is unavailable because fewer than two comparable stored snapshots were available.")
        return _change_explanation_result(
            window=window,
            compatibility=validation,
            subject=subject,
            trend_result=trend_result,
            direction=PortfolioChangeExplanationDirection.UNAVAILABLE,
            explanation_scope=PortfolioChangeExplanationScope.UNAVAILABLE,
            result_available=False,
            explanation_available=False,
            confidence_caps=confidence_caps,
            limitations=limitations,
        )

    metric_evidence = _change_metric_evidence(trend_result, subject)
    material_metrics = tuple(evidence for evidence in metric_evidence if evidence.material)
    pnl_source_mismatch = _pnl_source_mismatch(trend_result, subject)
    if pnl_source_mismatch:
        confidence_caps.append("pnl_source_mismatch:65")
        limitations.append("PnL source mismatch limits the explanation.")
    data_quality_limitations = _data_quality_change_limitations(trend_result, subject)
    limitations.extend(data_quality_limitations)
    rank_confirmations, rank_conflicts = _rank_explanation_context(trend_result, subject, material_metrics)
    recurring_confirmations, recurring_conflicts = _recurring_explanation_context(
        recurring_result,
        subject,
        material_metrics,
    )
    direction, explanation_scope, broad, strong_single, coverage_driven, classification_limitations = (
        _classify_change_explanation(material_metrics)
    )
    limitations.extend(classification_limitations)
    return _change_explanation_result(
        window=window,
        compatibility=validation,
        subject=subject,
        trend_result=trend_result,
        direction=direction,
        explanation_scope=explanation_scope,
        result_available=True,
        explanation_available=True,
        all_metric_evidence=metric_evidence,
        material_metrics=material_metrics,
        rank_confirmations=rank_confirmations,
        rank_conflicts=rank_conflicts,
        recurring_risk_confirmations=recurring_confirmations,
        recurring_risk_conflicts=recurring_conflicts,
        broad_interpretive_movement=broad,
        material_metric_count=len(material_metrics),
        strong_single_metric=strong_single,
        coverage_driven=coverage_driven,
        pnl_source_mismatch=pnl_source_mismatch,
        confidence_caps=confidence_caps,
        limitations=limitations,
    )


def build_weekly_portfolio_summary(
    snapshots: Iterable[PortfolioSnapshot],
    request: PortfolioPI3Request,
) -> PortfolioWeeklySummaryResult:
    """Build a structured weekly summary from stored snapshots only."""

    _ensure_weekly_policy(request.window.policy)
    window = select_trend_window(snapshots, request)
    selected_snapshots = _sort_snapshots(window.snapshots)
    validation = validate_pi3_snapshot_compatibility(
        selected_snapshots,
        portfolio_scope_id=window.portfolio_scope_id,
    )
    trend_result = compute_portfolio_trends(window, compatibility=validation)
    recurring_result = compute_recurring_risks(window, compatibility=validation)
    independent_snapshots = _independent_snapshots_for_result(trend_result)
    independent_count = trend_result.independent_snapshot_count
    confidence_caps = [
        *validation.confidence_caps,
        *trend_result.confidence_caps,
        *recurring_result.confidence_caps,
    ]
    limitations = [
        *window.limitations,
        *validation.limitations,
        *trend_result.limitations,
        *recurring_result.limitations,
    ]

    expected_dates = _expected_week_market_dates(window)
    captured_dates = _captured_market_dates(selected_snapshots)
    no_capture_dates = tuple(market_date for market_date in expected_dates if market_date not in captured_dates)
    if window.request.policy is PortfolioTrendWindowPolicy.WEEK_TO_DATE:
        limitations.append("This weekly summary is week-to-date, not a completed week.")
    if no_capture_dates:
        confidence_caps.append("missing_weekly_captures:70")
        limitations.append(
            "No stored snapshot was selected for U.S. market dates: "
            f"{', '.join(no_capture_dates)}; these may be no-capture days or U.S. market holidays."
        )

    current_health_score = score_portfolio_health(independent_snapshots[-1]) if independent_snapshots else None
    summary_mode = _weekly_summary_mode(independent_count)
    weekly_trend_available = validation.comparable and independent_count >= 3
    low_confidence = independent_count == 2
    if independent_count == 0:
        limitations.append("Weekly summary is unavailable because no stored snapshots were selected.")
        confidence_caps.append("weekly_no_snapshots:0")
    elif independent_count == 1:
        confidence_caps.append("weekly_status_only:50")
        limitations.append(
            "One independent snapshot supports current weekly status only; weekly trend and recurrence are unavailable."
        )
    elif independent_count == 2:
        confidence_caps.append("weekly_two_snapshots:60")
        limitations.append("Two independent snapshots support a low-confidence start-to-end weekly summary only.")

    change_explanations = _weekly_change_explanations(window, trend_result, validation)
    material_improvements = tuple(
        explanation
        for explanation in change_explanations
        if explanation.direction is PortfolioChangeExplanationDirection.IMPROVEMENT
    )
    material_deteriorations = tuple(
        explanation
        for explanation in change_explanations
        if explanation.direction is PortfolioChangeExplanationDirection.DETERIORATION
    )
    mixed_explanations = tuple(
        explanation
        for explanation in change_explanations
        if explanation.direction is PortfolioChangeExplanationDirection.MIXED
    )
    no_material_movers = independent_count >= 2 and not material_improvements and not material_deteriorations
    if no_material_movers:
        limitations.append("No material improvements or deteriorations were detected under configured materiality rules.")

    top_recurring_risks = _top_weekly_recurring_risks(recurring_result)
    rank_movements = tuple(
        rank
        for rank in trend_result.rank_trends
        if rank.material and not rank.rank_churn and rank.direction not in {
            PortfolioTrendDirection.FLAT,
            PortfolioTrendDirection.UNAVAILABLE,
            PortfolioTrendDirection.NOT_COMPARABLE,
        }
    )
    review_queue = _build_review_queue(
        latest_snapshot=independent_snapshots[-1] if independent_snapshots else None,
        trend_result=trend_result,
        recurring_result=recurring_result,
        explanations=change_explanations,
        include_current_status=True,
    )
    confidence = _confidence_score_for_snapshots(independent_snapshots, confidence_caps)
    return PortfolioWeeklySummaryResult(
        request=request,
        window=window,
        compatibility=validation,
        result_available=independent_count > 0 and validation.comparable,
        week_label=_week_label(window),
        week_start_market_date_et=window.start_market_date_et,
        week_end_market_date_et=window.end_market_date_et,
        week_to_date=window.request.policy is PortfolioTrendWindowPolicy.WEEK_TO_DATE,
        completed_week=window.request.policy is PortfolioTrendWindowPolicy.LAST_COMPLETED_WEEK,
        summary_mode=summary_mode,
        snapshot_ids=trend_result.snapshot_ids,
        independent_snapshot_ids=trend_result.independent_snapshot_ids,
        expected_market_dates_et=expected_dates,
        captured_market_dates_et=captured_dates,
        no_capture_market_dates_et=no_capture_dates,
        current_health_score=current_health_score,
        health_direction=(
            trend_result.health_trend.direction
            if trend_result.health_trend is not None
            else PortfolioTrendDirection.UNAVAILABLE
        ),
        trend_result=trend_result,
        recurring_risk_result=recurring_result,
        change_explanations=change_explanations,
        top_recurring_risks=top_recurring_risks,
        material_improvements=material_improvements,
        material_deteriorations=material_deteriorations,
        mixed_explanations=mixed_explanations,
        rank_movements=rank_movements,
        review_queue=review_queue,
        weekly_trend_available=weekly_trend_available,
        low_confidence=low_confidence,
        no_material_movers=no_material_movers,
        confidence=confidence,
        confidence_caps=tuple(_dedupe_strings(confidence_caps)),
        limitations=tuple(_dedupe_strings(limitations)),
    )


def build_review_assistant(
    snapshots: Iterable[PortfolioSnapshot],
    request: PortfolioPI3Request,
    *,
    workflow: PortfolioReviewWorkflow = PortfolioReviewWorkflow.WEEKLY_SUMMARY,
) -> PortfolioReviewAssistantResult:
    """Build a structured risk-review queue from stored PI-3 evidence."""

    workflow = PortfolioReviewWorkflow(workflow)
    if workflow is PortfolioReviewWorkflow.WEEKLY_SUMMARY:
        weekly_summary = build_weekly_portfolio_summary(snapshots, request)
        return PortfolioReviewAssistantResult(
            request=request,
            workflow=workflow,
            result_available=weekly_summary.result_available,
            review_available=bool(weekly_summary.review_queue),
            review_scope=weekly_summary.week_label,
            review_queue=weekly_summary.review_queue,
            weekly_summary=weekly_summary,
            window=weekly_summary.window,
            trend_result=weekly_summary.trend_result,
            recurring_risk_result=weekly_summary.recurring_risk_result,
            change_explanations=weekly_summary.change_explanations,
            current_snapshot_id=(
                weekly_summary.independent_snapshot_ids[-1]
                if weekly_summary.independent_snapshot_ids
                else None
            ),
            fresh_snapshot_suggested=not weekly_summary.snapshot_ids,
            snapshot_capture_attempted=False,
            confidence=weekly_summary.confidence,
            confidence_caps=weekly_summary.confidence_caps,
            limitations=weekly_summary.limitations,
        )
    if workflow is PortfolioReviewWorkflow.LAST_REVIEW:
        return _build_last_review_assistant(snapshots, request, workflow)
    return _build_latest_status_review(snapshots, request, workflow)


def select_trend_window(
    snapshots: Iterable[PortfolioSnapshot],
    request: PortfolioPI3Request,
) -> PortfolioTrendWindowSelection:
    """Select stored snapshots for a PI-3 trend/review window.

    This is only window selection. It does not infer trend, duplicate
    materiality, recurrence, or health movement.
    """

    ordered = _sort_snapshots(tuple(snapshots))
    scoped_snapshots = tuple(
        snapshot
        for snapshot in ordered
        if snapshot.scope.portfolio_scope_id == request.portfolio_scope_id
    )
    out_of_scope_ids = tuple(
        snapshot.snapshot_id
        for snapshot in ordered
        if snapshot.scope.portfolio_scope_id != request.portfolio_scope_id
    )
    limitations = []
    if out_of_scope_ids:
        limitations.append("Snapshots from a different portfolio scope were excluded from PI-3 window selection.")

    anchor = _resolve_anchor_market_date(scoped_snapshots, request)
    start, end = _window_bounds(request.window.policy, anchor, request.window)
    selected = _select_snapshots(scoped_snapshots, request.window.policy, start, end)
    return PortfolioTrendWindowSelection(
        request=request.window,
        portfolio_scope_id=request.portfolio_scope_id,
        policy_version=PORTFOLIO_TREND_WINDOW_POLICY_VERSION,
        anchor_market_date_et=anchor.isoformat() if anchor else None,
        start_market_date_et=start.isoformat() if start else None,
        end_market_date_et=end.isoformat() if end else None,
        snapshots=selected,
        selected_snapshot_ids=tuple(snapshot.snapshot_id for snapshot in selected),
        excluded_snapshot_ids=out_of_scope_ids,
        limitations=tuple(limitations),
    )


def validate_pi3_snapshot_compatibility(
    snapshots: Iterable[PortfolioSnapshot],
    *,
    portfolio_scope_id: str | None = None,
) -> PortfolioPI3CompatibilityValidation:
    """Validate snapshot compatibility for future PI-3 calculations."""

    snapshot_tuple = tuple(snapshots)
    if not snapshot_tuple:
        return PortfolioPI3CompatibilityValidation(
            model_version=PORTFOLIO_PI3_COMPATIBILITY_MODEL_VERSION,
            comparable=False,
            trend_available=False,
            rank_trend_available=False,
            health_movement_available=False,
            portfolio_scope_id=portfolio_scope_id,
            snapshot_count=0,
            blocking_reasons=("no_snapshots",),
            limitations=("No snapshots were selected for PI-3 compatibility validation.",),
        )

    expected_scope = portfolio_scope_id or snapshot_tuple[0].scope.portfolio_scope_id
    schema_versions = _unique_ints(snapshot.version.snapshot_schema_version for snapshot in snapshot_tuple)
    engine_versions = _unique_strings(snapshot.version.engine_version for snapshot in snapshot_tuple)
    confidence_model_versions = _unique_strings(
        snapshot.version.confidence_model_version for snapshot in snapshot_tuple
    )
    pi_versions = _unique_strings(snapshot.version.pi_version for snapshot in snapshot_tuple)
    ranking_versions = _unique_strings(
        ranking.ranking_version for snapshot in snapshot_tuple for ranking in snapshot.rankings
    )

    blocking_reasons: list[str] = []
    limitations: list[str] = []
    confidence_caps: list[str] = []

    if any(snapshot.scope.portfolio_scope_id != expected_scope for snapshot in snapshot_tuple):
        blocking_reasons.append("scope_mismatch")
        limitations.append("Portfolio scope mismatch blocks PI-3 comparison and trend claims.")
    if len(schema_versions) > 1:
        blocking_reasons.append("snapshot_schema_version_mismatch")
        limitations.append("Snapshot schema version mismatch blocks PI-3 comparison and trend claims.")

    comparable = not blocking_reasons
    trend_available = comparable
    rank_trend_available = comparable
    health_movement_available = comparable

    if comparable:
        if len(engine_versions) > 1:
            confidence_caps.append("engine_version_mismatch:65")
            limitations.append("Engine version mismatch caps PI-3 confidence.")
        if len(confidence_model_versions) > 1:
            confidence_caps.append("confidence_model_mismatch:60")
            limitations.append("Confidence model version mismatch caps PI-3 confidence.")
        if len(pi_versions) > 1:
            confidence_caps.append("pi_version_mismatch:65")
            limitations.append("PI version mismatch caps PI-3 confidence.")
        if not ranking_versions:
            rank_trend_available = False
            limitations.append("Stored ranking rows are unavailable, so rank trend claims are unavailable.")
        elif len(ranking_versions) > 1:
            rank_trend_available = False
            limitations.append("ranking_version_mismatch blocks rank trend availability.")

    return PortfolioPI3CompatibilityValidation(
        model_version=PORTFOLIO_PI3_COMPATIBILITY_MODEL_VERSION,
        comparable=comparable,
        trend_available=trend_available,
        rank_trend_available=rank_trend_available,
        health_movement_available=health_movement_available,
        portfolio_scope_id=expected_scope,
        snapshot_count=len(snapshot_tuple),
        schema_versions=schema_versions,
        engine_versions=engine_versions,
        confidence_model_versions=confidence_model_versions,
        pi_versions=pi_versions,
        ranking_versions=ranking_versions,
        confidence_caps=tuple(confidence_caps),
        blocking_reasons=tuple(blocking_reasons),
        limitations=tuple(limitations),
    )


def _ensure_weekly_policy(policy: PortfolioTrendWindowPolicy) -> None:
    if policy not in {
        PortfolioTrendWindowPolicy.WEEK_TO_DATE,
        PortfolioTrendWindowPolicy.LAST_COMPLETED_WEEK,
    }:
        raise PortfolioPI3WindowSelectionError(
            "PI-3 weekly summaries require week-to-date or last-completed-week windows."
        )


def _weekly_summary_mode(independent_count: int) -> PortfolioWeeklySummaryMode:
    if independent_count <= 0:
        return PortfolioWeeklySummaryMode.UNAVAILABLE
    if independent_count == 1:
        return PortfolioWeeklySummaryMode.CURRENT_STATUS_ONLY
    if independent_count == 2:
        return PortfolioWeeklySummaryMode.START_TO_END
    return PortfolioWeeklySummaryMode.TREND


def _week_label(window: PortfolioTrendWindowSelection) -> str:
    start = window.start_market_date_et or "unavailable"
    end = window.end_market_date_et or "unavailable"
    if window.request.policy is PortfolioTrendWindowPolicy.WEEK_TO_DATE:
        return f"{start} to {end} week-to-date"
    if window.request.policy is PortfolioTrendWindowPolicy.LAST_COMPLETED_WEEK:
        return f"{start} to {end} last completed week"
    return f"{start} to {end}"


def _expected_week_market_dates(window: PortfolioTrendWindowSelection) -> tuple[str, ...]:
    if window.start_market_date_et is None or window.end_market_date_et is None:
        return ()
    start = _parse_market_date(window.start_market_date_et)
    end = _parse_market_date(window.end_market_date_et)
    dates = []
    current = start
    while current <= end:
        if current.weekday() < 5:
            dates.append(current.isoformat())
        current += timedelta(days=1)
    return tuple(dates)


def _captured_market_dates(snapshots: tuple[PortfolioSnapshot, ...]) -> tuple[str, ...]:
    return tuple(sorted({snapshot.market_date_et for snapshot in snapshots}))


def _weekly_change_explanations(
    window: PortfolioTrendWindowSelection,
    trend_result: PortfolioTrendResult,
    compatibility: PortfolioPI3CompatibilityValidation,
) -> tuple[PortfolioChangeExplanationResult, ...]:
    independent_snapshots = _independent_snapshots_for_result(trend_result)
    if len(independent_snapshots) < 2 or not compatibility.comparable:
        return ()
    subjects = ("portfolio", *_common_position_symbols(independent_snapshots))
    return tuple(
        explain_portfolio_change(window, subject=subject, compatibility=compatibility)
        for subject in subjects
    )


def _top_weekly_recurring_risks(
    recurring_result: PortfolioRecurringRiskResult,
) -> tuple[PortfolioRecurringRisk, ...]:
    active_statuses = {
        PortfolioRecurringRiskStatus.PERSISTENT,
        PortfolioRecurringRiskStatus.NEWLY_RECURRING,
        PortfolioRecurringRiskStatus.RECURRING,
    }
    risks = tuple(
        risk
        for risk in recurring_result.risks
        if risk.status in active_statuses and risk.active
    )
    return tuple(sorted(risks, key=_recurring_risk_sort_key)[:5])


def _recurring_risk_sort_key(risk: PortfolioRecurringRisk) -> tuple[int, int, str, str]:
    status_priority = {
        PortfolioRecurringRiskStatus.PERSISTENT: 0,
        PortfolioRecurringRiskStatus.NEWLY_RECURRING: 1,
        PortfolioRecurringRiskStatus.RECURRING: 2,
    }.get(risk.status, 9)
    return (status_priority, -risk.occurrence_count, risk.symbol, risk.lens)


def _build_review_queue(
    *,
    latest_snapshot: PortfolioSnapshot | None,
    trend_result: PortfolioTrendResult,
    recurring_result: PortfolioRecurringRiskResult,
    explanations: tuple[PortfolioChangeExplanationResult, ...],
    include_current_status: bool,
) -> tuple[PortfolioReviewQueueItem, ...]:
    items: list[PortfolioReviewQueueItem] = []
    for risk in _top_weekly_recurring_risks(recurring_result):
        items.append(_recurring_risk_review_item(risk, trend_result))
    for explanation in explanations:
        item = _change_explanation_review_item(explanation)
        if item is not None:
            items.append(item)
    if include_current_status and latest_snapshot is not None:
        items.extend(_current_rank_review_items(latest_snapshot))
    return tuple(sorted(_dedupe_review_items(items), key=lambda item: (item.risk_review_priority, item.subject, item.review_reason)))


def _recurring_risk_review_item(
    risk: PortfolioRecurringRisk,
    trend_result: PortfolioTrendResult,
) -> PortfolioReviewQueueItem:
    signal_kind = PortfolioReviewSignalKind.RECURRING
    priority = 30
    if risk.status is PortfolioRecurringRiskStatus.PERSISTENT:
        signal_kind = PortfolioReviewSignalKind.PERSISTENT
        priority = 10
    elif risk.status is PortfolioRecurringRiskStatus.NEWLY_RECURRING:
        priority = 20
    if risk.data_quality_driven:
        signal_kind = PortfolioReviewSignalKind.DATA_QUALITY
        priority = max(priority, 60)
    return PortfolioReviewQueueItem(
        subject=risk.symbol,
        subject_type="symbol",
        risk_review_priority=priority,
        review_reason=f"{risk.lens} {risk.status.value}",
        signal_kind=signal_kind,
        evidence_snapshot_ids=risk.observed_snapshot_ids,
        current_rank_or_metric=risk.lens,
        trend_direction=_risk_trend_direction(risk, trend_result),
        confidence=risk.confidence,
        suggested_review_question=(
            f"Is the repeated {risk.lens.replace('_', '-')} evidence still present "
            f"for {risk.symbol} in the latest stored snapshot?"
        ),
        recurring_signal=True,
        limitations=risk.limitations or ("Recurring-risk evidence should be reviewed against the latest stored snapshot.",),
        confidence_caps=risk.confidence_caps,
    )


def _change_explanation_review_item(
    explanation: PortfolioChangeExplanationResult,
) -> PortfolioReviewQueueItem | None:
    if explanation.direction is PortfolioChangeExplanationDirection.NO_MATERIAL_CHANGE:
        return None
    if explanation.direction is PortfolioChangeExplanationDirection.UNAVAILABLE:
        return None
    if explanation.direction is PortfolioChangeExplanationDirection.IMPROVEMENT:
        return None
    if explanation.direction is PortfolioChangeExplanationDirection.DETERIORATION:
        signal_kind = PortfolioReviewSignalKind.ONE_TIME
        priority = 40
        reason = "material deterioration"
        question = f"Which stored metrics support the deterioration evidence for {explanation.subject}?"
        trend_direction = PortfolioTrendDirection.DETERIORATING
    elif explanation.direction is PortfolioChangeExplanationDirection.MIXED:
        signal_kind = PortfolioReviewSignalKind.MIXED
        priority = 50
        reason = "mixed stored evidence"
        question = f"Which stored metrics conflict for {explanation.subject}?"
        trend_direction = PortfolioTrendDirection.MIXED
    else:
        signal_kind = PortfolioReviewSignalKind.DATA_QUALITY
        priority = 60
        reason = "coverage-driven evidence"
        question = f"Is the data-quality change separate from market evidence for {explanation.subject}?"
        trend_direction = PortfolioTrendDirection.COVERAGE_DRIVEN
    current_metric = ", ".join(metric.metric_name for metric in explanation.material_metrics) or explanation.explanation_scope.value
    return PortfolioReviewQueueItem(
        subject=explanation.subject,
        subject_type="portfolio" if explanation.subject == "portfolio" else "symbol",
        risk_review_priority=priority,
        review_reason=reason,
        signal_kind=signal_kind,
        evidence_snapshot_ids=explanation.independent_snapshot_ids,
        current_rank_or_metric=current_metric,
        trend_direction=trend_direction,
        confidence=explanation.confidence,
        suggested_review_question=question,
        recurring_signal=False,
        limitations=explanation.limitations or ("Stored change explanation should be reviewed with its metric evidence.",),
        confidence_caps=explanation.confidence_caps,
    )


def _current_rank_review_items(snapshot: PortfolioSnapshot) -> tuple[PortfolioReviewQueueItem, ...]:
    items = []
    for ranking_name in sorted(_RISK_RANK_NAMES, key=lambda item: item.value):
        ranking = _top_rank(snapshot.rankings, ranking_name)
        if ranking is None:
            continue
        items.append(
            PortfolioReviewQueueItem(
                subject=ranking.canonical_symbol,
                subject_type="symbol",
                risk_review_priority=70,
                review_reason=f"current {ranking_name.value} rank",
                signal_kind=PortfolioReviewSignalKind.CURRENT_STATUS,
                evidence_snapshot_ids=(snapshot.snapshot_id,),
                current_rank_or_metric=f"{ranking_name.value} rank={ranking.rank} score={ranking.score:.4f}",
                trend_direction=PortfolioTrendDirection.UNAVAILABLE,
                confidence=snapshot.portfolio_confidence,
                suggested_review_question=(
                    f"What evidence keeps {ranking.canonical_symbol} in {ranking_name.value} "
                    "in the latest stored snapshot?"
                ),
                recurring_signal=False,
                limitations=("Current weekly status item; no trend or recurrence is implied.",),
                confidence_caps=(),
            )
        )
    return tuple(items)


def _dedupe_review_items(items: Iterable[PortfolioReviewQueueItem]) -> tuple[PortfolioReviewQueueItem, ...]:
    by_key: dict[tuple[str, str, str], PortfolioReviewQueueItem] = {}
    for item in items:
        key = (item.subject, item.review_reason, item.current_rank_or_metric)
        current = by_key.get(key)
        if current is None or item.risk_review_priority < current.risk_review_priority:
            by_key[key] = item
    return tuple(by_key.values())


def _risk_trend_direction(
    risk: PortfolioRecurringRisk,
    trend_result: PortfolioTrendResult,
) -> PortfolioTrendDirection:
    metric_name = {
        "negative_pnl_drag": "broker_pnl",
        "support_pressure": "support_distance",
        "technical_weakness": "technical_score",
        "confidence_weakness": "confidence_score",
        "data_quality_recurrence": "data_quality_score",
        "biggest_damage": "broker_pnl",
        "closest_to_support": "support_distance",
        "weakest_technical": "technical_score",
        "attention_first": "attention_score",
        "largest_exposure": "market_value",
    }.get(risk.lens)
    if metric_name is not None:
        for trend in trend_result.metric_trends:
            if trend.subject == risk.symbol and trend.metric_name == metric_name:
                return trend.direction
    ranking_name = _RANK_RECURRENCE_LENSES.get(risk.lens)
    if ranking_name is not None:
        for rank_trend in trend_result.rank_trends:
            if rank_trend.ranking_name is ranking_name:
                return rank_trend.direction
    return PortfolioTrendDirection.UNAVAILABLE


def _build_last_review_assistant(
    snapshots: Iterable[PortfolioSnapshot],
    request: PortfolioPI3Request,
    workflow: PortfolioReviewWorkflow,
) -> PortfolioReviewAssistantResult:
    scoped_snapshots = _scoped_snapshots(snapshots, request.portfolio_scope_id)
    current_snapshot = _requested_or_latest_snapshot(scoped_snapshots, request.current_snapshot_id)
    if current_snapshot is None:
        return PortfolioReviewAssistantResult(
            request=request,
            workflow=workflow,
            result_available=False,
            review_available=False,
            review_scope="last_review",
            fresh_snapshot_suggested=True,
            snapshot_capture_attempted=False,
            limitations=("No stored snapshot is available for the requested review workflow.",),
        )
    review_snapshot = _latest_review_snapshot(scoped_snapshots, current_snapshot)
    if review_snapshot is None:
        return PortfolioReviewAssistantResult(
            request=request,
            workflow=workflow,
            result_available=False,
            review_available=False,
            review_scope="last_review",
            current_snapshot_id=current_snapshot.snapshot_id,
            requires_review_snapshot=True,
            snapshot_capture_attempted=False,
            limitations=("Last-review workflow requires an explicit stored review snapshot.",),
        )

    review_request = PortfolioPI3Request(
        portfolio_scope_id=request.portfolio_scope_id,
        question=request.question,
        kind=request.kind,
        window=PortfolioTrendWindowRequest(
            policy=PortfolioTrendWindowPolicy.CUSTOM_MARKET_DATE_RANGE,
            start_market_date_et=review_snapshot.market_date_et,
            end_market_date_et=current_snapshot.market_date_et,
            include_intraday_duplicates=request.window.include_intraday_duplicates,
        ),
        current_snapshot_id=current_snapshot.snapshot_id,
    )
    window = select_trend_window(scoped_snapshots, review_request)
    validation = validate_pi3_snapshot_compatibility(window.snapshots, portfolio_scope_id=window.portfolio_scope_id)
    trend_result = compute_portfolio_trends(window, compatibility=validation)
    recurring_result = compute_recurring_risks(window, compatibility=validation)
    explanations = _weekly_change_explanations(window, trend_result, validation)
    independent_snapshots = _independent_snapshots_for_result(trend_result)
    confidence_caps = [
        *validation.confidence_caps,
        *trend_result.confidence_caps,
        *recurring_result.confidence_caps,
    ]
    limitations = [
        *window.limitations,
        *validation.limitations,
        *trend_result.limitations,
        *recurring_result.limitations,
    ]
    if trend_result.independent_snapshot_count < 2:
        confidence_caps.append("last_review_insufficient_history:50")
        limitations.append("Last-review workflow has fewer than two independent comparable snapshots.")
    review_queue = _build_review_queue(
        latest_snapshot=independent_snapshots[-1] if independent_snapshots else current_snapshot,
        trend_result=trend_result,
        recurring_result=recurring_result,
        explanations=explanations,
        include_current_status=True,
    )
    return PortfolioReviewAssistantResult(
        request=request,
        workflow=workflow,
        result_available=validation.comparable and bool(independent_snapshots),
        review_available=bool(review_queue),
        review_scope="last_review",
        review_queue=review_queue,
        window=window,
        trend_result=trend_result,
        recurring_risk_result=recurring_result,
        change_explanations=explanations,
        baseline_review_snapshot_id=review_snapshot.snapshot_id,
        current_snapshot_id=current_snapshot.snapshot_id,
        snapshot_capture_attempted=False,
        confidence=_confidence_score_for_snapshots(independent_snapshots, confidence_caps),
        confidence_caps=tuple(_dedupe_strings(confidence_caps)),
        limitations=tuple(_dedupe_strings(limitations)),
    )


def _build_latest_status_review(
    snapshots: Iterable[PortfolioSnapshot],
    request: PortfolioPI3Request,
    workflow: PortfolioReviewWorkflow,
) -> PortfolioReviewAssistantResult:
    scoped_snapshots = _scoped_snapshots(snapshots, request.portfolio_scope_id)
    current_snapshot = _requested_or_latest_snapshot(scoped_snapshots, request.current_snapshot_id)
    if current_snapshot is None:
        return PortfolioReviewAssistantResult(
            request=request,
            workflow=workflow,
            result_available=False,
            review_available=False,
            review_scope="latest_status",
            fresh_snapshot_suggested=True,
            snapshot_capture_attempted=False,
            limitations=("No stored snapshot is available for latest-status review.",),
        )
    trend_window = PortfolioTrendWindowSelection(
        request=request.window,
        portfolio_scope_id=request.portfolio_scope_id,
        policy_version=PORTFOLIO_TREND_WINDOW_POLICY_VERSION,
        anchor_market_date_et=current_snapshot.market_date_et,
        start_market_date_et=current_snapshot.market_date_et,
        end_market_date_et=current_snapshot.market_date_et,
        snapshots=(current_snapshot,),
        selected_snapshot_ids=(current_snapshot.snapshot_id,),
    )
    validation = validate_pi3_snapshot_compatibility((current_snapshot,), portfolio_scope_id=request.portfolio_scope_id)
    trend_result = compute_portfolio_trends(trend_window, compatibility=validation)
    recurring_result = compute_recurring_risks(trend_window, compatibility=validation)
    review_queue = _build_review_queue(
        latest_snapshot=current_snapshot,
        trend_result=trend_result,
        recurring_result=recurring_result,
        explanations=(),
        include_current_status=True,
    )
    return PortfolioReviewAssistantResult(
        request=request,
        workflow=workflow,
        result_available=True,
        review_available=bool(review_queue),
        review_scope="latest_status",
        review_queue=review_queue,
        window=trend_window,
        trend_result=trend_result,
        recurring_risk_result=recurring_result,
        current_snapshot_id=current_snapshot.snapshot_id,
        snapshot_capture_attempted=False,
        confidence=_confidence_score_for_snapshots((current_snapshot,), ()),
        limitations=("Latest-status review uses one stored snapshot; trend and recurrence are unavailable.",),
    )


def _scoped_snapshots(
    snapshots: Iterable[PortfolioSnapshot],
    portfolio_scope_id: str,
) -> tuple[PortfolioSnapshot, ...]:
    return tuple(
        snapshot
        for snapshot in _sort_snapshots(tuple(snapshots))
        if snapshot.scope.portfolio_scope_id == portfolio_scope_id
    )


def _requested_or_latest_snapshot(
    snapshots: tuple[PortfolioSnapshot, ...],
    current_snapshot_id: int | None,
) -> PortfolioSnapshot | None:
    if not snapshots:
        return None
    if current_snapshot_id is None:
        return snapshots[-1]
    for snapshot in snapshots:
        if snapshot.snapshot_id == current_snapshot_id:
            return snapshot
    return None


def _latest_review_snapshot(
    snapshots: tuple[PortfolioSnapshot, ...],
    current_snapshot: PortfolioSnapshot,
) -> PortfolioSnapshot | None:
    current_timestamp = _parse_snapshot_timestamp(current_snapshot.captured_at_utc)
    candidates = []
    for snapshot in snapshots:
        if snapshot.snapshot_kind is not SnapshotKind.REVIEW:
            continue
        snapshot_timestamp = _parse_snapshot_timestamp(snapshot.captured_at_utc)
        if current_timestamp is None or snapshot_timestamp is None:
            if snapshot.market_date_et <= current_snapshot.market_date_et:
                candidates.append(snapshot)
        elif snapshot_timestamp <= current_timestamp:
            candidates.append(snapshot)
    return candidates[-1] if candidates else None


def _resolve_anchor_market_date(
    snapshots: tuple[PortfolioSnapshot, ...],
    request: PortfolioPI3Request,
) -> date | None:
    if request.window.anchor_market_date_et:
        return _parse_market_date(request.window.anchor_market_date_et)
    if not snapshots:
        return None
    return _parse_market_date(snapshots[-1].market_date_et)


def _window_bounds(
    policy: PortfolioTrendWindowPolicy,
    anchor: date | None,
    window_request,
) -> tuple[date | None, date | None]:
    if policy is PortfolioTrendWindowPolicy.ALL_AVAILABLE:
        return None, None
    if policy is PortfolioTrendWindowPolicy.CUSTOM_MARKET_DATE_RANGE:
        if not window_request.start_market_date_et or not window_request.end_market_date_et:
            raise PortfolioPI3WindowSelectionError("Custom PI-3 windows require start and end market dates.")
        start = _parse_market_date(window_request.start_market_date_et)
        end = _parse_market_date(window_request.end_market_date_et)
        if start > end:
            raise PortfolioPI3WindowSelectionError("Custom PI-3 window start date must not be after end date.")
        return start, end
    if anchor is None:
        return None, None
    if policy is PortfolioTrendWindowPolicy.LOOKBACK_DAYS:
        if window_request.lookback_days < 1:
            raise PortfolioPI3WindowSelectionError("PI-3 lookback windows require at least one day.")
        return anchor - timedelta(days=window_request.lookback_days - 1), anchor
    if policy is PortfolioTrendWindowPolicy.WEEK_TO_DATE:
        start = anchor - timedelta(days=anchor.weekday())
        return start, anchor
    if policy is PortfolioTrendWindowPolicy.LAST_COMPLETED_WEEK:
        current_week_start = anchor - timedelta(days=anchor.weekday())
        start = current_week_start - timedelta(days=7)
        return start, start + timedelta(days=4)
    raise PortfolioPI3WindowSelectionError(f"Unsupported PI-3 trend window policy: {policy}")


def _select_snapshots(
    snapshots: tuple[PortfolioSnapshot, ...],
    policy: PortfolioTrendWindowPolicy,
    start: date | None,
    end: date | None,
) -> tuple[PortfolioSnapshot, ...]:
    if policy is PortfolioTrendWindowPolicy.ALL_AVAILABLE:
        return snapshots
    if start is None or end is None:
        return ()
    return tuple(
        snapshot
        for snapshot in snapshots
        if start <= _parse_market_date(snapshot.market_date_et) <= end
    )


def _sort_snapshots(snapshots: tuple[PortfolioSnapshot, ...]) -> tuple[PortfolioSnapshot, ...]:
    return tuple(
        sorted(
            snapshots,
            key=lambda snapshot: (
                snapshot.market_date_et,
                snapshot.captured_at_utc,
                snapshot.snapshot_id if snapshot.snapshot_id is not None else -1,
            ),
        )
    )


def _parse_market_date(value: str) -> date:
    return date.fromisoformat(value)


def _unique_strings(values: Iterable[str]) -> tuple[str, ...]:
    return tuple(sorted(set(values)))


def _unique_ints(values: Iterable[int]) -> tuple[int, ...]:
    return tuple(sorted(set(values)))


def _select_independent_snapshots(
    snapshots: tuple[PortfolioSnapshot, ...],
    *,
    include_intraday_duplicates: bool,
) -> _IndependentSnapshotSelection:
    exact_filtered, exact_excluded = _exclude_exact_duplicates(snapshots)
    independent: list[PortfolioSnapshot] = []
    near_excluded: list[int | None] = []
    limitations: list[str] = []

    for snapshot in exact_filtered:
        if not independent:
            independent.append(snapshot)
            continue
        prior = independent[-1]
        if not _same_market_bucket(prior, snapshot):
            independent.append(snapshot)
            continue
        minutes_apart = _capture_minutes_between(prior, snapshot)
        material_intraday = _snapshots_have_material_movement(prior, snapshot)
        should_exclude = False
        if minutes_apart is not None and minutes_apart < NEAR_DUPLICATE_CAPTURE_MINUTES and not material_intraday:
            should_exclude = True
        elif not include_intraday_duplicates:
            should_exclude = True
        if should_exclude:
            near_excluded.append(prior.snapshot_id)
            independent[-1] = snapshot
        else:
            independent.append(snapshot)

    if exact_excluded:
        limitations.append("Exact duplicate snapshots were excluded from PI-3 trend counts.")
    if near_excluded:
        limitations.append("Near-duplicate snapshots were excluded from PI-3 independent trend counts.")

    return _IndependentSnapshotSelection(
        snapshots=tuple(independent),
        excluded_duplicate_snapshot_ids=tuple(exact_excluded),
        excluded_near_duplicate_snapshot_ids=tuple(near_excluded),
        limitations=tuple(limitations),
    )


def _exclude_exact_duplicates(
    snapshots: tuple[PortfolioSnapshot, ...],
) -> tuple[tuple[PortfolioSnapshot, ...], tuple[int | None, ...]]:
    grouped: dict[tuple, list[PortfolioSnapshot]] = {}
    for snapshot in snapshots:
        grouped.setdefault(_snapshot_duplicate_fingerprint(snapshot), []).append(snapshot)

    kept = []
    excluded = []
    for group in grouped.values():
        ordered = _sort_snapshots(tuple(group))
        kept.append(ordered[-1])
        excluded.extend(snapshot.snapshot_id for snapshot in ordered[:-1])
    return _sort_snapshots(tuple(kept)), tuple(excluded)


def _snapshot_duplicate_fingerprint(snapshot: PortfolioSnapshot) -> tuple:
    positions = tuple(
        sorted(
            (
                position.canonical_symbol,
                position.quantity,
                position.market_value,
                position.broker_pnl,
                position.broker_pnl_pct,
                position.pnl_source,
                position.support_distance_pct,
                position.technical_score,
                position.attention_score,
                position.data_quality_score,
                position.confidence_score,
                position.freshness.value,
            )
            for position in snapshot.positions
        )
    )
    rankings = tuple(
        sorted(
            (
                ranking.ranking_name.value,
                ranking.ranking_method,
                ranking.ranking_version,
                ranking.canonical_symbol,
                ranking.rank,
                ranking.score,
            )
            for ranking in snapshot.rankings
        )
    )
    version = (
        snapshot.version.snapshot_schema_version,
        snapshot.version.engine_version,
        snapshot.version.confidence_model_version,
        snapshot.version.pi_version,
    )
    return (
        snapshot.scope.portfolio_scope_id,
        snapshot.market_date_et,
        snapshot.market_session,
        snapshot.position_count,
        snapshot.total_market_value,
        snapshot.total_broker_reported_pnl,
        snapshot.total_estimated_pnl,
        snapshot.portfolio_confidence,
        positions,
        rankings,
        version,
    )


def _same_market_bucket(left: PortfolioSnapshot, right: PortfolioSnapshot) -> bool:
    return (
        left.scope.portfolio_scope_id == right.scope.portfolio_scope_id
        and left.market_date_et == right.market_date_et
        and left.market_session == right.market_session
    )


def _capture_minutes_between(left: PortfolioSnapshot, right: PortfolioSnapshot) -> float | None:
    left_dt = _parse_snapshot_timestamp(left.captured_at_utc)
    right_dt = _parse_snapshot_timestamp(right.captured_at_utc)
    if left_dt is None or right_dt is None:
        return None
    return abs((right_dt - left_dt).total_seconds()) / 60.0


def _parse_snapshot_timestamp(value: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed


def _snapshots_have_material_movement(left: PortfolioSnapshot, right: PortfolioSnapshot) -> bool:
    symbols = _common_position_symbols((left, right))
    for symbol in symbols:
        for metric_name in _TRENDABLE_POSITION_METRICS:
            left_value = _metric_value(left, symbol, metric_name)
            right_value = _metric_value(right, symbol, metric_name)
            if left_value is None or right_value is None:
                continue
            threshold = _metric_threshold(metric_name, left, right, symbol)
            if threshold is not None and _metric_material(
                metric_name,
                left_value,
                right_value,
                threshold,
            ):
                return True

    health_movement = classify_health_movement(
        current=score_portfolio_health(right),
        baseline=score_portfolio_health(left),
        compatibility=validate_pi3_snapshot_compatibility((left, right), portfolio_scope_id=left.scope.portfolio_scope_id),
    )
    if health_movement.material:
        return True

    for ranking_name in PortfolioSnapshotRankName:
        material, rank_churn = _rank_end_movement((left, right), ranking_name)
        if material and not rank_churn:
            return True
    return False


def _compute_metric_trends(
    snapshots: tuple[PortfolioSnapshot, ...],
    compatibility: PortfolioPI3CompatibilityValidation,
) -> tuple[PortfolioMetricTrend, ...]:
    if not snapshots:
        return ()
    trends = []
    symbols = _common_position_symbols(snapshots)
    for symbol in symbols:
        for metric_name in _TRENDABLE_POSITION_METRICS:
            trends.append(_build_metric_trend(snapshots, symbol, metric_name, compatibility))
    return tuple(trends)


def _common_position_symbols(snapshots: tuple[PortfolioSnapshot, ...]) -> tuple[str, ...]:
    if not snapshots:
        return ()
    symbol_sets = [
        {position.canonical_symbol for position in snapshot.positions}
        for snapshot in snapshots
    ]
    return tuple(sorted(set.intersection(*symbol_sets))) if symbol_sets else ()


def _build_metric_trend(
    snapshots: tuple[PortfolioSnapshot, ...],
    subject: str,
    metric_name: str,
    compatibility: PortfolioPI3CompatibilityValidation,
) -> PortfolioMetricTrend:
    values = tuple(_metric_value(snapshot, subject, metric_name) for snapshot in snapshots)
    points = tuple(
        _trend_point(snapshot, value)
        for snapshot, value in zip(snapshots, values, strict=True)
    )
    limitations = []
    confidence_caps = list(compatibility.confidence_caps)
    if not compatibility.trend_available:
        limitations.append("Metric trend is unavailable because selected snapshots are not comparable.")
        return _metric_trend(
            metric_name,
            subject,
            PortfolioTrendDirection.NOT_COMPARABLE,
            False,
            False,
            False,
            values,
            None,
            (),
            points,
            confidence_caps,
            limitations,
        )
    if len(snapshots) < 2:
        limitations.append("Metric trend is unavailable because fewer than two independent snapshots were selected.")
        return _metric_trend(
            metric_name,
            subject,
            PortfolioTrendDirection.INSUFFICIENT_HISTORY,
            False,
            False,
            False,
            values,
            None,
            (),
            points,
            confidence_caps,
            limitations,
        )
    if any(value is None for value in values):
        limitations.append("Metric trend is unavailable because a comparable stored metric is missing.")
        return _metric_trend(
            metric_name,
            subject,
            PortfolioTrendDirection.UNAVAILABLE,
            False,
            False,
            False,
            values,
            None,
            (),
            points,
            confidence_caps,
            limitations,
        )

    threshold = _metric_threshold(metric_name, snapshots[0], snapshots[-1], subject)
    if threshold is None:
        limitations.append("Metric trend is unavailable because the materiality denominator is unavailable.")
        return _metric_trend(
            metric_name,
            subject,
            PortfolioTrendDirection.UNAVAILABLE,
            False,
            False,
            False,
            values,
            None,
            (),
            points,
            confidence_caps,
            limitations,
        )

    direction, trend_available, delta_available, material, interval_directions, more_limitations = (
        _classify_numeric_trend(
            metric_name,
            tuple(float(value) for value in values if value is not None),
            threshold,
        )
    )
    limitations.extend(more_limitations)
    coverage_driven = metric_name in {"confidence_score", "data_quality_score"}
    if coverage_driven and direction in (
        PortfolioTrendDirection.IMPROVING,
        PortfolioTrendDirection.DETERIORATING,
    ):
        direction = PortfolioTrendDirection.COVERAGE_DRIVEN
        limitations.append("Confidence or data-quality score movement is coverage-driven, not market-driven.")

    return _metric_trend(
        metric_name,
        subject,
        direction,
        trend_available,
        delta_available,
        material,
        values,
        threshold,
        interval_directions,
        points,
        confidence_caps,
        limitations,
        coverage_driven=coverage_driven and material,
    )


def _metric_trend(
    metric_name: str,
    subject: str,
    direction: PortfolioTrendDirection,
    trend_available: bool,
    delta_available: bool,
    material: bool,
    values: tuple[float | None, ...],
    threshold: float | None,
    interval_directions: tuple[int, ...],
    points: tuple[PortfolioTrendPoint, ...],
    confidence_caps: list[str],
    limitations: list[str],
    *,
    coverage_driven: bool = False,
) -> PortfolioMetricTrend:
    baseline = values[0] if values else None
    current = values[-1] if values else None
    delta = None if baseline is None or current is None else current - baseline
    return PortfolioMetricTrend(
        metric_name=metric_name,
        subject=subject,
        direction=direction,
        trend_available=trend_available,
        delta_available=delta_available,
        material=material,
        baseline_value=_round_optional(baseline),
        current_value=_round_optional(current),
        delta=_round_optional(delta),
        threshold=_round_optional(threshold),
        interval_directions=interval_directions,
        points=points,
        coverage_driven=coverage_driven,
        confidence_caps=tuple(_dedupe_strings(confidence_caps)),
        limitations=tuple(_dedupe_strings(limitations)),
    )


def _trend_point(snapshot: PortfolioSnapshot, value: float | None) -> PortfolioTrendPoint:
    return PortfolioTrendPoint(
        snapshot_id=snapshot.snapshot_id,
        captured_at_utc=snapshot.captured_at_utc,
        captured_at_israel=snapshot.captured_at_israel,
        market_date_et=snapshot.market_date_et,
        value=_round_optional(value),
    )


def _metric_value(snapshot: PortfolioSnapshot, symbol: str, metric_name: str) -> float | None:
    position = _position_by_symbol(snapshot, symbol)
    if position is None:
        return None
    if metric_name == "broker_pnl":
        return position.broker_pnl
    if metric_name == "broker_pnl_pct":
        return position.broker_pnl_pct
    if metric_name == "market_value":
        return position.market_value
    if metric_name == "support_distance":
        return position.support_distance_pct
    if metric_name == "technical_score":
        return float(position.technical_score) if position.technical_score is not None else None
    if metric_name == "attention_score":
        return position.attention_score
    if metric_name == "confidence_score":
        return float(position.confidence_score)
    if metric_name == "data_quality_score":
        return position.data_quality_score
    return None


def _position_by_symbol(snapshot: PortfolioSnapshot, symbol: str) -> PortfolioSnapshotPosition | None:
    for position in snapshot.positions:
        if position.canonical_symbol == symbol:
            return position
    return None


def _metric_threshold(
    metric_name: str,
    baseline: PortfolioSnapshot,
    current: PortfolioSnapshot,
    subject: str,
) -> float | None:
    baseline_position = _position_by_symbol(baseline, subject)
    current_position = _position_by_symbol(current, subject)
    if metric_name == "broker_pnl_pct":
        return 2.0
    if metric_name in {"technical_score", "attention_score", "confidence_score", "data_quality_score"}:
        return 5.0
    if metric_name == "support_distance":
        return 2.0
    if metric_name in {"broker_pnl", "market_value"}:
        candidates = []
        market_values = [
            position.market_value
            for position in (baseline_position, current_position)
            if position is not None and position.market_value is not None
        ]
        if market_values:
            candidates.append(max(abs(value) for value in market_values) * 0.01)
        portfolio_values = [
            value
            for value in (baseline.total_market_value, current.total_market_value)
            if value is not None
        ]
        if portfolio_values:
            candidates.append(max(abs(value) for value in portfolio_values) * 0.0025)
        return max(candidates) if candidates else None
    return None


def _metric_material(
    metric_name: str,
    baseline_value: float,
    current_value: float,
    threshold: float,
) -> bool:
    if abs(current_value - baseline_value) >= threshold:
        return True
    if metric_name == "support_distance":
        return _support_pressure_band(baseline_value) != _support_pressure_band(current_value)
    return False


def _support_pressure_band(distance_pct: float) -> str:
    if distance_pct <= 3.0:
        return "high"
    if distance_pct <= 7.0:
        return "moderate"
    return "not_near_support"


def _classify_numeric_trend(
    metric_name: str,
    values: tuple[float, ...],
    threshold: float,
) -> tuple[PortfolioTrendDirection, bool, bool, bool, tuple[int, ...], tuple[str, ...]]:
    limitations: list[str] = []
    if len(values) < 2:
        limitations.append("Trend is unavailable because fewer than two independent snapshots were selected.")
        return (
            PortfolioTrendDirection.INSUFFICIENT_HISTORY,
            False,
            False,
            False,
            (),
            tuple(limitations),
        )

    baseline_value = values[0]
    current_value = values[-1]
    material = _metric_material(metric_name, baseline_value, current_value, threshold)
    intervals = _interval_directions(values)
    if len(values) == 2:
        if not material:
            limitations.append("Metric movement is below materiality thresholds.")
            return PortfolioTrendDirection.FLAT, False, True, False, intervals, tuple(limitations)
        limitations.append("Two independent snapshots support delta language only, not trend language.")
        return PortfolioTrendDirection.DELTA_ONLY, False, True, True, intervals, tuple(limitations)

    if not material:
        limitations.append("Metric movement is below materiality thresholds.")
        return PortfolioTrendDirection.FLAT, True, True, False, intervals, tuple(limitations)

    end_sign = _sign(current_value - baseline_value)
    if end_sign == 0:
        limitations.append("Metric movement is flat after materiality checks.")
        return PortfolioTrendDirection.FLAT, True, True, False, intervals, tuple(limitations)
    if _has_dominating_retraced_spike(values, end_sign):
        limitations.append("Metric movement is volatile because a single spike retraced materially.")
        return PortfolioTrendDirection.VOLATILE, True, True, True, intervals, tuple(limitations)

    same_direction_count = sum(1 for direction in intervals if direction == end_sign)
    same_direction_ratio = same_direction_count / len(intervals) if intervals else 0.0
    median_direction = _median_interval_direction(values)
    if same_direction_ratio >= 0.60 and median_direction == end_sign:
        return _oriented_direction(metric_name, end_sign), True, True, True, intervals, tuple(limitations)

    limitations.append("Metric movement is mixed because interval direction is inconsistent.")
    return PortfolioTrendDirection.MIXED, True, True, True, intervals, tuple(limitations)


def _interval_directions(values: tuple[float, ...]) -> tuple[int, ...]:
    return tuple(_sign(right - left) for left, right in zip(values, values[1:], strict=False))


def _median_interval_direction(values: tuple[float, ...]) -> int:
    deltas = sorted(right - left for left, right in zip(values, values[1:], strict=False))
    if not deltas:
        return 0
    midpoint = len(deltas) // 2
    if len(deltas) % 2:
        median = deltas[midpoint]
    else:
        median = (deltas[midpoint - 1] + deltas[midpoint]) / 2.0
    return _sign(median)


def _has_dominating_retraced_spike(values: tuple[float, ...], end_sign: int) -> bool:
    end_delta = values[-1] - values[0]
    if end_delta == 0:
        return False
    if end_sign > 0:
        peak = max(values[1:-1], default=values[-1])
        retrace = peak - values[-1]
    else:
        trough = min(values[1:-1], default=values[-1])
        retrace = values[-1] - trough
    return retrace > abs(end_delta) * 0.5


def _oriented_direction(metric_name: str, sign: int) -> PortfolioTrendDirection:
    if metric_name in _NEUTRAL_METRICS:
        return PortfolioTrendDirection.INCREASING if sign > 0 else PortfolioTrendDirection.DECREASING
    if metric_name in _LOWER_IS_BETTER_METRICS:
        return PortfolioTrendDirection.IMPROVING if sign < 0 else PortfolioTrendDirection.DETERIORATING
    return PortfolioTrendDirection.IMPROVING if sign > 0 else PortfolioTrendDirection.DETERIORATING


def _compute_health_trend(
    snapshots: tuple[PortfolioSnapshot, ...],
    compatibility: PortfolioPI3CompatibilityValidation,
) -> PortfolioMetricTrend | None:
    if not snapshots:
        return None
    health_scores = tuple(score_portfolio_health(snapshot) for snapshot in snapshots)
    values = tuple(health.final_score for health in health_scores)
    points = tuple(
        _trend_point(snapshot, health.final_score)
        for snapshot, health in zip(snapshots, health_scores, strict=True)
    )
    limitations: list[str] = []
    confidence_caps = list(compatibility.confidence_caps)
    for health in health_scores:
        confidence_caps.extend(health.confidence_caps)
        limitations.extend(health.limitations)

    if not compatibility.health_movement_available:
        limitations.append("Health trend is unavailable because selected snapshots are not comparable.")
        return _metric_trend(
            "health_score",
            "portfolio",
            PortfolioTrendDirection.NOT_COMPARABLE,
            False,
            False,
            False,
            values,
            HEALTH_SCORE_MATERIALITY_THRESHOLD,
            (),
            points,
            confidence_caps,
            limitations,
        )
    if len(snapshots) < 2:
        limitations.append("Health trend is unavailable because fewer than two independent snapshots were selected.")
        return _metric_trend(
            "health_score",
            "portfolio",
            PortfolioTrendDirection.INSUFFICIENT_HISTORY,
            False,
            False,
            False,
            values,
            HEALTH_SCORE_MATERIALITY_THRESHOLD,
            (),
            points,
            confidence_caps,
            limitations,
        )

    movement = classify_health_movement(
        current=health_scores[-1],
        baseline=health_scores[0],
        compatibility=compatibility,
    )
    confidence_caps.extend(movement.confidence_caps)
    limitations.extend(movement.limitations)
    intervals = _interval_directions(values)
    if movement.direction is PortfolioHealthMovementDirection.UNAVAILABLE:
        return _metric_trend(
            "health_score",
            "portfolio",
            PortfolioTrendDirection.NOT_COMPARABLE,
            False,
            False,
            False,
            values,
            HEALTH_SCORE_MATERIALITY_THRESHOLD,
            intervals,
            points,
            confidence_caps,
            limitations,
        )
    if movement.direction is PortfolioHealthMovementDirection.COVERAGE_DRIVEN:
        return _metric_trend(
            "health_score",
            "portfolio",
            PortfolioTrendDirection.COVERAGE_DRIVEN,
            len(snapshots) >= 3,
            True,
            True,
            values,
            HEALTH_SCORE_MATERIALITY_THRESHOLD,
            intervals,
            points,
            confidence_caps,
            limitations,
            coverage_driven=True,
        )
    if not movement.material or movement.direction is PortfolioHealthMovementDirection.UNCHANGED:
        return _metric_trend(
            "health_score",
            "portfolio",
            PortfolioTrendDirection.FLAT,
            len(snapshots) >= 3,
            True,
            False,
            values,
            HEALTH_SCORE_MATERIALITY_THRESHOLD,
            intervals,
            points,
            confidence_caps,
            limitations,
        )
    if len(snapshots) == 2:
        limitations.append("Two independent snapshots support health-score delta only, not trend language.")
        return _metric_trend(
            "health_score",
            "portfolio",
            PortfolioTrendDirection.DELTA_ONLY,
            False,
            True,
            True,
            values,
            HEALTH_SCORE_MATERIALITY_THRESHOLD,
            intervals,
            points,
            confidence_caps,
            limitations,
        )
    if movement.direction is PortfolioHealthMovementDirection.MIXED:
        return _metric_trend(
            "health_score",
            "portfolio",
            PortfolioTrendDirection.MIXED,
            True,
            True,
            True,
            values,
            HEALTH_SCORE_MATERIALITY_THRESHOLD,
            intervals,
            points,
            confidence_caps,
            limitations,
        )

    numeric_direction, trend_available, delta_available, material, intervals, more_limitations = (
        _classify_numeric_trend("health_score", values, HEALTH_SCORE_MATERIALITY_THRESHOLD)
    )
    limitations.extend(more_limitations)
    if numeric_direction in (PortfolioTrendDirection.IMPROVING, PortfolioTrendDirection.DETERIORATING):
        expected = (
            PortfolioTrendDirection.IMPROVING
            if movement.direction is PortfolioHealthMovementDirection.STRONGER
            else PortfolioTrendDirection.DETERIORATING
        )
        numeric_direction = expected if numeric_direction is expected else PortfolioTrendDirection.MIXED
    return _metric_trend(
        "health_score",
        "portfolio",
        numeric_direction,
        trend_available,
        delta_available,
        material,
        values,
        HEALTH_SCORE_MATERIALITY_THRESHOLD,
        intervals,
        points,
        confidence_caps,
        limitations,
    )


def _compute_rank_trends(
    snapshots: tuple[PortfolioSnapshot, ...],
    compatibility: PortfolioPI3CompatibilityValidation,
) -> tuple[PortfolioRankTrend, ...]:
    return tuple(_build_rank_trend(snapshots, ranking_name, compatibility) for ranking_name in PortfolioSnapshotRankName)


def _build_rank_trend(
    snapshots: tuple[PortfolioSnapshot, ...],
    ranking_name: PortfolioSnapshotRankName,
    compatibility: PortfolioPI3CompatibilityValidation,
) -> PortfolioRankTrend:
    points = tuple(_rank_trend_point(snapshot, _top_rank(snapshot.rankings, ranking_name)) for snapshot in snapshots)
    confidence_caps = list(compatibility.confidence_caps)
    limitations: list[str] = []
    if not compatibility.rank_trend_available:
        limitations.append("Named rank trend is unavailable because ranking rows are not comparable.")
        return _rank_trend(
            ranking_name,
            PortfolioTrendDirection.NOT_COMPARABLE,
            False,
            False,
            False,
            False,
            points,
            confidence_caps,
            limitations,
        )
    if len(snapshots) < 2:
        limitations.append("Named rank trend is unavailable because fewer than two independent snapshots were selected.")
        return _rank_trend(
            ranking_name,
            PortfolioTrendDirection.INSUFFICIENT_HISTORY,
            False,
            False,
            False,
            False,
            points,
            confidence_caps,
            limitations,
        )
    if any(point.symbol is None for point in points):
        limitations.append("Named rank trend is unavailable because a stored rank row is missing.")
        return _rank_trend(
            ranking_name,
            PortfolioTrendDirection.UNAVAILABLE,
            False,
            False,
            False,
            False,
            points,
            confidence_caps,
            limitations,
        )

    material, rank_churn = _rank_end_movement(snapshots, ranking_name)
    if rank_churn:
        limitations.append("Rank movement is treated as churn because ranking scores were too close.")
        direction = PortfolioTrendDirection.RANK_CHURN
    elif not material:
        limitations.append("Named rank movement is below materiality thresholds.")
        direction = PortfolioTrendDirection.FLAT
    elif len(snapshots) == 2:
        limitations.append("Two independent snapshots support rank delta only, not trend language.")
        direction = PortfolioTrendDirection.DELTA_ONLY
    elif _rank_sequence_is_volatile(points):
        limitations.append("Named rank movement is volatile because the top holder changed more than once.")
        direction = PortfolioTrendDirection.VOLATILE
    else:
        direction = PortfolioTrendDirection.CHANGED

    return _rank_trend(
        ranking_name,
        direction,
        len(snapshots) >= 3,
        len(snapshots) >= 2,
        material,
        rank_churn,
        points,
        confidence_caps,
        limitations,
    )


def _rank_trend(
    ranking_name: PortfolioSnapshotRankName,
    direction: PortfolioTrendDirection,
    trend_available: bool,
    delta_available: bool,
    material: bool,
    rank_churn: bool,
    points: tuple[PortfolioRankTrendPoint, ...],
    confidence_caps: list[str],
    limitations: list[str],
) -> PortfolioRankTrend:
    baseline = points[0] if points else None
    current = points[-1] if points else None
    rank_delta = None
    score_delta = None
    if baseline and current and baseline.rank is not None and current.rank is not None:
        rank_delta = current.rank - baseline.rank
    if baseline and current and baseline.score is not None and current.score is not None:
        score_delta = current.score - baseline.score
    return PortfolioRankTrend(
        ranking_name=ranking_name,
        direction=direction,
        trend_available=trend_available and direction not in {
            PortfolioTrendDirection.DELTA_ONLY,
            PortfolioTrendDirection.INSUFFICIENT_HISTORY,
            PortfolioTrendDirection.NOT_COMPARABLE,
            PortfolioTrendDirection.RANK_CHURN,
            PortfolioTrendDirection.UNAVAILABLE,
        },
        delta_available=delta_available,
        material=material,
        rank_churn=rank_churn,
        baseline_symbol=baseline.symbol if baseline else None,
        current_symbol=current.symbol if current else None,
        baseline_rank=baseline.rank if baseline else None,
        current_rank=current.rank if current else None,
        rank_delta=rank_delta,
        score_delta=_round_optional(score_delta),
        points=points,
        confidence_caps=tuple(_dedupe_strings(confidence_caps)),
        limitations=tuple(_dedupe_strings(limitations)),
    )


def _rank_trend_point(
    snapshot: PortfolioSnapshot,
    ranking: PortfolioSnapshotRanking | None,
) -> PortfolioRankTrendPoint:
    return PortfolioRankTrendPoint(
        snapshot_id=snapshot.snapshot_id,
        captured_at_utc=snapshot.captured_at_utc,
        captured_at_israel=snapshot.captured_at_israel,
        market_date_et=snapshot.market_date_et,
        symbol=ranking.canonical_symbol if ranking else None,
        rank=ranking.rank if ranking else None,
        score=ranking.score if ranking else None,
    )


def _top_rank(
    rankings: tuple[PortfolioSnapshotRanking, ...],
    ranking_name: PortfolioSnapshotRankName,
) -> PortfolioSnapshotRanking | None:
    candidates = [ranking for ranking in rankings if ranking.ranking_name is ranking_name]
    if not candidates:
        return None
    return sorted(candidates, key=lambda ranking: (ranking.rank, ranking.canonical_symbol))[0]


def _rank_by_symbol(
    rankings: tuple[PortfolioSnapshotRanking, ...],
    ranking_name: PortfolioSnapshotRankName,
    symbol: str,
) -> PortfolioSnapshotRanking | None:
    for ranking in rankings:
        if ranking.ranking_name is ranking_name and ranking.canonical_symbol == symbol:
            return ranking
    return None


def _rank_end_movement(
    snapshots: tuple[PortfolioSnapshot, ...],
    ranking_name: PortfolioSnapshotRankName,
) -> tuple[bool, bool]:
    if len(snapshots) < 2:
        return False, False
    baseline = snapshots[0]
    current = snapshots[-1]
    baseline_top = _top_rank(baseline.rankings, ranking_name)
    current_top = _top_rank(current.rankings, ranking_name)
    if baseline_top is None or current_top is None:
        return False, False
    if baseline_top.canonical_symbol == current_top.canonical_symbol:
        rank_delta = current_top.rank - baseline_top.rank
        score_delta = current_top.score - baseline_top.score
        return abs(rank_delta) >= 2 and abs(score_delta) >= RANK_SCORE_MATERIALITY_THRESHOLD, False

    baseline_current_symbol = _rank_by_symbol(
        baseline.rankings,
        ranking_name,
        current_top.canonical_symbol,
    )
    current_baseline_symbol = _rank_by_symbol(
        current.rankings,
        ranking_name,
        baseline_top.canonical_symbol,
    )
    margins = []
    if baseline_current_symbol is not None:
        margins.append(abs(baseline_top.score - baseline_current_symbol.score))
    if current_baseline_symbol is not None:
        margins.append(abs(current_top.score - current_baseline_symbol.score))
    if margins and min(margins) <= RANK_SCORE_CHURN_THRESHOLD:
        return False, True
    if not margins or min(margins) < RANK_SCORE_MATERIALITY_THRESHOLD:
        return False, True
    rank_move_material = (
        baseline_top.rank == 1
        or current_top.rank == 1
        or baseline_top.rank <= 3
        or current_top.rank <= 3
    )
    return rank_move_material, False


def _rank_sequence_is_volatile(points: tuple[PortfolioRankTrendPoint, ...]) -> bool:
    symbols = tuple(point.symbol for point in points if point.symbol is not None)
    if len(symbols) < 3:
        return False
    changes = sum(1 for left, right in zip(symbols, symbols[1:], strict=False) if left != right)
    return changes > 1 or (symbols[-1] == symbols[0] and changes > 0)


def _sign(value: float) -> int:
    if value > 0:
        return 1
    if value < 0:
        return -1
    return 0


def _round_optional(value: float | None) -> float | None:
    return None if value is None else round(value, 4)


def _compute_recurring_risk_items(
    snapshots: tuple[PortfolioSnapshot, ...],
    result_confidence_caps: list[str],
) -> tuple[PortfolioRecurringRisk, ...]:
    candidates = _recurring_risk_candidates(snapshots)
    return tuple(
        _build_recurring_risk(snapshots, lens, symbol, result_confidence_caps)
        for lens, symbol in candidates
    )


def _recurring_risk_candidates(snapshots: tuple[PortfolioSnapshot, ...]) -> tuple[tuple[str, str], ...]:
    candidates: set[tuple[str, str]] = set()
    symbols = {
        position.canonical_symbol
        for snapshot in snapshots
        for position in snapshot.positions
    }
    for lens in _NON_RANK_RECURRENCE_LENSES:
        for symbol in symbols:
            candidates.add((lens, symbol))
    for lens, ranking_name in _RANK_RECURRENCE_LENSES.items():
        for snapshot in snapshots:
            top = _top_rank(snapshot.rankings, ranking_name)
            if top is not None:
                candidates.add((lens, top.canonical_symbol))
    return tuple(sorted(candidates))


def _build_recurring_risk(
    snapshots: tuple[PortfolioSnapshot, ...],
    lens: str,
    symbol: str,
    result_confidence_caps: list[str],
) -> PortfolioRecurringRisk:
    observations = tuple(_recurring_observation(snapshot, lens, symbol) for snapshot in snapshots)
    occurrence_indices = tuple(
        index
        for index, observation in enumerate(observations)
        if observation.present
    )
    observed_snapshot_ids = tuple(
        snapshot.snapshot_id
        for snapshot, observation in zip(snapshots, observations, strict=True)
        if observation.present
    )
    occurrence_count = len(observed_snapshot_ids)
    independent_count = len(snapshots)
    active = bool(observations and observations[-1].present)
    rank_churn = any(observation.rank_churn for observation in observations)
    persistent = (
        independent_count >= 3
        and active
        and independent_count > 0
        and occurrence_count / independent_count >= RECURRENCE_PERSISTENCE_RATIO
    )
    status = _recurring_risk_status(
        len(snapshots),
        occurrence_indices,
        occurrence_count,
        active,
        persistent,
        rank_churn,
    )
    limitations = [limitation for observation in observations for limitation in observation.limitations]
    evidence = [evidence for observation in observations for evidence in observation.evidence]
    if status is PortfolioRecurringRiskStatus.RECURRING and independent_count == 2:
        limitations.append("Two independent snapshots can identify recurrence but not persistent risk.")
    elif status is PortfolioRecurringRiskStatus.NEWLY_RECURRING:
        limitations.append("Risk is newly recurring because earlier independent snapshots did not meet severity.")
    elif status is PortfolioRecurringRiskStatus.HISTORICAL_RESOLVED:
        limitations.append("Latest snapshot no longer meets severity; classified as historical/resolved.")
    elif status is PortfolioRecurringRiskStatus.ABSENT:
        limitations.append("Recurrence severity gate was not met in at least two independent snapshots.")
    elif status is PortfolioRecurringRiskStatus.RANK_CHURN:
        limitations.append("Repeated rank label is treated as churn because ranking score margin was too small.")

    confidence_caps = list(result_confidence_caps)
    if _risk_category(lens) == "data_quality":
        confidence_caps.append("data_quality_recurrence:70")
    confidence = _confidence_score_for_snapshots(snapshots, confidence_caps)
    return PortfolioRecurringRisk(
        lens=lens,
        symbol=symbol,
        category=_risk_category(lens),
        status=status,
        recurrence_available=independent_count >= 2,
        active=active and status not in {
            PortfolioRecurringRiskStatus.ABSENT,
            PortfolioRecurringRiskStatus.RANK_CHURN,
        },
        persistent=persistent and status is PortfolioRecurringRiskStatus.PERSISTENT,
        occurrence_count=occurrence_count,
        independent_snapshot_count=independent_count,
        observed_snapshot_ids=observed_snapshot_ids,
        first_observed_snapshot_id=observed_snapshot_ids[0] if observed_snapshot_ids else None,
        latest_observed_snapshot_id=observed_snapshot_ids[-1] if observed_snapshot_ids else None,
        latest_snapshot_id=snapshots[-1].snapshot_id if snapshots else None,
        confidence=confidence,
        data_quality_driven=_risk_category(lens) == "data_quality",
        rank_churn=rank_churn and status is PortfolioRecurringRiskStatus.RANK_CHURN,
        evidence=tuple(_dedupe_strings(evidence)),
        confidence_caps=tuple(_dedupe_strings(confidence_caps)),
        limitations=tuple(_dedupe_strings(limitations)),
    )


def _recurring_risk_status(
    independent_snapshot_count: int,
    occurrence_indices: tuple[int, ...],
    occurrence_count: int,
    active: bool,
    persistent: bool,
    rank_churn: bool,
) -> PortfolioRecurringRiskStatus:
    if independent_snapshot_count < 2:
        return PortfolioRecurringRiskStatus.UNAVAILABLE
    if persistent:
        return PortfolioRecurringRiskStatus.PERSISTENT
    if occurrence_count >= 2 and active:
        if occurrence_indices and occurrence_indices[0] > 0:
            return PortfolioRecurringRiskStatus.NEWLY_RECURRING
        return PortfolioRecurringRiskStatus.RECURRING
    if occurrence_count >= 2 and not active:
        return PortfolioRecurringRiskStatus.HISTORICAL_RESOLVED
    if rank_churn:
        return PortfolioRecurringRiskStatus.RANK_CHURN
    return PortfolioRecurringRiskStatus.ABSENT


def _recurring_observation(
    snapshot: PortfolioSnapshot,
    lens: str,
    symbol: str,
) -> _RecurringRiskObservation:
    if lens in _RANK_RECURRENCE_LENSES:
        return _rank_recurring_observation(snapshot, lens, symbol, _RANK_RECURRENCE_LENSES[lens])
    position = _position_by_symbol(snapshot, symbol)
    if position is None:
        return _RecurringRiskObservation(False, limitations=(f"{symbol} was not present in the snapshot.",))
    if lens == "negative_pnl_drag":
        return _severity_observation(
            _negative_pnl_drag_is_severe(snapshot, position),
            f"{symbol} negative PnL drag met severity.",
            f"{symbol} negative PnL drag did not meet severity.",
        )
    if lens == "support_pressure":
        return _severity_observation(
            _support_pressure_is_severe(position),
            f"{symbol} support pressure met severity.",
            f"{symbol} support pressure did not meet severity.",
        )
    if lens == "technical_weakness":
        return _severity_observation(
            _technical_weakness_is_severe(position),
            f"{symbol} technical weakness met severity.",
            f"{symbol} technical weakness did not meet severity.",
        )
    if lens == "confidence_weakness":
        return _severity_observation(
            _confidence_weakness_is_severe(position),
            f"{symbol} confidence weakness met severity.",
            f"{symbol} confidence weakness did not meet severity.",
        )
    if lens == "data_quality_recurrence":
        return _severity_observation(
            _data_quality_recurrence_is_severe(snapshot, position),
            f"{symbol} data-quality recurrence met severity.",
            f"{symbol} data-quality recurrence did not meet severity.",
        )
    return _RecurringRiskObservation(False, limitations=(f"{lens} recurrence lens is unavailable.",))


def _rank_recurring_observation(
    snapshot: PortfolioSnapshot,
    lens: str,
    symbol: str,
    ranking_name: PortfolioSnapshotRankName,
) -> _RecurringRiskObservation:
    top = _top_rank(snapshot.rankings, ranking_name)
    if top is None or top.canonical_symbol != symbol:
        return _RecurringRiskObservation(False)
    margin = _top_rank_score_margin(snapshot.rankings, ranking_name)
    if margin is None:
        return _RecurringRiskObservation(
            False,
            limitations=(f"{lens} rank score margin is unavailable.",),
        )
    if margin < RANK_SCORE_MATERIALITY_THRESHOLD:
        return _RecurringRiskObservation(
            False,
            rank_churn=True,
            limitations=(f"{lens} rank score margin is below materiality.",),
        )
    position = _position_by_symbol(snapshot, symbol)
    if position is None:
        return _RecurringRiskObservation(False, limitations=(f"{symbol} rank holder was missing from positions.",))
    severity = _rank_lens_severity(snapshot, position, lens)
    if not severity:
        return _RecurringRiskObservation(
            False,
            limitations=(f"{lens} repeated rank label did not meet severity gate.",),
        )
    return _RecurringRiskObservation(
        True,
        evidence=(f"{lens}:{symbol}:rank=1:margin={margin:.4f}",),
    )


def _rank_lens_severity(snapshot: PortfolioSnapshot, position: PortfolioSnapshotPosition, lens: str) -> bool:
    if lens == "attention_first":
        return position.attention_score is not None and position.attention_score >= ATTENTION_RECURRENCE_THRESHOLD
    if lens == "biggest_damage":
        return _negative_pnl_drag_is_severe(snapshot, position)
    if lens == "closest_to_support":
        return _support_pressure_is_severe(position)
    if lens == "weakest_technical":
        return _technical_weakness_is_severe(position)
    if lens == "largest_exposure":
        return _largest_exposure_is_severe(snapshot, position)
    return False


def _top_rank_score_margin(
    rankings: tuple[PortfolioSnapshotRanking, ...],
    ranking_name: PortfolioSnapshotRankName,
) -> float | None:
    candidates = sorted(
        (ranking for ranking in rankings if ranking.ranking_name is ranking_name),
        key=lambda ranking: (ranking.rank, ranking.canonical_symbol),
    )
    if len(candidates) < 2:
        return None
    return abs(candidates[0].score - candidates[1].score)


def _severity_observation(
    severe: bool,
    evidence: str,
    limitation: str,
) -> _RecurringRiskObservation:
    if severe:
        return _RecurringRiskObservation(True, evidence=(evidence,))
    return _RecurringRiskObservation(False, limitations=(limitation,))


def _negative_pnl_drag_is_severe(snapshot: PortfolioSnapshot, position: PortfolioSnapshotPosition) -> bool:
    if position.broker_pnl is None:
        return False
    if position.broker_pnl_pct is not None and position.broker_pnl_pct <= -2.0:
        return True
    if snapshot.total_market_value is not None and snapshot.total_market_value > 0:
        return position.broker_pnl < 0 and abs(position.broker_pnl) >= snapshot.total_market_value * 0.0025
    return False


def _support_pressure_is_severe(position: PortfolioSnapshotPosition) -> bool:
    return position.support_distance_pct is not None and position.support_distance_pct <= SUPPORT_PRESSURE_THRESHOLD


def _technical_weakness_is_severe(position: PortfolioSnapshotPosition) -> bool:
    return position.technical_score is not None and position.technical_score <= TECHNICAL_WEAKNESS_THRESHOLD


def _confidence_weakness_is_severe(position: PortfolioSnapshotPosition) -> bool:
    return (
        position.confidence_score <= CONFIDENCE_WEAKNESS_THRESHOLD
        or position.confidence_band.lower() in {"low", "unavailable"}
    )


def _data_quality_recurrence_is_severe(
    snapshot: PortfolioSnapshot,
    position: PortfolioSnapshotPosition,
) -> bool:
    stale_freshness = position.freshness in {
        Freshness.STALE_CACHE,
        Freshness.HISTORICAL_ONLY,
        Freshness.UNAVAILABLE,
    }
    quality_score = (
        position.data_quality_score is not None
        and position.data_quality_score >= DATA_QUALITY_RECURRENCE_THRESHOLD
    )
    source_mismatch = position.pnl_source not in {"broker_reported", "unavailable"}
    return (
        _position_is_top_ranked_or_exposure(snapshot, position)
        and (stale_freshness or quality_score or source_mismatch or bool(position.data_quality_flags))
    )


def _position_is_top_ranked_or_exposure(
    snapshot: PortfolioSnapshot,
    position: PortfolioSnapshotPosition,
) -> bool:
    if position.market_value is not None:
        market_values = [
            other.market_value
            for other in snapshot.positions
            if other.market_value is not None
        ]
        if market_values and position.market_value >= max(market_values):
            return True
    for ranking_name in PortfolioSnapshotRankName:
        top = _top_rank(snapshot.rankings, ranking_name)
        if top is not None and top.canonical_symbol == position.canonical_symbol:
            return True
    return False


def _largest_exposure_is_severe(snapshot: PortfolioSnapshot, position: PortfolioSnapshotPosition) -> bool:
    if position.market_value is None or snapshot.total_market_value is None or snapshot.total_market_value <= 0:
        return False
    equal_weight = 100.0 / max(1, snapshot.position_count)
    threshold = max(25.0, 1.5 * equal_weight)
    weight_pct = position.market_value / snapshot.total_market_value * 100.0
    return weight_pct >= threshold


def _risk_category(lens: str) -> str:
    if lens in {"negative_pnl_drag", "biggest_damage"}:
        return "market"
    if lens in {"closest_to_support", "support_pressure"}:
        return "risk"
    if lens in {"weakest_technical", "technical_weakness"}:
        return "technical"
    if lens == "largest_exposure":
        return "exposure"
    if lens == "data_quality_recurrence":
        return "data_quality"
    if lens == "confidence_weakness":
        return "confidence"
    return "rank"


def _confidence_score_for_snapshots(
    snapshots: tuple[PortfolioSnapshot, ...],
    confidence_caps: Iterable[str],
) -> int:
    if not snapshots:
        return 0
    score = min(min(snapshot.portfolio_confidence for snapshot in snapshots), 80)
    for cap in confidence_caps:
        parsed = _confidence_cap_value(cap)
        if parsed is not None:
            score = min(score, parsed)
    return score


def _confidence_cap_value(cap: str) -> int | None:
    if ":" not in cap:
        return None
    try:
        return int(cap.rsplit(":", 1)[1])
    except ValueError:
        return None


def _change_explanation_result(
    *,
    window: PortfolioTrendWindowSelection,
    compatibility: PortfolioPI3CompatibilityValidation,
    subject: str,
    trend_result: PortfolioTrendResult,
    direction: PortfolioChangeExplanationDirection,
    explanation_scope: PortfolioChangeExplanationScope,
    result_available: bool,
    explanation_available: bool,
    confidence_caps: list[str],
    limitations: list[str],
    all_metric_evidence: tuple[PortfolioChangeMetricEvidence, ...] = (),
    material_metrics: tuple[PortfolioChangeMetricEvidence, ...] = (),
    rank_confirmations: tuple[str, ...] = (),
    rank_conflicts: tuple[str, ...] = (),
    recurring_risk_confirmations: tuple[str, ...] = (),
    recurring_risk_conflicts: tuple[str, ...] = (),
    broad_interpretive_movement: bool = False,
    material_metric_count: int = 0,
    strong_single_metric: bool = False,
    coverage_driven: bool = False,
    pnl_source_mismatch: bool = False,
) -> PortfolioChangeExplanationResult:
    confidence = _confidence_score_for_snapshots(_independent_snapshots_for_result(trend_result), confidence_caps)
    return PortfolioChangeExplanationResult(
        window=window,
        compatibility=compatibility,
        subject=subject,
        result_available=result_available,
        explanation_available=explanation_available,
        direction=direction,
        explanation_scope=explanation_scope,
        snapshot_ids=trend_result.snapshot_ids,
        independent_snapshot_ids=trend_result.independent_snapshot_ids,
        material_metrics=material_metrics,
        all_metric_evidence=all_metric_evidence,
        rank_confirmations=tuple(_dedupe_strings(rank_confirmations)),
        rank_conflicts=tuple(_dedupe_strings(rank_conflicts)),
        recurring_risk_confirmations=tuple(_dedupe_strings(recurring_risk_confirmations)),
        recurring_risk_conflicts=tuple(_dedupe_strings(recurring_risk_conflicts)),
        broad_interpretive_movement=broad_interpretive_movement,
        material_metric_count=material_metric_count,
        strong_single_metric=strong_single_metric,
        coverage_driven=coverage_driven,
        pnl_source_mismatch=pnl_source_mismatch,
        confidence=confidence,
        confidence_caps=tuple(_dedupe_strings(confidence_caps)),
        limitations=tuple(_dedupe_strings(limitations)),
    )


def _change_metric_evidence(
    trend_result: PortfolioTrendResult,
    subject: str,
) -> tuple[PortfolioChangeMetricEvidence, ...]:
    if subject == "portfolio":
        trends = (trend_result.health_trend,) if trend_result.health_trend is not None else ()
    else:
        trends = tuple(trend for trend in trend_result.metric_trends if trend.subject == subject)
    evidence = []
    for trend in trends:
        if trend is None or not trend.delta_available:
            continue
        contribution = _metric_contribution(trend)
        evidence.append(
            PortfolioChangeMetricEvidence(
                metric_name=trend.metric_name,
                subject=trend.subject,
                direction=trend.direction,
                contribution=contribution,
                material=trend.material,
                coverage_driven=trend.coverage_driven or trend.metric_name in _EXPLANATION_COVERAGE_METRICS,
                baseline_value=trend.baseline_value,
                current_value=trend.current_value,
                delta=trend.delta,
                threshold=trend.threshold,
                limitations=trend.limitations,
            )
        )
    return tuple(evidence)


def _metric_contribution(trend: PortfolioMetricTrend) -> str:
    if trend.direction is PortfolioTrendDirection.COVERAGE_DRIVEN or trend.coverage_driven:
        return "coverage"
    if trend.direction is PortfolioTrendDirection.IMPROVING:
        return "improvement"
    if trend.direction is PortfolioTrendDirection.DETERIORATING:
        return "deterioration"
    if trend.delta is None or trend.delta == 0:
        return "neutral"
    sign = _sign(trend.delta)
    if trend.metric_name in _EXPLANATION_COVERAGE_METRICS:
        return "coverage"
    if trend.metric_name in _LOWER_IS_BETTER_METRICS:
        return "improvement" if sign < 0 else "deterioration"
    if trend.metric_name in _NEUTRAL_METRICS:
        return "neutral"
    return "improvement" if sign > 0 else "deterioration"


def _classify_change_explanation(
    material_metrics: tuple[PortfolioChangeMetricEvidence, ...],
) -> tuple[
    PortfolioChangeExplanationDirection,
    PortfolioChangeExplanationScope,
    bool,
    bool,
    bool,
    tuple[str, ...],
]:
    limitations: list[str] = []
    market_metrics = tuple(metric for metric in material_metrics if not metric.coverage_driven)
    coverage_metrics = tuple(metric for metric in material_metrics if metric.coverage_driven)
    improving = tuple(metric for metric in market_metrics if metric.contribution == "improvement")
    deteriorating = tuple(metric for metric in market_metrics if metric.contribution == "deterioration")

    if not material_metrics:
        limitations.append("No material change was detected under the configured thresholds.")
        return (
            PortfolioChangeExplanationDirection.NO_MATERIAL_CHANGE,
            PortfolioChangeExplanationScope.NO_MATERIAL_CHANGE,
            False,
            False,
            False,
            tuple(limitations),
        )
    if not market_metrics and coverage_metrics:
        limitations.append("Material movement is coverage-driven, not market-driven.")
        return (
            PortfolioChangeExplanationDirection.COVERAGE_DRIVEN,
            PortfolioChangeExplanationScope.COVERAGE_DRIVEN,
            False,
            False,
            True,
            tuple(limitations),
        )
    if improving and deteriorating:
        limitations.append("Mixed signals prevent a forced improvement or deterioration explanation.")
        return (
            PortfolioChangeExplanationDirection.MIXED,
            PortfolioChangeExplanationScope.MIXED,
            False,
            False,
            False,
            tuple(limitations),
        )

    directional = improving or deteriorating
    if not directional:
        limitations.append("Material movement is not directionally interpretable.")
        return (
            PortfolioChangeExplanationDirection.NO_MATERIAL_CHANGE,
            PortfolioChangeExplanationScope.NO_MATERIAL_CHANGE,
            False,
            False,
            False,
            tuple(limitations),
        )
    strong_single = len(directional) == 1 and _strong_single_metric(directional[0])
    broad = len(directional) >= 2 or strong_single
    direction = (
        PortfolioChangeExplanationDirection.IMPROVEMENT
        if improving
        else PortfolioChangeExplanationDirection.DETERIORATION
    )
    scope = (
        PortfolioChangeExplanationScope.BROAD_INTERPRETIVE
        if broad
        else PortfolioChangeExplanationScope.METRIC_SPECIFIC
    )
    if scope is PortfolioChangeExplanationScope.METRIC_SPECIFIC:
        limitations.append("Single material metric supports metric-specific explanation only.")
    return direction, scope, broad, strong_single, False, tuple(limitations)


def _strong_single_metric(metric: PortfolioChangeMetricEvidence) -> bool:
    if metric.delta is None or metric.threshold is None or metric.threshold <= 0:
        return False
    return abs(metric.delta) >= metric.threshold * 2.0 and metric.metric_name not in {"broker_pnl", "broker_pnl_pct"}


def _rank_explanation_context(
    trend_result: PortfolioTrendResult,
    subject: str,
    material_metrics: tuple[PortfolioChangeMetricEvidence, ...],
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    direction = _dominant_market_direction(material_metrics)
    if direction is None:
        return (), ()
    confirmations: list[str] = []
    conflicts: list[str] = []
    for rank in trend_result.rank_trends:
        if rank.ranking_name not in _RISK_RANK_NAMES or not rank.material:
            continue
        if rank.current_symbol == subject and direction == "deterioration":
            confirmations.append(rank.ranking_name.value)
        elif rank.baseline_symbol == subject and rank.current_symbol != subject and direction == "deterioration":
            conflicts.append(rank.ranking_name.value)
        elif rank.baseline_symbol == subject and rank.current_symbol != subject and direction == "improvement":
            confirmations.append(rank.ranking_name.value)
        elif rank.current_symbol == subject and direction == "improvement":
            conflicts.append(rank.ranking_name.value)
    return tuple(confirmations), tuple(conflicts)


def _recurring_explanation_context(
    recurring_result: PortfolioRecurringRiskResult,
    subject: str,
    material_metrics: tuple[PortfolioChangeMetricEvidence, ...],
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    direction = _dominant_market_direction(material_metrics)
    if direction is None:
        return (), ()
    confirmations: list[str] = []
    conflicts: list[str] = []
    active_statuses = {
        PortfolioRecurringRiskStatus.RECURRING,
        PortfolioRecurringRiskStatus.PERSISTENT,
        PortfolioRecurringRiskStatus.NEWLY_RECURRING,
    }
    resolved_statuses = {PortfolioRecurringRiskStatus.HISTORICAL_RESOLVED, PortfolioRecurringRiskStatus.ABSENT}
    for risk in recurring_result.risks:
        if risk.symbol != subject or risk.data_quality_driven:
            continue
        if risk.status in active_statuses and direction == "deterioration":
            confirmations.append(risk.lens)
        elif risk.status in resolved_statuses and direction == "deterioration":
            conflicts.append(risk.lens)
        elif risk.status in resolved_statuses and direction == "improvement":
            confirmations.append(risk.lens)
        elif risk.status in active_statuses and direction == "improvement":
            conflicts.append(risk.lens)
    return tuple(confirmations), tuple(conflicts)


def _dominant_market_direction(
    material_metrics: tuple[PortfolioChangeMetricEvidence, ...],
) -> str | None:
    market_metrics = tuple(metric for metric in material_metrics if not metric.coverage_driven)
    improving = any(metric.contribution == "improvement" for metric in market_metrics)
    deteriorating = any(metric.contribution == "deterioration" for metric in market_metrics)
    if improving == deteriorating:
        return None
    return "improvement" if improving else "deterioration"


def _pnl_source_mismatch(trend_result: PortfolioTrendResult, subject: str) -> bool:
    snapshots = _independent_snapshots_for_result(trend_result)
    if subject == "portfolio" or len(snapshots) < 2:
        return False
    baseline = _position_by_symbol(snapshots[0], subject)
    current = _position_by_symbol(snapshots[-1], subject)
    if baseline is None or current is None:
        return False
    return baseline.pnl_source != current.pnl_source


def _data_quality_change_limitations(
    trend_result: PortfolioTrendResult,
    subject: str,
) -> tuple[str, ...]:
    if subject == "portfolio":
        return ()
    snapshots = _independent_snapshots_for_result(trend_result)
    if len(snapshots) < 2:
        return ()
    positions = tuple(
        position
        for position in (
            _position_by_symbol(snapshots[0], subject),
            _position_by_symbol(snapshots[-1], subject),
        )
        if position is not None
    )
    limitations = []
    if any(
        position.freshness in {Freshness.STALE_CACHE, Freshness.HISTORICAL_ONLY, Freshness.UNAVAILABLE}
        for position in positions
    ):
        limitations.append("Data-quality or freshness limitations affect the explanation.")
    if any((position.data_quality_score or 0.0) >= DATA_QUALITY_RECURRENCE_THRESHOLD for position in positions):
        limitations.append("Data-quality score limitations affect the explanation.")
    return tuple(limitations)


def _independent_snapshots_for_result(trend_result: PortfolioTrendResult) -> tuple[PortfolioSnapshot, ...]:
    independent_ids = set(trend_result.independent_snapshot_ids)
    if not independent_ids:
        return ()
    return tuple(snapshot for snapshot in trend_result.window.snapshots if snapshot.snapshot_id in independent_ids)


def _pnl_component(snapshot: PortfolioSnapshot) -> PortfolioHealthComponent:
    weight = _HEALTH_COMPONENT_WEIGHTS["pnl_contribution_quality"]
    if snapshot.total_market_value is None or snapshot.total_market_value <= 0:
        return _unavailable_component(
            "pnl_contribution_quality",
            "PnL and contribution quality",
            weight,
            "market",
            "PnL health component unavailable because total market value is unavailable.",
        )
    broker_pnls = [position.broker_pnl for position in snapshot.positions if position.broker_pnl is not None]
    if not broker_pnls:
        return _unavailable_component(
            "pnl_contribution_quality",
            "PnL and contribution quality",
            weight,
            "market",
            "PnL health component unavailable because broker-reported PnL is unavailable.",
        )
    pnl_pct = (sum(broker_pnls) / snapshot.total_market_value) * 100.0
    score = _clamp(70.0 + (pnl_pct * 6.0))
    return _component(
        "pnl_contribution_quality",
        "PnL and contribution quality",
        score,
        weight,
        "market",
        evidence=(f"broker_pnl_pct={pnl_pct:.4f}",),
    )


def _concentration_component(snapshot: PortfolioSnapshot) -> PortfolioHealthComponent:
    weight = _HEALTH_COMPONENT_WEIGHTS["concentration_exposure_pressure"]
    market_values = [position.market_value for position in snapshot.positions if position.market_value is not None]
    total_market_value = sum(market_values)
    if not snapshot.positions or total_market_value <= 0:
        return _unavailable_component(
            "concentration_exposure_pressure",
            "Concentration and exposure pressure",
            weight,
            "exposure",
            "Concentration health component unavailable because market values are unavailable.",
        )
    largest_weight = max((value or 0.0) / total_market_value * 100.0 for value in market_values)
    equal_weight = 100.0 / len(snapshot.positions)
    concentration_threshold = max(25.0, 1.5 * equal_weight)
    excess = max(0.0, largest_weight - concentration_threshold)
    score = 85.0 if excess == 0.0 else _clamp(85.0 - (excess * 2.0))
    return _component(
        "concentration_exposure_pressure",
        "Concentration and exposure pressure",
        score,
        weight,
        "exposure",
        evidence=(f"largest_weight_pct={largest_weight:.4f}", f"threshold={concentration_threshold:.4f}"),
    )


def _technical_component(snapshot: PortfolioSnapshot) -> PortfolioHealthComponent:
    weight = _HEALTH_COMPONENT_WEIGHTS["technical_structure"]
    scored_positions = [position for position in snapshot.positions if position.technical_score is not None]
    if not scored_positions:
        return _unavailable_component(
            "technical_structure",
            "Technical structure",
            weight,
            "technical",
            "Technical health component unavailable because technical scores are unavailable.",
        )
    score = _weighted_average(
        tuple((float(position.technical_score or 0), position.market_value) for position in scored_positions)
    )
    return _component(
        "technical_structure",
        "Technical structure",
        _clamp(score),
        weight,
        "technical",
        evidence=(f"positions_with_technical={len(scored_positions)}",),
    )


def _support_component(snapshot: PortfolioSnapshot) -> PortfolioHealthComponent:
    weight = _HEALTH_COMPONENT_WEIGHTS["support_downside_pressure"]
    scored_positions = [position for position in snapshot.positions if position.support_distance_pct is not None]
    if not scored_positions:
        return _unavailable_component(
            "support_downside_pressure",
            "Support proximity and downside pressure",
            weight,
            "risk",
            "Support health component unavailable because support distance is unavailable.",
        )
    score = _weighted_average(
        tuple((_support_distance_score(position.support_distance_pct or 0.0), position.market_value) for position in scored_positions)
    )
    return _component(
        "support_downside_pressure",
        "Support proximity and downside pressure",
        _clamp(score),
        weight,
        "risk",
        evidence=(f"positions_with_support_distance={len(scored_positions)}",),
    )


def _recurring_trend_component() -> PortfolioHealthComponent:
    weight = _HEALTH_COMPONENT_WEIGHTS["recurring_trend_persistence"]
    return _unavailable_component(
        "recurring_trend_persistence",
        "Recurring risk and trend persistence",
        weight,
        "risk",
        "Recurring-risk and trend-persistence health component is unavailable in PI-3 Phase 2.",
    )


def _confidence_data_component(snapshot: PortfolioSnapshot) -> PortfolioHealthComponent:
    weight = _HEALTH_COMPONENT_WEIGHTS["confidence_data_quality"]
    if not snapshot.positions:
        return _unavailable_component(
            "confidence_data_quality",
            "Confidence and data quality",
            weight,
            "coverage",
            "Confidence/data health component unavailable because positions are unavailable.",
            coverage_driven=True,
        )
    freshness_scores = [_freshness_score(position.freshness) for position in snapshot.positions]
    confidence_scores = [position.confidence_score for position in snapshot.positions]
    quality_risk_scores = [
        position.data_quality_score
        for position in snapshot.positions
        if position.data_quality_score is not None
    ]
    freshness_average = sum(freshness_scores) / len(freshness_scores)
    confidence_average = sum(confidence_scores) / len(confidence_scores)
    quality_score = 100.0
    if quality_risk_scores:
        quality_score = 100.0 - min(100.0, sum(quality_risk_scores) / len(quality_risk_scores))
    score = (freshness_average * 0.35) + (confidence_average * 0.45) + (quality_score * 0.20)
    return _component(
        "confidence_data_quality",
        "Confidence and data quality",
        _clamp(score),
        weight,
        "coverage",
        coverage_driven=True,
        evidence=(f"coverage_pct={_coverage_pct(snapshot.positions):.4f}",),
    )


def _diversification_component(snapshot: PortfolioSnapshot) -> PortfolioHealthComponent:
    weight = _HEALTH_COMPONENT_WEIGHTS["diversification_correlation"]
    return _unavailable_component(
        "diversification_correlation",
        "Diversification and correlation pressure",
        weight,
        "exposure",
        "Diversification/correlation component unavailable because correlation cluster fields are unavailable.",
    )


def _component(
    name: str,
    label: str,
    score: float,
    weight: float,
    category: str,
    *,
    coverage_driven: bool = False,
    evidence: tuple[str, ...] = (),
) -> PortfolioHealthComponent:
    return PortfolioHealthComponent(
        name=name,
        label=label,
        score=round(_clamp(score), 4),
        weight=weight,
        category=category,
        available=True,
        coverage_driven=coverage_driven,
        effective_score=round(_clamp(score), 4),
        evidence=evidence,
    )


def _unavailable_component(
    name: str,
    label: str,
    weight: float,
    category: str,
    limitation: str,
    *,
    coverage_driven: bool = False,
) -> PortfolioHealthComponent:
    return PortfolioHealthComponent(
        name=name,
        label=label,
        score=None,
        weight=weight,
        category=category,
        available=False,
        coverage_driven=coverage_driven,
        effective_score=UNKNOWN_HEALTH_COMPONENT_SCORE,
        limitations=(limitation,),
    )


def _with_weighted_score(
    component: PortfolioHealthComponent,
    total_weight: float,
) -> PortfolioHealthComponent:
    if component.effective_score is None or total_weight <= 0:
        return component
    weighted_score = component.effective_score * component.weight / total_weight
    return PortfolioHealthComponent(
        name=component.name,
        label=component.label,
        score=component.score,
        weight=component.weight,
        category=component.category,
        available=component.available,
        coverage_driven=component.coverage_driven,
        effective_score=component.effective_score,
        weighted_score=round(weighted_score, 4),
        evidence=component.evidence,
        limitations=component.limitations,
    )


def _weighted_average(values: tuple[tuple[float, float | None], ...]) -> float:
    weighted = [(score, weight) for score, weight in values if weight is not None and weight > 0]
    if weighted:
        total_weight = sum(weight for _, weight in weighted)
        return sum(score * weight for score, weight in weighted) / total_weight
    return sum(score for score, _ in values) / len(values)


def _support_distance_score(distance_pct: float) -> float:
    if distance_pct <= 0.0:
        return 0.0
    if distance_pct <= 3.0:
        return 15.0 + (distance_pct / 3.0 * 20.0)
    if distance_pct <= 7.0:
        return 35.0 + ((distance_pct - 3.0) / 4.0 * 25.0)
    if distance_pct <= 15.0:
        return 60.0 + ((distance_pct - 7.0) / 8.0 * 30.0)
    return 100.0


def _freshness_score(freshness: Freshness) -> float:
    scores = {
        Freshness.REALTIME: 100.0,
        Freshness.DELAYED: 80.0,
        Freshness.RECENT_CACHE: 65.0,
        Freshness.STALE_CACHE: 35.0,
        Freshness.HISTORICAL_ONLY: 25.0,
        Freshness.UNAVAILABLE: 0.0,
    }
    return scores.get(freshness, 0.0)


def _coverage_counts(positions: tuple[PortfolioSnapshotPosition, ...]) -> tuple[int, int]:
    total = len(positions) * 5
    available = 0
    for position in positions:
        available += int(position.market_value is not None)
        available += int(position.broker_pnl is not None)
        available += int(position.support_distance_pct is not None)
        available += int(position.technical_score is not None)
        available += int(position.attention_score is not None)
    return available, total


def _coverage_pct(positions: tuple[PortfolioSnapshotPosition, ...]) -> float:
    available, total = _coverage_counts(positions)
    return (available / total * 100.0) if total else 0.0


def _component_deltas(
    current: PortfolioHealthScore,
    baseline: PortfolioHealthScore,
) -> tuple[PortfolioHealthComponentDelta, ...]:
    current_components = {component.name: component for component in current.components}
    baseline_components = {component.name: component for component in baseline.components}
    deltas = []
    for name in sorted(set(current_components) | set(baseline_components)):
        current_component = current_components.get(name)
        baseline_component = baseline_components.get(name)
        current_score = current_component.score if current_component else None
        baseline_score = baseline_component.score if baseline_component else None
        delta = None if current_score is None or baseline_score is None else current_score - baseline_score
        current_weighted_score = current_component.weighted_score if current_component else None
        baseline_weighted_score = baseline_component.weighted_score if baseline_component else None
        weighted_delta = (
            None
            if current_weighted_score is None or baseline_weighted_score is None
            else current_weighted_score - baseline_weighted_score
        )
        category = (
            current_component.category
            if current_component
            else baseline_component.category if baseline_component else "unknown"
        )
        coverage_driven = bool(
            (current_component and current_component.coverage_driven)
            or (baseline_component and baseline_component.coverage_driven)
        )
        deltas.append(
            PortfolioHealthComponentDelta(
                name=name,
                category=category,
                baseline_score=baseline_score,
                current_score=current_score,
                delta=None if delta is None else round(delta, 4),
                material=delta is not None and abs(delta) >= HEALTH_COMPONENT_MATERIALITY_THRESHOLD,
                coverage_driven=coverage_driven,
                baseline_weighted_score=baseline_weighted_score,
                current_weighted_score=current_weighted_score,
                weighted_delta=None if weighted_delta is None else round(weighted_delta, 4),
            )
        )
    return tuple(deltas)


def _is_coverage_driven(
    current: PortfolioHealthScore,
    baseline: PortfolioHealthScore,
    raw_delta: float,
    component_deltas: tuple[PortfolioHealthComponentDelta, ...],
) -> bool:
    if abs(raw_delta) < 1e-9:
        return False
    weighted_delta_total = sum(
        abs(delta.weighted_delta or 0.0)
        for delta in component_deltas
        if delta.weighted_delta is not None
    )
    coverage_weighted_delta = sum(
        abs(delta.weighted_delta or 0.0)
        for delta in component_deltas
        if delta.weighted_delta is not None
        and (delta.coverage_driven or delta.category in _COVERAGE_CATEGORIES)
    )
    if weighted_delta_total > 0 and coverage_weighted_delta / weighted_delta_total >= 0.5:
        return True
    raw_delta_total = sum(abs(delta.delta or 0.0) for delta in component_deltas)
    coverage_raw_delta = sum(
        abs(delta.delta or 0.0)
        for delta in component_deltas
        if delta.coverage_driven or delta.category in _COVERAGE_CATEGORIES
    )
    if (
        weighted_delta_total <= 0
        and raw_delta_total > 0
        and coverage_raw_delta / raw_delta_total >= 0.5
    ):
        return True
    if abs(current.coverage_pct - baseline.coverage_pct) >= COVERAGE_PCT_MATERIALITY_THRESHOLD:
        return True
    if (
        abs(current.available_field_count - baseline.available_field_count)
        >= COVERAGE_FIELD_COUNT_MATERIALITY_THRESHOLD
    ):
        return True
    return False


def _band_change_hysteresis_confirmed(baseline_score: float, current_score: float) -> bool:
    if current_score > baseline_score:
        boundary = _crossed_upper_boundary(baseline_score, current_score)
        return boundary is None or current_score >= boundary + HEALTH_BAND_HYSTERESIS_MARGIN
    boundary = _crossed_lower_boundary(baseline_score, current_score)
    return boundary is None or current_score <= boundary - HEALTH_BAND_HYSTERESIS_MARGIN


def _crossed_upper_boundary(baseline_score: float, current_score: float) -> float | None:
    for boundary in (40.0, 60.0, 75.0):
        if baseline_score < boundary <= current_score:
            return boundary
    return None


def _crossed_lower_boundary(baseline_score: float, current_score: float) -> float | None:
    for boundary in (75.0, 60.0, 40.0):
        if current_score < boundary <= baseline_score:
            return boundary
    return None


def _clamp(value: float, minimum: float = 0.0, maximum: float = 100.0) -> float:
    return max(minimum, min(maximum, value))


def _dedupe_strings(values: Iterable[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(value for value in values if value))
