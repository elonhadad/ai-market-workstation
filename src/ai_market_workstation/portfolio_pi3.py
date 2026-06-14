"""PI-3 portfolio intelligence scaffolding.

Phase 1 defines request/result contracts, deterministic trend-window selection,
and compatibility validation. It intentionally does not calculate trends,
health scores, recurring risks, or formatted responses.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Iterable

from ai_market_workstation.models import (
    PortfolioPI3CompatibilityValidation,
    PortfolioPI3Request,
    PortfolioPI3VersionMetadata,
    PortfolioSnapshot,
    PortfolioTrendWindowPolicy,
    PortfolioTrendWindowSelection,
)

PORTFOLIO_PI3_VERSION = "pi-3"
PORTFOLIO_TREND_WINDOW_POLICY_VERSION = "portfolio_trend_window_v1"
PORTFOLIO_PI3_COMPATIBILITY_MODEL_VERSION = "portfolio_pi3_compatibility_v1"
PORTFOLIO_MATERIALITY_MODEL_VERSION = "portfolio_materiality_v1"


class PortfolioPI3WindowSelectionError(ValueError):
    """Raised when a PI-3 trend window request is internally inconsistent."""


def default_pi3_version_metadata() -> PortfolioPI3VersionMetadata:
    return PortfolioPI3VersionMetadata(
        pi_version=PORTFOLIO_PI3_VERSION,
        trend_window_policy_version=PORTFOLIO_TREND_WINDOW_POLICY_VERSION,
        compatibility_model_version=PORTFOLIO_PI3_COMPATIBILITY_MODEL_VERSION,
        materiality_model_version=PORTFOLIO_MATERIALITY_MODEL_VERSION,
        health_score_version=None,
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
    health_movement_available = False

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
