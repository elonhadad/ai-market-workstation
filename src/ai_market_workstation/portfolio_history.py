"""PI-2 portfolio snapshot capture builder."""

from __future__ import annotations

import os
from datetime import UTC, date, datetime, timedelta

from ai_market_workstation.confidence import confidence_band
from ai_market_workstation.market_session import classify_et_time, to_eastern, to_israel
from ai_market_workstation.models import (
    ComparisonConfidence,
    PortfolioComparisonBaseline,
    PortfolioComparisonRequest,
    PortfolioComparisonResult,
    PortfolioAnalysisResult,
    PortfolioPositionChangeStatus,
    PortfolioScope,
    PortfolioSnapshot,
    PortfolioSnapshotPosition,
    PortfolioSnapshotRanking,
    PortfolioSnapshotRankName,
    PortfolioSnapshotVersionMetadata,
    PositionChange,
    RankingChange,
    SnapshotKind,
)
from ai_market_workstation.portfolio import (
    PNL_SOURCE_BROKER,
    PNL_SOURCE_ESTIMATED,
    attention_first_score,
    data_quality_risk_score,
)
from ai_market_workstation.storage.portfolio_history import PortfolioHistoryStore

PORTFOLIO_SNAPSHOT_SCHEMA_VERSION = 1
PORTFOLIO_HISTORY_ENGINE_VERSION = "portfolio_engine_v1"
PORTFOLIO_CONFIDENCE_MODEL_VERSION = "portfolio_confidence_v1"
PORTFOLIO_PI_VERSION = "pi-2"
PORTFOLIO_RANKING_VERSION = "pi1_ranking_v1"
DEFAULT_PORTFOLIO_SCOPE_ID = "default_portfolio"
DEFAULT_POSITION_CURRENCY = "USD"
DEFAULT_SECURITY_TYPE = "STK"


class PortfolioSnapshotCaptureError(RuntimeError):
    """Raised when a PI-1 portfolio result cannot be captured truthfully."""


def default_portfolio_scope() -> PortfolioScope:
    """Return a local, non-secret portfolio scope for snapshot grouping."""

    scope_id = os.environ.get("MARKET_PORTFOLIO_SCOPE_ID", DEFAULT_PORTFOLIO_SCOPE_ID).strip()
    account_alias_hash = _optional_env("MARKET_PORTFOLIO_ACCOUNT_ALIAS_HASH")
    label = _optional_env("MARKET_PORTFOLIO_SCOPE_LABEL")
    return PortfolioScope(
        portfolio_scope_id=scope_id or DEFAULT_PORTFOLIO_SCOPE_ID,
        account_alias_hash=account_alias_hash,
        label=label,
    )


def build_portfolio_snapshot(
    result: PortfolioAnalysisResult,
    *,
    scope: PortfolioScope | None = None,
    snapshot_kind: SnapshotKind = SnapshotKind.CAPTURE,
    review_note: str | None = None,
    now: datetime | None = None,
    version: PortfolioSnapshotVersionMetadata | None = None,
) -> PortfolioSnapshot:
    """Convert a current-state PI-1 result into a persistable PI-2 snapshot."""

    if not result.positions_available:
        raise PortfolioSnapshotCaptureError(
            "Portfolio snapshot capture failed closed because PI-1 portfolio positions are unavailable."
        )
    if snapshot_kind is SnapshotKind.REVIEW and not (review_note or "").strip():
        raise PortfolioSnapshotCaptureError("Review snapshots require a review_note.")

    captured_at = (now or datetime.now(UTC)).astimezone(UTC).replace(microsecond=0)
    captured_et = to_eastern(captured_at)
    captured_israel = to_israel(captured_at)
    positions = tuple(_snapshot_position(assessment) for assessment in result.assessments)
    rankings = _snapshot_rankings(result)

    return PortfolioSnapshot(
        snapshot_id=None,
        scope=scope or default_portfolio_scope(),
        snapshot_kind=snapshot_kind,
        review_note=review_note.strip() if review_note else None,
        captured_at_utc=_iso_utc(captured_at),
        captured_at_israel=captured_israel.isoformat(),
        market_date_et=captured_et.date().isoformat(),
        market_session=classify_et_time(captured_et).value,
        source="portfolio_analysis",
        positions_provider=result.positions_provider,
        positions_freshness=result.positions_freshness,
        positions_timestamp=result.positions_timestamp,
        position_count=len(positions),
        total_market_value=_sum_optional(position.market_value for position in positions),
        total_broker_reported_pnl=_sum_optional(position.broker_pnl for position in positions),
        total_estimated_pnl=_estimated_pnl_total(result),
        portfolio_confidence=result.confidence.final_score,
        confidence_band=result.confidence.band,
        version=version or default_version_metadata(),
        limitations=result.limitations,
        positions=positions,
        rankings=rankings,
    )


