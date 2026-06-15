from __future__ import annotations

import unittest
from dataclasses import replace

from ai_market_workstation.models import (
    PortfolioSnapshot,
    PortfolioSnapshotRanking,
    PortfolioSnapshotRankName,
    PortfolioTrendDirection,
    PortfolioTrendWindowPolicy,
    PortfolioTrendWindowRequest,
    PortfolioPI3Request,
)
from ai_market_workstation.portfolio_pi3 import compute_portfolio_trends, select_trend_window
from tests.fixtures.portfolio_pi3_fixtures import make_pi3_health_snapshot, make_pi3_snapshot


class PortfolioPI3TrendEngineTests(unittest.TestCase):
    def test_no_snapshots_returns_trend_unavailable(self) -> None:
        result = _trend_result(())

        self.assertFalse(result.result_available)
        self.assertFalse(result.trend_available)
        self.assertEqual(result.independent_snapshot_count, 0)
        self.assertIn("insufficient", " ".join(result.limitations).lower())

    def test_one_snapshot_returns_trend_unavailable(self) -> None:
        result = _trend_result((make_pi3_snapshot(snapshot_id=1),))

        self.assertFalse(result.result_available)
        self.assertFalse(result.trend_available)
        self.assertEqual(result.independent_snapshot_ids, (1,))
        self.assertIn("fewer than two", " ".join(result.limitations).lower())

    def test_two_snapshots_return_delta_only(self) -> None:
        result = _trend_result(
            (
                make_pi3_snapshot(snapshot_id=1, market_date_et="2026-06-10", technical_score=45),
                make_pi3_snapshot(snapshot_id=2, market_date_et="2026-06-11", technical_score=55),
            )
        )

        trend = _metric(result, "technical_score", "DRAM")
        self.assertTrue(result.result_available)
        self.assertFalse(result.trend_available)
        self.assertTrue(trend.delta_available)
        self.assertFalse(trend.trend_available)
        self.assertEqual(trend.direction, PortfolioTrendDirection.DELTA_ONLY)
        self.assertEqual(trend.delta, 10.0)

    def test_three_snapshots_can_report_improving_metric_trend(self) -> None:
        result = _trend_result(
            (
                make_pi3_snapshot(snapshot_id=1, market_date_et="2026-06-09", technical_score=40),
                make_pi3_snapshot(snapshot_id=2, market_date_et="2026-06-10", technical_score=50),
                make_pi3_snapshot(snapshot_id=3, market_date_et="2026-06-11", technical_score=60),
            )
        )

        trend = _metric(result, "technical_score", "DRAM")
        self.assertTrue(result.trend_available)
        self.assertEqual(trend.direction, PortfolioTrendDirection.IMPROVING)
        self.assertTrue(trend.material)
        self.assertEqual(trend.interval_directions, (1, 1))

    def test_three_snapshots_can_report_deteriorating_metric_trend(self) -> None:
        result = _trend_result(
            (
                make_pi3_snapshot(snapshot_id=1, market_date_et="2026-06-09", technical_score=65),
                make_pi3_snapshot(snapshot_id=2, market_date_et="2026-06-10", technical_score=55),
                make_pi3_snapshot(snapshot_id=3, market_date_et="2026-06-11", technical_score=45),
            )
        )

        trend = _metric(result, "technical_score", "DRAM")
        self.assertEqual(trend.direction, PortfolioTrendDirection.DETERIORATING)
        self.assertTrue(trend.material)

    def test_below_threshold_movement_is_flat(self) -> None:
        result = _trend_result(
            (
                make_pi3_snapshot(snapshot_id=1, market_date_et="2026-06-09", technical_score=50),
                make_pi3_snapshot(snapshot_id=2, market_date_et="2026-06-10", technical_score=52),
                make_pi3_snapshot(snapshot_id=3, market_date_et="2026-06-11", technical_score=54),
            )
        )

        trend = _metric(result, "technical_score", "DRAM")
        self.assertEqual(trend.direction, PortfolioTrendDirection.FLAT)
        self.assertFalse(trend.material)
        self.assertIn("below materiality", " ".join(trend.limitations).lower())

    def test_inconsistent_direction_is_mixed_or_volatile(self) -> None:
        result = _trend_result(
            (
                make_pi3_snapshot(snapshot_id=1, market_date_et="2026-06-09", technical_score=50),
                make_pi3_snapshot(snapshot_id=2, market_date_et="2026-06-10", technical_score=70),
                make_pi3_snapshot(snapshot_id=3, market_date_et="2026-06-11", technical_score=60),
            )
        )

        trend = _metric(result, "technical_score", "DRAM")
        self.assertIn(
            trend.direction,
            (PortfolioTrendDirection.MIXED, PortfolioTrendDirection.VOLATILE),
        )

    def test_duplicate_snapshots_are_excluded_from_independent_trend_counts(self) -> None:
        duplicate = make_pi3_snapshot(
            snapshot_id=1,
            market_date_et="2026-06-09",
            captured_at_utc="2026-06-09T14:00:00Z",
            technical_score=45,
        )
        latest_duplicate = replace(
            duplicate,
            snapshot_id=2,
            captured_at_utc="2026-06-09T14:30:00Z",
            captured_at_israel="2026-06-09T14:30:00+03:00",
        )
        later = make_pi3_snapshot(snapshot_id=3, market_date_et="2026-06-10", technical_score=60)

        result = _trend_result((duplicate, latest_duplicate, later))

        self.assertEqual(result.independent_snapshot_ids, (2, 3))
        self.assertEqual(result.excluded_duplicate_snapshot_ids, (1,))
        self.assertFalse(result.trend_available)

    def test_near_duplicate_snapshots_are_excluded_from_independent_trend_counts(self) -> None:
        first = make_pi3_snapshot(
            snapshot_id=1,
            market_date_et="2026-06-09",
            captured_at_utc="2026-06-09T14:00:00Z",
            technical_score=50,
        )
        near = make_pi3_snapshot(
            snapshot_id=2,
            market_date_et="2026-06-09",
            captured_at_utc="2026-06-09T14:30:00Z",
            technical_score=51,
        )
        later = make_pi3_snapshot(snapshot_id=3, market_date_et="2026-06-10", technical_score=60)

        result = _trend_result((first, near, later))

        self.assertEqual(result.independent_snapshot_ids, (2, 3))
        self.assertEqual(result.excluded_near_duplicate_snapshot_ids, (1,))
        self.assertIn("near-duplicate", " ".join(result.limitations).lower())

    def test_rank_movement_with_insufficient_score_margin_is_rank_churn(self) -> None:
        snapshots = (
            _with_rankings(
                make_pi3_snapshot(snapshot_id=1, market_date_et="2026-06-09"),
                PortfolioSnapshotRankName.ATTENTION_FIRST,
                (("DRAM", 1, 51.0), ("MNTS", 2, 49.0)),
            ),
            _with_rankings(
                make_pi3_snapshot(snapshot_id=2, market_date_et="2026-06-10"),
                PortfolioSnapshotRankName.ATTENTION_FIRST,
                (("MNTS", 1, 52.0), ("DRAM", 2, 50.0)),
            ),
            _with_rankings(
                make_pi3_snapshot(snapshot_id=3, market_date_et="2026-06-11"),
                PortfolioSnapshotRankName.ATTENTION_FIRST,
                (("MNTS", 1, 52.0), ("DRAM", 2, 50.0)),
            ),
        )

        trend = _rank(_trend_result(snapshots), PortfolioSnapshotRankName.ATTENTION_FIRST)

        self.assertEqual(trend.direction, PortfolioTrendDirection.RANK_CHURN)
        self.assertFalse(trend.material)
        self.assertTrue(trend.rank_churn)

    def test_named_rank_movement_works(self) -> None:
        snapshots = (
            _with_rankings(
                make_pi3_snapshot(snapshot_id=1, market_date_et="2026-06-09"),
                PortfolioSnapshotRankName.ATTENTION_FIRST,
                (("DRAM", 1, 90.0), ("MNTS", 2, 70.0)),
            ),
            _with_rankings(
                make_pi3_snapshot(snapshot_id=2, market_date_et="2026-06-10"),
                PortfolioSnapshotRankName.ATTENTION_FIRST,
                (("DRAM", 1, 88.0), ("MNTS", 2, 72.0)),
            ),
            _with_rankings(
                make_pi3_snapshot(snapshot_id=3, market_date_et="2026-06-11"),
                PortfolioSnapshotRankName.ATTENTION_FIRST,
                (("MNTS", 1, 92.0), ("DRAM", 2, 70.0)),
            ),
        )

        result = _trend_result(snapshots)
        trend = _rank(result, PortfolioSnapshotRankName.ATTENTION_FIRST)

        self.assertEqual({rank.ranking_name for rank in result.rank_trends}, set(PortfolioSnapshotRankName))
        self.assertEqual(trend.direction, PortfolioTrendDirection.CHANGED)
        self.assertTrue(trend.material)
        self.assertEqual(trend.baseline_symbol, "DRAM")
        self.assertEqual(trend.current_symbol, "MNTS")

    def test_health_score_trend_uses_hysteresis_and_materiality(self) -> None:
        result = _trend_result(
            (
                make_pi3_health_snapshot(
                    snapshot_id=1,
                    market_date_et="2026-06-09",
                    broker_pnls=(-500.0, -500.0),
                    technical_scores=(50, 50),
                    support_distances=(3.0, 3.0),
                ),
                make_pi3_health_snapshot(
                    snapshot_id=2,
                    market_date_et="2026-06-10",
                    broker_pnls=(-450.0, -450.0),
                    technical_scores=(53, 53),
                    support_distances=(4.0, 4.0),
                ),
                make_pi3_health_snapshot(
                    snapshot_id=3,
                    market_date_et="2026-06-11",
                    broker_pnls=(-335.0, -335.0),
                    technical_scores=(57, 57),
                    support_distances=(5.5, 5.5),
                ),
            )
        )

        self.assertEqual(result.health_trend.direction, PortfolioTrendDirection.FLAT)
        self.assertFalse(result.health_trend.material)
        self.assertIn("hysteresis", " ".join(result.health_trend.limitations).lower())

    def test_coverage_driven_health_trend_is_labeled_coverage_driven(self) -> None:
        result = _trend_result(
            (
                make_pi3_health_snapshot(
                    snapshot_id=1,
                    market_date_et="2026-06-09",
                    broker_pnls=(100.0, None),
                    market_values=(10000.0, None),
                    support_distances=(10.0, None),
                    technical_scores=(70, None),
                    confidence_scores=(55, 55),
                ),
                make_pi3_health_snapshot(
                    snapshot_id=2,
                    market_date_et="2026-06-10",
                    broker_pnls=(100.0, 100.0),
                    market_values=(10000.0, 10000.0),
                    support_distances=(10.0, 10.0),
                    technical_scores=(70, 70),
                    confidence_scores=(75, 75),
                ),
                make_pi3_health_snapshot(
                    snapshot_id=3,
                    market_date_et="2026-06-11",
                    broker_pnls=(100.0, 100.0),
                    market_values=(10000.0, 10000.0),
                    support_distances=(10.0, 10.0),
                    technical_scores=(70, 70),
                    confidence_scores=(85, 85),
                ),
            )
        )

        self.assertEqual(result.health_trend.direction, PortfolioTrendDirection.COVERAGE_DRIVEN)
        self.assertTrue(result.health_trend.coverage_driven)

    def test_structured_trend_result_contains_no_forbidden_trading_language(self) -> None:
        result = _trend_result(
            (
                make_pi3_snapshot(snapshot_id=1, market_date_et="2026-06-09", technical_score=40),
                make_pi3_snapshot(snapshot_id=2, market_date_et="2026-06-10", technical_score=50),
                make_pi3_snapshot(snapshot_id=3, market_date_et="2026-06-11", technical_score=60),
            )
        )

        result_text = repr(result).lower()

        for word in ("buy", "sell", "add", "trim", "stop", "exit", "enter"):
            self.assertNotIn(word, result_text)


