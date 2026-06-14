"""Deterministic PI-3 multi-snapshot fixtures."""

from __future__ import annotations

from datetime import date, time

from ai_market_workstation.models import (
    Freshness,
    PortfolioScope,
    PortfolioSnapshot,
    PortfolioSnapshotPosition,
    PortfolioSnapshotRanking,
    PortfolioSnapshotRankName,
    PortfolioSnapshotVersionMetadata,
    SnapshotKind,
)


def make_pi3_health_snapshot(
    *,
    snapshot_id: int = 1,
    market_date_et: str = "2026-06-12",
    scope_id: str = "scope-main",
    broker_pnls: tuple[float | None, ...] = (100.0, 100.0),
    market_values: tuple[float | None, ...] = (10000.0, 10000.0),
    support_distances: tuple[float | None, ...] = (10.0, 10.0),
    technical_scores: tuple[int | None, ...] = (70, 70),
    confidence_scores: tuple[int, ...] = (70, 70),
    freshness: tuple[Freshness, ...] | None = None,
) -> PortfolioSnapshot:
    """Build a health-focused PI-3 snapshot with controllable position fields."""

    position_count = max(
        len(broker_pnls),
        len(market_values),
        len(support_distances),
        len(technical_scores),
        len(confidence_scores),
    )
    freshness = freshness or tuple(Freshness.REALTIME for _ in range(position_count))
    positions = tuple(
        _position(
            f"H{index + 1}",
            market_value=_pick(market_values, index),
            broker_pnl=_pick(broker_pnls, index),
            support_distance_pct=_pick(support_distances, index),
            technical_score=_pick(technical_scores, index),
            attention_score=50.0,
            confidence_score=_pick(confidence_scores, index, default=70),
            freshness=_pick(freshness, index, default=Freshness.REALTIME),
        )
        for index in range(position_count)
    )
    captured_at_utc = _captured_at_utc(market_date_et)
    return PortfolioSnapshot(
        snapshot_id=snapshot_id,
        scope=PortfolioScope(scope_id),
        snapshot_kind=SnapshotKind.CAPTURE,
        review_note=None,
        captured_at_utc=captured_at_utc,
        captured_at_israel=captured_at_utc.replace("Z", "+03:00"),
        market_date_et=market_date_et,
        market_session="regular",
        source="test_fixture",
        positions_provider="fixture",
        positions_freshness=Freshness.REALTIME,
        positions_timestamp=captured_at_utc,
        position_count=len(positions),
        total_market_value=_sum_present(position.market_value for position in positions),
        total_broker_reported_pnl=_sum_present(position.broker_pnl for position in positions),
        total_estimated_pnl=None,
        portfolio_confidence=70,
        confidence_band="good",
        version=PortfolioSnapshotVersionMetadata(
            snapshot_schema_version=1,
            engine_version="portfolio_engine_v1",
            confidence_model_version="portfolio_confidence_v1",
            pi_version="pi-2",
        ),
        positions=positions,
        rankings=(),
    )