def capture_portfolio_snapshot(
    result: PortfolioAnalysisResult,
    store: PortfolioHistoryStore,
    *,
    scope: PortfolioScope | None = None,
    snapshot_kind: SnapshotKind = SnapshotKind.CAPTURE,
    review_note: str | None = None,
    now: datetime | None = None,
    version: PortfolioSnapshotVersionMetadata | None = None,
    initialize_database: bool = True,
) -> int:
    """Build and persist a PI-2 snapshot through the storage helper."""

    snapshot = build_portfolio_snapshot(
        result,
        scope=scope,
        snapshot_kind=snapshot_kind,
        review_note=review_note,
        now=now,
        version=version,
    )
    if initialize_database:
        store.initialize_database()
    return store.insert_snapshot(snapshot)


def compare_portfolio_history(
    store: PortfolioHistoryStore,
    request: PortfolioComparisonRequest,
) -> PortfolioComparisonResult:
    current = (
        store.get_snapshot_by_id(request.current_snapshot_id)
        if request.current_snapshot_id is not None
        else store.get_latest_snapshot(request.portfolio_scope_id)
    )
    if current is None:
        return _comparison_unavailable(
            request,
            current=None,
            baseline=None,
            comparison_interval=_baseline_policy(request).value,
            message="No current portfolio snapshot exists for the requested scope.",
            snapshot_count_used=0,
        )
    if current.scope.portfolio_scope_id != request.portfolio_scope_id:
        return _comparison_unavailable(
            request,
            current=current,
            baseline=None,
            comparison_interval=_baseline_policy(request).value,
            message="Current snapshot scope does not match the requested portfolio scope.",
            snapshot_count_used=1,
        )

    baseline, interval = _load_baseline_snapshot(store, request, current)
    if baseline is None:
        return _comparison_unavailable(
            request,
            current=current,
            baseline=None,
            comparison_interval=interval,
            message=f"No baseline snapshot exists for {interval}.",
            snapshot_count_used=1,
        )
    return compare_portfolio_snapshots(
        current=current,
        baseline=baseline,
        request=request,
        comparison_interval=interval,
    )


