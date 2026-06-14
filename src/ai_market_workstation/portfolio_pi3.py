"""PI-3 portfolio intelligence foundations.

Phase 1 defines request/result contracts, deterministic trend-window selection,
and compatibility validation. Phase 2 adds deterministic portfolio health
scoring and health movement classification. This module intentionally does not
calculate trends, recurring risks, weekly summaries, review workflows, or
formatted responses.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Iterable

from ai_market_workstation.models import (
    Freshness,
    PortfolioHealthComponent,
    PortfolioHealthComponentDelta,
    PortfolioHealthMovement,
    PortfolioHealthMovementDirection,
    PortfolioHealthScore,
    PortfolioPI3CompatibilityValidation,
    PortfolioPI3Request,
    PortfolioPI3VersionMetadata,
    PortfolioSnapshot,
    PortfolioSnapshotPosition,
    PortfolioTrendWindowPolicy,
    PortfolioTrendWindowSelection,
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


class PortfolioPI3WindowSelectionError(ValueError):
    """Raised when a PI-3 trend window request is internally inconsistent."""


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