def make_pi3_snapshot(
    *,
    snapshot_id: int = 1,
    market_date_et: str = "2026-06-12",
    captured_at_utc: str | None = None,
    scope_id: str = "scope-main",
    snapshot_schema_version: int = 1,
    engine_version: str = "portfolio_engine_v1",
    confidence_model_version: str = "portfolio_confidence_v1",
    pi_version: str = "pi-2",
    ranking_version: str = "pi1_ranking_v1",
    market_session: str = "regular",
    broker_pnl: float = -100.0,
    support_distance_pct: float = 5.0,
    technical_score: int = 50,
    attention_score: float = 70.0,
) -> PortfolioSnapshot:
    """Build a compact, deterministic stored portfolio snapshot."""

    captured_at_utc = captured_at_utc or _captured_at_utc(market_date_et)
    version = PortfolioSnapshotVersionMetadata(
        snapshot_schema_version=snapshot_schema_version,
        engine_version=engine_version,
        confidence_model_version=confidence_model_version,
        pi_version=pi_version,
    )
    positions = (
        _position(
            "DRAM",
            broker_pnl=broker_pnl,
            support_distance_pct=support_distance_pct,
            technical_score=technical_score,
            attention_score=attention_score,
        ),
        _position(
            "MNTS",
            broker_pnl=-250.0,
            market_value=15000.0,
            support_distance_pct=2.0,
            technical_score=35,
            attention_score=82.0,
        ),
    )
    rankings = (
        _ranking(PortfolioSnapshotRankName.ATTENTION_FIRST, "MNTS", 1, 82.0, ranking_version),
        _ranking(PortfolioSnapshotRankName.ATTENTION_FIRST, "DRAM", 2, 70.0, ranking_version),
        _ranking(PortfolioSnapshotRankName.CLOSEST_TO_SUPPORT, "MNTS", 1, 2.0, ranking_version),
        _ranking(PortfolioSnapshotRankName.CLOSEST_TO_SUPPORT, "DRAM", 2, 5.0, ranking_version),
    )
    return PortfolioSnapshot(
        snapshot_id=snapshot_id,
        scope=PortfolioScope(scope_id),
        snapshot_kind=SnapshotKind.CAPTURE,
        review_note=None,
        captured_at_utc=captured_at_utc,
        captured_at_israel=captured_at_utc.replace("Z", "+03:00"),
        market_date_et=market_date_et,
        market_session=market_session,
        source="test_fixture",
        positions_provider="fixture",
        positions_freshness=Freshness.REALTIME,
        positions_timestamp=captured_at_utc,
        position_count=len(positions),
        total_market_value=sum(position.market_value or 0.0 for position in positions),
        total_broker_reported_pnl=sum(position.broker_pnl or 0.0 for position in positions),
        total_estimated_pnl=None,
        portfolio_confidence=70,
        confidence_band="good",
        version=version,
        positions=positions,
        rankings=rankings,
    )


def make_pi3_snapshot_series(
    market_dates_et: tuple[str, ...],
    *,
    scope_id: str = "scope-main",
) -> tuple[PortfolioSnapshot, ...]:
    """Build deterministic snapshots ordered by the supplied market dates."""

    return tuple(
        make_pi3_snapshot(
            snapshot_id=index,
            market_date_et=market_date,
            scope_id=scope_id,
            broker_pnl=-100.0 + (index * 10.0),
            technical_score=45 + index,
        )
        for index, market_date in enumerate(market_dates_et, start=1)
    )


def _position(
    symbol: str,
    *,
    market_value: float | None = 10000.0,
    broker_pnl: float | None,
    support_distance_pct: float | None,
    technical_score: int | None,
    attention_score: float,
    confidence_score: int = 70,
    freshness: Freshness = Freshness.REALTIME,
) -> PortfolioSnapshotPosition:
    return PortfolioSnapshotPosition(
        canonical_symbol=symbol,
        provider_symbol=symbol,
        instrument_id=None,
        currency="USD",
        security_type="STK",
        quantity=10.0,
        market_value=market_value,
        broker_pnl=broker_pnl,
        broker_pnl_pct=(broker_pnl / market_value) * 100.0 if broker_pnl is not None and market_value else None,
        pnl_source="broker_reported",
        support_distance_pct=support_distance_pct,
        support=90.0,
        latest_price=100.0,
        technical_score=technical_score,
        technical_trend="mixed",
        attention_score=attention_score,
        data_quality_score=5.0,
        health_score_inputs={
            "attention_score": attention_score,
            "support_distance_pct": support_distance_pct,
            "technical_score": float(technical_score) if technical_score is not None else None,
        },
        confidence_score=confidence_score,
        confidence_band="good",
        freshness=freshness,
    )


def _ranking(
    ranking_name: PortfolioSnapshotRankName,
    symbol: str,
    rank: int,
    score: float,
    ranking_version: str,
) -> PortfolioSnapshotRanking:
    return PortfolioSnapshotRanking(
        ranking_name=ranking_name,
        ranking_method="pi1_deterministic",
        ranking_version=ranking_version,
        canonical_symbol=symbol,
        rank=rank,
        score=score,
        label=f"{ranking_name.value}:{symbol}",
    )


def _captured_at_utc(market_date_et: str) -> str:
    parsed = date.fromisoformat(market_date_et)
    return f"{parsed.isoformat()}T{time(14, 0).isoformat()}Z"


def _pick(values, index: int, *, default=None):
    return values[index] if index < len(values) else default


def _sum_present(values) -> float | None:
    present = [value for value in values if value is not None]
    return float(sum(present)) if present else None