def compare_portfolio_snapshots(
    *,
    current: PortfolioSnapshot,
    baseline: PortfolioSnapshot,
    request: PortfolioComparisonRequest | None = None,
    comparison_interval: str = "direct",
) -> PortfolioComparisonResult:
    request = request or PortfolioComparisonRequest(
        portfolio_scope_id=current.scope.portfolio_scope_id,
        baseline=PortfolioComparisonBaseline.PREVIOUS,
        current_snapshot_id=current.snapshot_id,
    )
    scope_id = current.scope.portfolio_scope_id
    if baseline.scope.portfolio_scope_id != scope_id:
        return _comparison_unavailable(
            request,
            current=current,
            baseline=baseline,
            comparison_interval=comparison_interval,
            message="Portfolio scope mismatch blocks comparison.",
            snapshot_count_used=2,
        )
    if current.version.snapshot_schema_version != baseline.version.snapshot_schema_version:
        return _comparison_unavailable(
            request,
            current=current,
            baseline=baseline,
            comparison_interval=comparison_interval,
            message="Snapshot schema version mismatch blocks comparison.",
            snapshot_count_used=2,
        )

    limitations, caps = _version_limitations(current, baseline)
    position_changes = _position_changes(current, baseline)
    ranking_changes = _ranking_changes(current, baseline)
    limitations.extend(
        limitation
        for ranking in ranking_changes
        for limitation in ranking.limitations
        if "version mismatch" in limitation.lower()
    )
    confidence = _comparison_confidence(current, baseline, caps=tuple(caps), limitations=tuple(limitations))
    return PortfolioComparisonResult(
        request=request,
        comparable=True,
        portfolio_scope_id=scope_id,
        current_snapshot_id=current.snapshot_id,
        baseline_snapshot_id=baseline.snapshot_id,
        comparison_interval=comparison_interval,
        snapshot_count_used=2,
        current_market_date_et=current.market_date_et,
        baseline_market_date_et=baseline.market_date_et,
        position_changes=position_changes,
        ranking_changes=ranking_changes,
        confidence=confidence,
        limitations=tuple(_dedupe_strings(limitations)),
        summary=(
            f"Compared stored portfolio snapshot {baseline.snapshot_id} "
            f"to {current.snapshot_id} using {comparison_interval}."
        ),
    )


def previous_us_market_date(market_date_et: str) -> str:
    current = date.fromisoformat(market_date_et)
    candidate = current - timedelta(days=1)
    while candidate.weekday() >= 5:
        candidate -= timedelta(days=1)
    return candidate.isoformat()


def default_version_metadata() -> PortfolioSnapshotVersionMetadata:
    return PortfolioSnapshotVersionMetadata(
        snapshot_schema_version=PORTFOLIO_SNAPSHOT_SCHEMA_VERSION,
        engine_version=PORTFOLIO_HISTORY_ENGINE_VERSION,
        confidence_model_version=PORTFOLIO_CONFIDENCE_MODEL_VERSION,
        pi_version=PORTFOLIO_PI_VERSION,
    )


def _snapshot_position(assessment) -> PortfolioSnapshotPosition:
    broker_pnl = assessment.pnl if assessment.pnl_source == PNL_SOURCE_BROKER else None
    broker_pnl_pct = assessment.pnl_pct if assessment.pnl_source == PNL_SOURCE_BROKER else None
    support_distance = assessment.distance_to_support_pct
    technical_score = assessment.technical_score
    attention_score = attention_first_score(assessment)
    data_quality_score = data_quality_risk_score(assessment)
    health_inputs = {
        "attention_score": attention_score,
        "data_quality_score": data_quality_score,
        "support_distance_pct": support_distance,
        "technical_score": float(technical_score) if technical_score is not None else None,
        "broker_pnl_available": 1.0 if broker_pnl is not None else 0.0,
        "market_value_available": 1.0 if assessment.market_value is not None else 0.0,
    }
    return PortfolioSnapshotPosition(
        canonical_symbol=assessment.symbol.upper(),
        provider_symbol=assessment.symbol,
        instrument_id=None,
        currency=DEFAULT_POSITION_CURRENCY,
        security_type=DEFAULT_SECURITY_TYPE,
        quantity=assessment.quantity,
        market_value=assessment.market_value,
        broker_pnl=broker_pnl,
        broker_pnl_pct=broker_pnl_pct,
        pnl_source=assessment.pnl_source,
        support_distance_pct=support_distance,
        support=assessment.support,
        latest_price=assessment.latest_price,
        technical_score=technical_score,
        technical_trend=assessment.technical_trend,
        attention_score=attention_score,
        data_quality_score=data_quality_score,
        health_score_inputs=health_inputs,
        confidence_score=assessment.confidence_score,
        confidence_band=assessment.confidence_band,
        freshness=assessment.freshness,
        data_quality_flags=assessment.data_quality_flags,
        limitations=assessment.limitations,
    )


