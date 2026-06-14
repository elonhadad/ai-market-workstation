from __future__ import annotations

import sqlite3
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from ai_market_workstation.models import (
    AnalysisMode,
    Freshness,
    PortfolioAnalysisRequest,
    PortfolioAnalysisResult,
    PortfolioConfidenceBreakdown,
    PortfolioPositionAssessment,
    PortfolioQuestionKind,
    PortfolioRankingItem,
    PortfolioRankings,
    PortfolioScope,
    PortfolioSnapshotRankName,
    SnapshotKind,
)
from ai_market_workstation.portfolio import PNL_SOURCE_BROKER
from ai_market_workstation.portfolio_history import (
    PortfolioSnapshotCaptureError,
    build_portfolio_snapshot,
    capture_portfolio_snapshot,
    default_portfolio_scope,
)
from ai_market_workstation.storage.portfolio_history import PortfolioHistoryStore


class PortfolioSnapshotCaptureTests(unittest.TestCase):
    def test_builds_snapshot_from_mock_pi1_result(self) -> None:
        result = _portfolio_result()
        snapshot = build_portfolio_snapshot(
            result,
            scope=PortfolioScope("scope-main"),
            now=_fixed_regular_datetime(),
        )

        self.assertEqual(snapshot.scope.portfolio_scope_id, "scope-main")
        self.assertEqual(snapshot.snapshot_kind, SnapshotKind.CAPTURE)
        self.assertEqual(snapshot.captured_at_utc, "2026-06-12T14:30:00Z")
        self.assertEqual(snapshot.captured_at_israel, "2026-06-12T17:30:00+03:00")
        self.assertEqual(snapshot.market_date_et, "2026-06-12")
        self.assertEqual(snapshot.market_session, "regular")
        self.assertEqual(snapshot.position_count, 2)
        self.assertEqual(snapshot.total_market_value, 18000.0)
        self.assertEqual(snapshot.total_broker_reported_pnl, -250.0)
        self.assertEqual(snapshot.positions[0].canonical_symbol, "DRAM")
        self.assertEqual(snapshot.positions[0].broker_pnl, -350.0)

    def test_capture_persists_positions_and_named_rankings(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = PortfolioHistoryStore(Path(tmpdir) / "portfolio_history.sqlite")
            snapshot_id = capture_portfolio_snapshot(
                _portfolio_result(),
                store,
                scope=PortfolioScope("scope-main"),
                now=_fixed_regular_datetime(),
            )

            stored = store.get_snapshot_by_id(snapshot_id)

        self.assertIsNotNone(stored)
        assert stored is not None
        self.assertEqual(tuple(position.canonical_symbol for position in stored.positions), ("DRAM", "MNTS"))
        self.assertEqual({ranking.ranking_name for ranking in stored.rankings}, set(PortfolioSnapshotRankName))
        self.assertNotIn("risk_rank_change", {ranking.ranking_name.value for ranking in stored.rankings})
        self.assertTrue(all(ranking.ranking_method for ranking in stored.rankings))
        self.assertTrue(all(ranking.ranking_version for ranking in stored.rankings))

    def test_capture_persists_version_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = PortfolioHistoryStore(Path(tmpdir) / "portfolio_history.sqlite")
            snapshot_id = capture_portfolio_snapshot(
                _portfolio_result(),
                store,
                scope=PortfolioScope("scope-main"),
                now=_fixed_regular_datetime(),
            )

            stored = store.get_snapshot_by_id(snapshot_id)

        self.assertIsNotNone(stored)
        assert stored is not None
        self.assertEqual(stored.version.snapshot_schema_version, 1)
        self.assertEqual(stored.version.engine_version, "portfolio_engine_v1")
        self.assertEqual(stored.version.confidence_model_version, "portfolio_confidence_v1")
        self.assertEqual(stored.version.pi_version, "pi-2")

    def test_capture_persists_market_date_and_session(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = PortfolioHistoryStore(Path(tmpdir) / "portfolio_history.sqlite")
            snapshot_id = capture_portfolio_snapshot(
                _portfolio_result(),
                store,
                scope=PortfolioScope("scope-main"),
                now=datetime(2026, 6, 12, 21, 15, tzinfo=UTC),
            )

            stored = store.get_snapshot_by_id(snapshot_id)

        self.assertIsNotNone(stored)
        assert stored is not None
        self.assertEqual(stored.market_date_et, "2026-06-12")
        self.assertEqual(stored.market_session, "after_hours")
        self.assertEqual(stored.captured_at_israel, "2026-06-13T00:15:00+03:00")

    def test_review_snapshot_requires_review_note(self) -> None:
        with self.assertRaises(PortfolioSnapshotCaptureError):
            build_portfolio_snapshot(
                _portfolio_result(),
                scope=PortfolioScope("scope-main"),
                snapshot_kind=SnapshotKind.REVIEW,
                now=_fixed_regular_datetime(),
            )

    def test_review_snapshot_preserves_review_note(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = PortfolioHistoryStore(Path(tmpdir) / "portfolio_history.sqlite")
            snapshot_id = capture_portfolio_snapshot(
                _portfolio_result(),
                store,
                scope=PortfolioScope("scope-main"),
                snapshot_kind=SnapshotKind.REVIEW,
                review_note="manual morning review",
                now=_fixed_regular_datetime(),
            )

            stored = store.get_snapshot_by_id(snapshot_id)

        self.assertIsNotNone(stored)
        assert stored is not None
        self.assertEqual(stored.snapshot_kind, SnapshotKind.REVIEW)
        self.assertEqual(stored.review_note, "manual morning review")

    def test_default_scope_uses_safe_local_config_values(self) -> None:
        with patch.dict(
            "os.environ",
            {
                "MARKET_PORTFOLIO_SCOPE_ID": "local-scope",
                "MARKET_PORTFOLIO_ACCOUNT_ALIAS_HASH": "hash-only",
                "MARKET_PORTFOLIO_SCOPE_LABEL": "Local portfolio",
            },
            clear=False,
        ):
            scope = default_portfolio_scope()

        self.assertEqual(scope.portfolio_scope_id, "local-scope")
        self.assertEqual(scope.account_alias_hash, "hash-only")
        self.assertEqual(scope.label, "Local portfolio")

    def test_builder_uses_default_scope_when_scope_not_provided(self) -> None:
        with patch.dict("os.environ", {"MARKET_PORTFOLIO_SCOPE_ID": "default-local"}, clear=False):
            snapshot = build_portfolio_snapshot(_portfolio_result(), now=_fixed_regular_datetime())

        self.assertEqual(snapshot.scope.portfolio_scope_id, "default-local")

    def test_no_broker_account_number_is_stored(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            store = PortfolioHistoryStore(db_path)
            capture_portfolio_snapshot(
                _portfolio_result(),
                store,
                scope=PortfolioScope("scope-main"),
                now=_fixed_regular_datetime(),
            )

            with sqlite3.connect(db_path) as connection:
                snapshot_columns = {
                    row[1]
                    for row in connection.execute("PRAGMA table_info(portfolio_history_snapshots)")
                }
                snapshot_values = connection.execute(
                    "SELECT portfolio_scope_id, account_alias_hash, scope_label FROM portfolio_history_snapshots"
                ).fetchone()

        self.assertNotIn("account_id", snapshot_columns)
        self.assertNotIn("account_number", snapshot_columns)
        self.assertEqual(snapshot_values, ("scope-main", None, None))

    def test_capture_fails_closed_if_pi1_result_unavailable(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            store = PortfolioHistoryStore(db_path)
            unavailable = _portfolio_result(positions_available=False)

            with self.assertRaises(PortfolioSnapshotCaptureError):
                capture_portfolio_snapshot(
                    unavailable,
                    store,
                    scope=PortfolioScope("scope-main"),
                    now=_fixed_regular_datetime(),
                )

            self.assertFalse(db_path.exists())


def _fixed_regular_datetime() -> datetime:
    return datetime(2026, 6, 12, 14, 30, tzinfo=UTC)


def _portfolio_result(*, positions_available: bool = True) -> PortfolioAnalysisResult:
    assessments = (
        _assessment("DRAM", market_value=12000.0, pnl=-350.0, pnl_pct=-2.8, support_distance=2.5),
        _assessment("MNTS", market_value=6000.0, pnl=100.0, pnl_pct=1.7, support_distance=10.0),
    )
    rankings = _rankings(assessments)
    return PortfolioAnalysisResult(
        request=PortfolioAnalysisRequest(
            question="mock portfolio",
            kind=PortfolioQuestionKind.BRIEFING,
            mode=AnalysisMode.DEEP,
        ),
        positions_provider="mock",
        positions_freshness=Freshness.REALTIME,
        positions_timestamp="2026-06-12T14:29:00Z",
        positions_available=positions_available,
        assessments=assessments if positions_available else (),
        rankings=rankings if positions_available else None,
        confidence=PortfolioConfidenceBreakdown(
            final_score=73,
            band="medium",
            data=80,
            portfolio=90,
            technical=70,
            freshness=95,
            coverage=100,
            reason="mock confidence",
        ),
        summary="mock summary",
        biggest_risk=rankings.biggest_loss[0] if positions_available else None,
        strongest_current_read=rankings.strongest_technical[0] if positions_available else None,
        attention_first=_item("DRAM", "review priority", 67.0, "attention_first_weighted_desc"),
        changed_latest_session="No stored prior portfolio snapshot is available.",
        limitations=("mock limitation",),
        sections={"Portfolio summary": "mock summary"},
    )


def _assessment(
    symbol: str,
    *,
    market_value: float,
    pnl: float,
    pnl_pct: float,
    support_distance: float,
) -> PortfolioPositionAssessment:
    return PortfolioPositionAssessment(
        symbol=symbol,
        quantity=100.0,
        market_value=market_value,
        pnl=pnl,
        pnl_pct=pnl_pct,
        pnl_source=PNL_SOURCE_BROKER,
        concentration_pct=None,
        correlation_cluster=None,
        latest_price=100.0,
        support=100.0 - support_distance,
        resistance=110.0,
        distance_to_support_pct=support_distance,
        technical_score=65,
        technical_trend="mixed",
        confidence_score=73,
        confidence_band="medium",
        freshness=Freshness.REALTIME,
        data_quality_flags=(),
        limitations=("mock position",),
    )


def _rankings(assessments: tuple[PortfolioPositionAssessment, ...]) -> PortfolioRankings:
    symbols = tuple(assessment.symbol for assessment in assessments)
    damage = tuple(
        _item(symbol, "largest reported damage", float(index), "negative_pnl_desc")
        for index, symbol in enumerate(symbols, start=1)
    )
    largest = tuple(
        _item(symbol, "largest reported market value", float(index), "market_value_desc")
        for index, symbol in enumerate(symbols, start=1)
    )
    closest = tuple(
        _item(symbol, "closest to modeled support", float(index), "support_distance_asc")
        for index, symbol in enumerate(symbols, start=1)
    )
    weak = tuple(
        _item(symbol, "weakest current technical picture", float(index), "technical_weakness_desc")
        for index, symbol in enumerate(symbols, start=1)
    )
    strong = tuple(
        _item(symbol, "strongest current technical read", float(index), "technical_strength_desc")
        for index, symbol in enumerate(symbols, start=1)
    )
    positive = tuple(
        _item(symbol, "largest reported positive contributor", float(index), "positive_pnl_desc")
        for index, symbol in enumerate(symbols, start=1)
    )
    return PortfolioRankings(
        biggest_loss=damage,
        largest_position=largest,
        closest_to_support=closest,
        weakest_technical=weak,
        strongest_technical=strong,
        biggest_positive_contributor=positive,
        biggest_negative_contributor=damage,
        highest_data_quality_risk=(),
        stale_data_risk=(),
    )


def _item(symbol: str, label: str, score: float, method: str) -> PortfolioRankingItem:
    return PortfolioRankingItem(
        symbol=symbol,
        score=score,
        label=label,
        explanation=f"{symbol} {label}",
        evidence=(f"{symbol} evidence",),
        method=method,
        limitations=("mock ranking",),
    )


if __name__ == "__main__":
    unittest.main()
