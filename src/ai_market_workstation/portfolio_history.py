"""PI-2 portfolio snapshot capture builder."""

from __future__ import annotations

import os
from datetime import UTC, datetime

from ai_market_workstation.market_session import classify_et_time, to_eastern, to_israel
from ai_market_workstation.models import (
    PortfolioAnalysisResult,
    PortfolioScope,
    PortfolioSnapshot,
    PortfolioSnapshotPosition,
    PortfolioSnapshotRanking,
    PortfolioSnapshotRankName,
    PortfolioSnapshotVersionMetadata,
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