def _snapshot_rankings(result: PortfolioAnalysisResult) -> tuple[PortfolioSnapshotRanking, ...]:
    if result.rankings is None:
        return ()

    ranked_items: list[PortfolioSnapshotRanking] = []
    if result.attention_first is not None:
        ranked_items.append(
            _snapshot_ranking(PortfolioSnapshotRankName.ATTENTION_FIRST, result.attention_first, 1)
        )
    ranking_sources = (
        (PortfolioSnapshotRankName.BIGGEST_DAMAGE, result.rankings.biggest_loss),
        (PortfolioSnapshotRankName.CLOSEST_TO_SUPPORT, result.rankings.closest_to_support),
        (PortfolioSnapshotRankName.WEAKEST_TECHNICAL, result.rankings.weakest_technical),
        (PortfolioSnapshotRankName.STRONGEST_TECHNICAL, result.rankings.strongest_technical),
        (PortfolioSnapshotRankName.LARGEST_EXPOSURE, result.rankings.largest_position),
        (
            PortfolioSnapshotRankName.CARRYING_POSITIVE_CONTRIBUTOR,
            result.rankings.biggest_positive_contributor,
        ),
    )
    for ranking_name, items in ranking_sources:
        ranked_items.extend(
            _snapshot_ranking(ranking_name, item, rank)
            for rank, item in enumerate(items, start=1)
        )
    return tuple(ranked_items)


def _snapshot_ranking(ranking_name, item, rank: int) -> PortfolioSnapshotRanking:
    return PortfolioSnapshotRanking(
        ranking_name=ranking_name,
        ranking_method=item.method,
        ranking_version=PORTFOLIO_RANKING_VERSION,
        canonical_symbol=item.symbol.upper(),
        rank=rank,
        score=item.score,
        label=item.label,
        evidence=item.evidence,
        limitations=item.limitations,
    )


def _load_baseline_snapshot(
    store: PortfolioHistoryStore,
    request: PortfolioComparisonRequest,
    current: PortfolioSnapshot,
) -> tuple[PortfolioSnapshot | None, str]:
    baseline_policy = _baseline_policy(request)
    if baseline_policy is PortfolioComparisonBaseline.PREVIOUS:
        return store.get_previous_snapshot(current), "previous snapshot"
    if baseline_policy is PortfolioComparisonBaseline.YESTERDAY:
        market_date = previous_us_market_date(current.market_date_et)
        return (
            store.get_latest_snapshot_for_market_date(
                current.scope.portfolio_scope_id,
                market_date,
                before_snapshot=current,
            ),
            f"previous U.S. market date {market_date}",
        )
    if baseline_policy is PortfolioComparisonBaseline.LAST_REVIEW:
        return (
            store.get_latest_review_snapshot(
                current.scope.portfolio_scope_id,
                before_snapshot=current,
            ),
            "last review snapshot",
        )
    return None, baseline_policy.value


def _baseline_policy(request: PortfolioComparisonRequest) -> PortfolioComparisonBaseline:
    return PortfolioComparisonBaseline(request.baseline)


def _comparison_unavailable(
    request: PortfolioComparisonRequest,
    *,
    current: PortfolioSnapshot | None,
    baseline: PortfolioSnapshot | None,
    comparison_interval: str,
    message: str,
    snapshot_count_used: int,
) -> PortfolioComparisonResult:
    return PortfolioComparisonResult(
        request=request,
        comparable=False,
        portfolio_scope_id=request.portfolio_scope_id,
        current_snapshot_id=current.snapshot_id if current else None,
        baseline_snapshot_id=baseline.snapshot_id if baseline else None,
        comparison_interval=comparison_interval,
        snapshot_count_used=snapshot_count_used,
        current_market_date_et=current.market_date_et if current else None,
        baseline_market_date_et=baseline.market_date_et if baseline else None,
        confidence=ComparisonConfidence(
            score=0,
            band=confidence_band(0),
            caps_applied=("comparison_unavailable",),
            limitations=(message,),
        ),
        limitations=(message,),
        summary=message,
    )


