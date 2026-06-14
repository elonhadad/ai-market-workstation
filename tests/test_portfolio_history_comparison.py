from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from ai_market_workstation.models import (
    Freshness,
    PortfolioComparisonBaseline,
    PortfolioComparisonRequest,
    PortfolioPositionChangeStatus,
    PortfolioScope,
    PortfolioSnapshot,
    PortfolioSnapshotPosition,
    PortfolioSnapshotRanking,
    PortfolioSnapshotRankName,
    PortfolioSnapshotVersionMetadata,
    SnapshotKind,
)
from ai_market_workstation.portfolio_history import (
    compare_portfolio_history,
    compare_portfolio_snapshots,
    previous_us_market_date,
)
from ai_market_workstation.storage.portfolio_history import PortfolioHistoryStore


class PortfolioHistoryComparisonTests(unittest.TestCase):
    def test_no_baseline_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = _store(tmpdir)
            current_id = store.insert_snapshot(_snapshot(snapshot_id=None, captured_at_utc="2026-06-12T14:00:00Z"))

            result = compare_portfolio_history(
                store,
                PortfolioComparisonRequest(portfolio_scope_id="scope-main", current_snapshot_id=current_id),
            )

        self.assertFalse(result.comparable)
        self.assertEqual(result.current_snapshot_id, current_id)
        self.assertIsNone(result.baseline_snapshot_id)
        self.assertEqual(result.snapshot_count_used, 1)
        self.assertIn("No baseline snapshot exists", result.summary)

    def test_same_scope_previous_comparison_works(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = _store(tmpdir)
            baseline_id = store.insert_snapshot(
                _snapshot(snapshot_id=None, captured_at_utc="2026-06-11T14:00:00Z", broker_pnl=-100.0)
            )
            current_id = store.insert_snapshot(
                _snapshot(snapshot_id=None, captured_at_utc="2026-06-12T14:00:00Z", broker_pnl=-50.0)
            )

            result = compare_portfolio_history(
                store,
                PortfolioComparisonRequest(portfolio_scope_id="scope-main"),
            )

        self.assertTrue(result.comparable)
        self.assertEqual(result.current_snapshot_id, current_id)
        self.assertEqual(result.baseline_snapshot_id, baseline_id)
        self.assertEqual(result.comparison_interval, "previous snapshot")
        self.assertEqual(result.position_changes[0].broker_pnl_change, 50.0)
        self.assertEqual(result.position_changes[0].broker_pnl_direction, "improved")

    def test_scope_mismatch_blocks_comparison(self) -> None:
        current = _snapshot(snapshot_id=2, scope=PortfolioScope("scope-a"))
        baseline = _snapshot(snapshot_id=1, scope=PortfolioScope("scope-b"))

        result = compare_portfolio_snapshots(current=current, baseline=baseline)

        self.assertFalse(result.comparable)
        self.assertIn("scope mismatch", result.summary.lower())
        self.assertEqual(result.snapshot_count_used, 2)

    def test_ranking_version_mismatch_blocks_rank_movement(self) -> None:
        baseline = _snapshot(
            snapshot_id=1,
            rankings=_rankings({PortfolioSnapshotRankName.ATTENTION_FIRST: ("DRAM", "v1")}),
        )
        current = _snapshot(
            snapshot_id=2,
            rankings=_rankings({PortfolioSnapshotRankName.ATTENTION_FIRST: ("MNTS", "v2")}),
        )

        result = compare_portfolio_snapshots(current=current, baseline=baseline)
        change = _ranking_change(result, PortfolioSnapshotRankName.ATTENTION_FIRST)

        self.assertTrue(result.comparable)
        self.assertFalse(change.movement_available)
        self.assertFalse(change.changed_holder)
        self.assertIn("Ranking version mismatch", change.limitations[0])

    def test_confidence_model_mismatch_caps_confidence(self) -> None:
        baseline = _snapshot(
            snapshot_id=1,
            version=_version(confidence_model_version="confidence-v1"),
        )
        current = _snapshot(
            snapshot_id=2,
            version=_version(confidence_model_version="confidence-v2"),
        )

        result = compare_portfolio_snapshots(current=current, baseline=baseline)

        self.assertTrue(result.comparable)
        self.assertIsNotNone(result.confidence)
        assert result.confidence is not None
        self.assertLessEqual(result.confidence.score, 60)
        self.assertIn("confidence_model_mismatch:60", result.confidence.caps_applied)

    def test_snapshot_schema_mismatch_blocks_comparison(self) -> None:
        baseline = _snapshot(snapshot_id=1, version=_version(snapshot_schema_version=1))
        current = _snapshot(snapshot_id=2, version=_version(snapshot_schema_version=2))

        result = compare_portfolio_snapshots(current=current, baseline=baseline)

        self.assertFalse(result.comparable)
        self.assertIn("schema version mismatch", result.summary.lower())

    def test_yesterday_resolves_previous_market_date(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = _store(tmpdir)
            baseline_id = store.insert_snapshot(
                _snapshot(
                    snapshot_id=None,
                    captured_at_utc="2026-06-11T14:00:00Z",
                    market_date_et="2026-06-11",
                )
            )
            current_id = store.insert_snapshot(
                _snapshot(
                    snapshot_id=None,
                    captured_at_utc="2026-06-12T14:00:00Z",
                    market_date_et="2026-06-12",
                )
            )

            result = compare_portfolio_history(
                store,
                PortfolioComparisonRequest(
                    portfolio_scope_id="scope-main",
                    baseline=PortfolioComparisonBaseline.YESTERDAY,
                    current_snapshot_id=current_id,
                ),
            )

        self.assertTrue(result.comparable)
        self.assertEqual(result.baseline_snapshot_id, baseline_id)
        self.assertEqual(result.comparison_interval, "previous U.S. market date 2026-06-11")

    def test_weekend_yesterday_uses_previous_market_date(self) -> None:
        self.assertEqual(previous_us_market_date("2026-06-14"), "2026-06-12")

        with tempfile.TemporaryDirectory() as tmpdir:
            store = _store(tmpdir)
            baseline_id = store.insert_snapshot(
                _snapshot(
                    snapshot_id=None,
                    captured_at_utc="2026-06-12T14:00:00Z",
                    market_date_et="2026-06-12",
                )
            )
            current_id = store.insert_snapshot(
                _snapshot(
                    snapshot_id=None,
                    captured_at_utc="2026-06-14T14:00:00Z",
                    market_date_et="2026-06-14",
                    market_session="closed",
                )
            )

            result = compare_portfolio_history(
                store,
                PortfolioComparisonRequest(
                    portfolio_scope_id="scope-main",
                    baseline=PortfolioComparisonBaseline.YESTERDAY,
                    current_snapshot_id=current_id,
                ),
            )

        self.assertTrue(result.comparable)
        self.assertEqual(result.baseline_snapshot_id, baseline_id)
        self.assertEqual(result.baseline_market_date_et, "2026-06-12")

    def test_last_review_uses_latest_review_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = _store(tmpdir)
            review_id = store.insert_snapshot(
                _snapshot(
                    snapshot_id=None,
                    captured_at_utc="2026-06-10T14:00:00Z",
                    snapshot_kind=SnapshotKind.REVIEW,
                    review_note="baseline review",
                )
            )
            store.insert_snapshot(
                _snapshot(
                    snapshot_id=None,
                    captured_at_utc="2026-06-11T14:00:00Z",
                    snapshot_kind=SnapshotKind.CAPTURE,
                )
            )
            current_id = store.insert_snapshot(
                _snapshot(snapshot_id=None, captured_at_utc="2026-06-12T14:00:00Z")
            )

            result = compare_portfolio_history(
                store,
                PortfolioComparisonRequest(
                    portfolio_scope_id="scope-main",
                    baseline=PortfolioComparisonBaseline.LAST_REVIEW,
                    current_snapshot_id=current_id,
                ),
            )

        self.assertTrue(result.comparable)
        self.assertEqual(result.baseline_snapshot_id, review_id)
        self.assertEqual(result.comparison_interval, "last review snapshot")

    def test_added_and_removed_symbols_are_disclosed(self) -> None:
        baseline = _snapshot(snapshot_id=1, symbols=("DRAM", "OLD"))
        current = _snapshot(snapshot_id=2, symbols=("DRAM", "NEW"))

        result = compare_portfolio_snapshots(current=current, baseline=baseline)
        statuses = {change.canonical_symbol: change.status for change in result.position_changes}

        self.assertEqual(statuses["NEW"], PortfolioPositionChangeStatus.ADDED)
        self.assertEqual(statuses["OLD"], PortfolioPositionChangeStatus.REMOVED)
        self.assertEqual(statuses["DRAM"], PortfolioPositionChangeStatus.UNCHANGED)

    def test_quantity_changed_weakens_conclusion(self) -> None:
        baseline = _snapshot(snapshot_id=1, quantity=10.0)
        current = _snapshot(snapshot_id=2, quantity=25.0)

        result = compare_portfolio_snapshots(current=current, baseline=baseline)
        change = _position_change(result, "DRAM")

        self.assertTrue(change.quantity_changed)
        self.assertEqual(change.quantity_change, 15.0)
        self.assertIn("Quantity changed", change.limitations[0])

    def test_pnl_improvement_and_deterioration(self) -> None:
        improved = compare_portfolio_snapshots(
            current=_snapshot(snapshot_id=2, broker_pnl=-50.0),
            baseline=_snapshot(snapshot_id=1, broker_pnl=-100.0),
        )
        deteriorated = compare_portfolio_snapshots(
            current=_snapshot(snapshot_id=4, broker_pnl=-150.0),
            baseline=_snapshot(snapshot_id=3, broker_pnl=-100.0),
        )

        self.assertEqual(_position_change(improved, "DRAM").broker_pnl_direction, "improved")
        self.assertEqual(_position_change(deteriorated, "DRAM").broker_pnl_direction, "deteriorated")

    def test_attention_first_changed_from_a_to_b(self) -> None:
        baseline = _snapshot(
            snapshot_id=1,
            rankings=_rankings({PortfolioSnapshotRankName.ATTENTION_FIRST: ("DRAM", "v1")}),
        )
        current = _snapshot(
            snapshot_id=2,
            rankings=_rankings({PortfolioSnapshotRankName.ATTENTION_FIRST: ("MNTS", "v1")}),
        )

        result = compare_portfolio_snapshots(current=current, baseline=baseline)
        change = _ranking_change(result, PortfolioSnapshotRankName.ATTENTION_FIRST)

        self.assertTrue(change.movement_available)
        self.assertTrue(change.changed_holder)
        self.assertEqual(change.baseline_symbol, "DRAM")
        self.assertEqual(change.current_symbol, "MNTS")

    def test_closest_to_support_changed_from_a_to_b(self) -> None:
        baseline = _snapshot(
            snapshot_id=1,
            rankings=_rankings({PortfolioSnapshotRankName.CLOSEST_TO_SUPPORT: ("DRAM", "v1")}),
        )
        current = _snapshot(
            snapshot_id=2,
            rankings=_rankings({PortfolioSnapshotRankName.CLOSEST_TO_SUPPORT: ("MNTS", "v1")}),
        )

        result = compare_portfolio_snapshots(current=current, baseline=baseline)
        change = _ranking_change(result, PortfolioSnapshotRankName.CLOSEST_TO_SUPPORT)

        self.assertTrue(change.changed_holder)
        self.assertEqual(change.baseline_symbol, "DRAM")
        self.assertEqual(change.current_symbol, "MNTS")

    def test_no_generic_risk_rank_change(self) -> None:
        result = compare_portfolio_snapshots(
            current=_snapshot(snapshot_id=2),
            baseline=_snapshot(snapshot_id=1),
        )

        names = {change.ranking_name.value for change in result.ranking_changes}
        self.assertNotIn("risk_rank_change", names)
        self.assertEqual(names, {name.value for name in PortfolioSnapshotRankName})

    def test_comparison_metadata_is_persisted_in_result(self) -> None:
        result = compare_portfolio_snapshots(
            current=_snapshot(snapshot_id=2, market_date_et="2026-06-12"),
            baseline=_snapshot(snapshot_id=1, market_date_et="2026-06-11"),
            comparison_interval="previous snapshot",
        )

        self.assertEqual(result.current_snapshot_id, 2)
        self.assertEqual(result.baseline_snapshot_id, 1)
        self.assertEqual(result.snapshot_count_used, 2)
        self.assertEqual(result.comparison_interval, "previous snapshot")
        self.assertEqual(result.current_market_date_et, "2026-06-12")
        self.assertEqual(result.baseline_market_date_et, "2026-06-11")


def _store(tmpdir: str) -> PortfolioHistoryStore:
    store = PortfolioHistoryStore(Path(tmpdir) / "portfolio_history.sqlite")
    store.initialize_database()
    return store


def _snapshot(
    *,
    snapshot_id: int | None,
    scope: PortfolioScope | None = None,
    captured_at_utc: str = "2026-06-12T14:00:00Z",
    market_date_et: str = "2026-06-12",
    market_session: str = "regular",
    snapshot_kind: SnapshotKind = SnapshotKind.CAPTURE,
    review_note: str | None = None,
    symbols: tuple[str, ...] = ("DRAM",),
    quantity: float = 10.0,
    broker_pnl: float = -100.0,
    version: PortfolioSnapshotVersionMetadata | None = None,
    rankings: tuple[PortfolioSnapshotRanking, ...] | None = None,
) -> PortfolioSnapshot:
    positions = tuple(
        _position(symbol, quantity=quantity, broker_pnl=broker_pnl + index * 10.0)
        for index, symbol in enumerate(symbols)
    )
    return PortfolioSnapshot(
        snapshot_id=snapshot_id,
        scope=scope or PortfolioScope("scope-main"),
        snapshot_kind=snapshot_kind,
        review_note=review_note,
        captured_at_utc=captured_at_utc,
        captured_at_israel="2026-06-12T17:00:00+03:00",
        market_date_et=market_date_et,
        market_session=market_session,
        source="portfolio_analysis",
        positions_provider="mock",
        positions_freshness=Freshness.REALTIME,
        positions_timestamp=captured_at_utc,
        position_count=len(positions),
        total_market_value=sum(position.market_value or 0.0 for position in positions),
        total_broker_reported_pnl=sum(position.broker_pnl or 0.0 for position in positions),
        total_estimated_pnl=None,
        portfolio_confidence=74,
        confidence_band="medium",
        version=version or _version(),
        limitations=(),
        positions=positions,
        rankings=rankings
        if rankings is not None
        else _rankings({name: ("DRAM", "v1") for name in PortfolioSnapshotRankName}),
    )


def _position(symbol: str, *, quantity: float, broker_pnl: float) -> PortfolioSnapshotPosition:
    return PortfolioSnapshotPosition(
        canonical_symbol=symbol,
        provider_symbol=symbol,
        instrument_id=None,
        currency="USD",
        security_type="STK",
        quantity=quantity,
        market_value=1000.0,
        broker_pnl=broker_pnl,
        broker_pnl_pct=broker_pnl / 1000.0,
        pnl_source="broker_reported",
        support_distance_pct=4.0,
        support=96.0,
        latest_price=100.0,
        technical_score=60,
        technical_trend="mixed",
        attention_score=40.0,
        data_quality_score=5.0,
        health_score_inputs={},
        confidence_score=72,
        confidence_band="medium",
        freshness=Freshness.REALTIME,
    )


def _rankings(
    top_symbols: dict[PortfolioSnapshotRankName, tuple[str, str]],
) -> tuple[PortfolioSnapshotRanking, ...]:
    rankings = []
    for name in PortfolioSnapshotRankName:
        symbol, version = top_symbols.get(name, ("DRAM", "v1"))
        rankings.append(
            PortfolioSnapshotRanking(
                ranking_name=name,
                ranking_method=f"{name.value}_method",
                ranking_version=version,
                canonical_symbol=symbol,
                rank=1,
                score=100.0,
                label=f"{name.value} top",
            )
        )
    return tuple(rankings)


def _version(
    *,
    snapshot_schema_version: int = 1,
    engine_version: str = "engine-v1",
    confidence_model_version: str = "confidence-v1",
    pi_version: str = "pi-2",
) -> PortfolioSnapshotVersionMetadata:
    return PortfolioSnapshotVersionMetadata(
        snapshot_schema_version=snapshot_schema_version,
        engine_version=engine_version,
        confidence_model_version=confidence_model_version,
        pi_version=pi_version,
    )


def _position_change(result, symbol: str):
    return next(change for change in result.position_changes if change.canonical_symbol == symbol)


def _ranking_change(result, ranking_name: PortfolioSnapshotRankName):
    return next(change for change in result.ranking_changes if change.ranking_name is ranking_name)


if __name__ == "__main__":
    unittest.main()