def _trend_result(snapshots: tuple[PortfolioSnapshot, ...]):
    request = PortfolioPI3Request(
        portfolio_scope_id="scope-main",
        window=PortfolioTrendWindowRequest(policy=PortfolioTrendWindowPolicy.ALL_AVAILABLE),
    )
    selection = select_trend_window(snapshots, request)
    return compute_portfolio_trends(selection)


def _metric(result, metric_name: str, subject: str):
    return next(
        trend
        for trend in result.metric_trends
        if trend.metric_name == metric_name and trend.subject == subject
    )


def _rank(result, ranking_name: PortfolioSnapshotRankName):
    return next(trend for trend in result.rank_trends if trend.ranking_name is ranking_name)


def _with_rankings(
    snapshot: PortfolioSnapshot,
    ranking_name: PortfolioSnapshotRankName,
    rows: tuple[tuple[str, int, float], ...],
) -> PortfolioSnapshot:
    rankings = tuple(
        PortfolioSnapshotRanking(
            ranking_name=ranking_name,
            ranking_method="pi1_deterministic",
            ranking_version="pi1_ranking_v1",
            canonical_symbol=symbol,
            rank=rank,
            score=score,
            label=f"{ranking_name.value}:{symbol}",
        )
        for symbol, rank, score in rows
    )
    return replace(snapshot, rankings=rankings)


if __name__ == "__main__":
    unittest.main()