def _version_limitations(
    current: PortfolioSnapshot,
    baseline: PortfolioSnapshot,
) -> tuple[list[str], list[str]]:
    limitations: list[str] = []
    caps: list[str] = []
    if current.version.confidence_model_version != baseline.version.confidence_model_version:
        limitations.append("Confidence model version mismatch caps comparison confidence.")
        caps.append("confidence_model_mismatch:60")
    if current.version.engine_version != baseline.version.engine_version:
        limitations.append("Engine version mismatch caps comparison confidence.")
        caps.append("engine_version_mismatch:65")
    if current.version.pi_version != baseline.version.pi_version:
        limitations.append("PI version mismatch caps comparison confidence.")
        caps.append("pi_version_mismatch:65")
    return limitations, caps


def _position_changes(
    current: PortfolioSnapshot,
    baseline: PortfolioSnapshot,
) -> tuple[PositionChange, ...]:
    current_positions = {position.canonical_symbol: position for position in current.positions}
    baseline_positions = {position.canonical_symbol: position for position in baseline.positions}
    changes = []
    for symbol in sorted(set(current_positions) | set(baseline_positions)):
        current_position = current_positions.get(symbol)
        baseline_position = baseline_positions.get(symbol)
        changes.append(_position_change(symbol, current_position, baseline_position))
    return tuple(changes)


def _position_change(
    symbol: str,
    current: PortfolioSnapshotPosition | None,
    baseline: PortfolioSnapshotPosition | None,
) -> PositionChange:
    if current is None:
        return PositionChange(
            canonical_symbol=symbol,
            status=PortfolioPositionChangeStatus.REMOVED,
            baseline_quantity=baseline.quantity if baseline else None,
            current_quantity=None,
            quantity_change=None,
            quantity_changed=False,
            broker_pnl_change=None,
            broker_pnl_pct_change=None,
            market_value_change=None,
            support_distance_change_pct=None,
            technical_score_change=None,
            attention_score_change=None,
            data_quality_score_change=None,
            confidence_change=None,
            broker_pnl_direction="unavailable",
            limitations=("Position existed in baseline snapshot but not current snapshot.",),
        )
    if baseline is None:
        return PositionChange(
            canonical_symbol=symbol,
            status=PortfolioPositionChangeStatus.ADDED,
            baseline_quantity=None,
            current_quantity=current.quantity,
            quantity_change=None,
            quantity_changed=False,
            broker_pnl_change=None,
            broker_pnl_pct_change=None,
            market_value_change=None,
            support_distance_change_pct=None,
            technical_score_change=None,
            attention_score_change=None,
            data_quality_score_change=None,
            confidence_change=None,
            broker_pnl_direction="unavailable",
            limitations=("Position exists in current snapshot but not baseline snapshot.",),
        )

    quantity_change = current.quantity - baseline.quantity
    quantity_changed = abs(quantity_change) > 1e-9
    broker_pnl_change = _diff_optional(current.broker_pnl, baseline.broker_pnl)
    limitations = []
    if quantity_changed:
        limitations.append("Quantity changed; PnL and market value changes are partly position-size effects.")
    return PositionChange(
        canonical_symbol=symbol,
        status=PortfolioPositionChangeStatus.UNCHANGED,
        baseline_quantity=baseline.quantity,
        current_quantity=current.quantity,
        quantity_change=quantity_change,
        quantity_changed=quantity_changed,
        broker_pnl_change=broker_pnl_change,
        broker_pnl_pct_change=_diff_optional(current.broker_pnl_pct, baseline.broker_pnl_pct),
        market_value_change=_diff_optional(current.market_value, baseline.market_value),
        support_distance_change_pct=_diff_optional(current.support_distance_pct, baseline.support_distance_pct),
        technical_score_change=_diff_int_optional(current.technical_score, baseline.technical_score),
        attention_score_change=_diff_optional(current.attention_score, baseline.attention_score),
        data_quality_score_change=_diff_optional(current.data_quality_score, baseline.data_quality_score),
        confidence_change=current.confidence_score - baseline.confidence_score,
        broker_pnl_direction=_pnl_direction(broker_pnl_change),
        limitations=tuple(limitations),
    )


def _ranking_changes(
    current: PortfolioSnapshot,
    baseline: PortfolioSnapshot,
) -> tuple[RankingChange, ...]:
    changes = []
    for ranking_name in PortfolioSnapshotRankName:
        changes.append(_ranking_change(ranking_name, current, baseline))
    return tuple(changes)


def _ranking_change(
    ranking_name: PortfolioSnapshotRankName,
    current: PortfolioSnapshot,
    baseline: PortfolioSnapshot,
) -> RankingChange:
    current_top = _top_rank(current.rankings, ranking_name)
    baseline_top = _top_rank(baseline.rankings, ranking_name)
    if current_top is None or baseline_top is None:
        return RankingChange(
            ranking_name=ranking_name,
            baseline_symbol=baseline_top.canonical_symbol if baseline_top else None,
            current_symbol=current_top.canonical_symbol if current_top else None,
            baseline_rank=baseline_top.rank if baseline_top else None,
            current_rank=current_top.rank if current_top else None,
            changed_holder=False,
            movement_available=False,
            ranking_method=current_top.ranking_method if current_top else None,
            ranking_version=current_top.ranking_version if current_top else None,
            limitations=("Rank movement is unavailable because a stored rank row is missing.",),
        )
    limitations = []
    movement_available = True
    if current_top.ranking_method != baseline_top.ranking_method:
        movement_available = False
        limitations.append("Ranking method mismatch blocks named rank movement.")
    if current_top.ranking_version != baseline_top.ranking_version:
        movement_available = False
        limitations.append("Ranking version mismatch blocks named rank movement.")
    return RankingChange(
        ranking_name=ranking_name,
        baseline_symbol=baseline_top.canonical_symbol,
        current_symbol=current_top.canonical_symbol,
        baseline_rank=baseline_top.rank,
        current_rank=current_top.rank,
        changed_holder=movement_available and baseline_top.canonical_symbol != current_top.canonical_symbol,
        movement_available=movement_available,
        ranking_method=current_top.ranking_method,
        ranking_version=current_top.ranking_version,
        limitations=tuple(limitations),
    )


def _top_rank(
    rankings: tuple[PortfolioSnapshotRanking, ...],
    ranking_name: PortfolioSnapshotRankName,
) -> PortfolioSnapshotRanking | None:
    candidates = [ranking for ranking in rankings if ranking.ranking_name is ranking_name]
    if not candidates:
        return None
    return sorted(candidates, key=lambda ranking: (ranking.rank, ranking.canonical_symbol))[0]


def _comparison_confidence(
    current: PortfolioSnapshot,
    baseline: PortfolioSnapshot,
    *,
    caps: tuple[str, ...],
    limitations: tuple[str, ...],
) -> ComparisonConfidence:
    score = min(current.portfolio_confidence, baseline.portfolio_confidence, 80)
    for cap in caps:
        score = min(score, int(cap.rsplit(":", 1)[1]))
    return ComparisonConfidence(
        score=score,
        band=confidence_band(score),
        caps_applied=caps,
        limitations=limitations,
    )


def _diff_optional(current: float | None, baseline: float | None) -> float | None:
    if current is None or baseline is None:
        return None
    return current - baseline


def _diff_int_optional(current: int | None, baseline: int | None) -> int | None:
    if current is None or baseline is None:
        return None
    return current - baseline


def _pnl_direction(change: float | None) -> str:
    if change is None:
        return "unavailable"
    if change > 0:
        return "improved"
    if change < 0:
        return "deteriorated"
    return "unchanged"


def _sum_optional(values) -> float | None:
    present = [value for value in values if value is not None]
    if not present:
        return None
    return float(sum(present))


def _estimated_pnl_total(result: PortfolioAnalysisResult) -> float | None:
    return _sum_optional(
        assessment.pnl
        for assessment in result.assessments
        if assessment.pnl_source == PNL_SOURCE_ESTIMATED
    )


def _iso_utc(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _optional_env(name: str) -> str | None:
    value = os.environ.get(name)
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _dedupe_strings(values) -> tuple[str, ...]:
    seen = set()
    deduped = []
    for value in values:
        if value not in seen:
            seen.add(value)
            deduped.append(value)
    return tuple(deduped)
