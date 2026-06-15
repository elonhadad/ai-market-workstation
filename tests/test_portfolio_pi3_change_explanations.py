from __future__ import annotations

import unittest
from dataclasses import replace

from ai_market_workstation.models import (
    Freshness,
    PortfolioChangeExplanationDirection,
    PortfolioChangeExplanationScope,
    PortfolioPI3Request,
    PortfolioSnapshot,
    PortfolioSnapshotPosition,
    PortfolioSnapshotRanking,
    PortfolioSnapshotRankName,
    PortfolioTrendWindowPolicy,
    PortfolioTrendWindowRequest,
)
from ai_market_workstation.portfolio_pi3 import explain_portfolio_change, select_trend_window
from tests.fixtures.portfolio_pi3_fixtures import make_pi3_snapshot


class PortfolioPI3ChangeExplanationTests(unittest.TestCase):
    def test_no_baseline_returns_unavailable(self) -> None:
        result = _explanation((_snapshot(snapshot_id=1, date="2026-06-09"),))

        self.assertFalse(result.explanation_available)
        self.assertEqual(result.direction, PortfolioChangeExplanationDirection.UNAVAILABLE)
        self.assertIn("fewer than two", " ".join(result.limitations).lower())

    def test_below_threshold_movement_returns_no_material_change(self) -> None:
        result = _explanation(
            (
                _snapshot(snapshot_id=1, date="2026-06-09", technical_score=50),
                _snapshot(snapshot_id=2, date="2026-06-10", technical_score=53),
            )
        )

        self.assertTrue(result.explanation_available)
        self.assertEqual(result.direction, PortfolioChangeExplanationDirection.NO_MATERIAL_CHANGE)
        self.assertEqual(result.explanation_scope, PortfolioChangeExplanationScope.NO_MATERIAL_CHANGE)
        self.assertFalse(result.broad_interpretive_movement)

    def test_pnl_only_material_deterioration_is_metric_specific(self) -> None:
        result = _explanation(
            (
                _snapshot(snapshot_id=1, date="2026-06-09", pnl=0.0),
                _snapshot(snapshot_id=2, date="2026-06-10", pnl=-150.0),
            )
        )

        self.assertEqual(result.direction, PortfolioChangeExplanationDirection.DETERIORATION)
        self.assertEqual(result.explanation_scope, PortfolioChangeExplanationScope.METRIC_SPECIFIC)
        self.assertFalse(result.broad_interpretive_movement)
        self.assertEqual([metric.metric_name for metric in result.material_metrics], ["broker_pnl"])

    def test_technical_and_support_deterioration_is_broad(self) -> None:
        result = _explanation(
            (
                _snapshot(snapshot_id=1, date="2026-06-09", technical_score=70, support_distance=12.0),
                _snapshot(snapshot_id=2, date="2026-06-10", technical_score=55, support_distance=5.0),
            )
        )

        self.assertEqual(result.direction, PortfolioChangeExplanationDirection.DETERIORATION)
        self.assertEqual(result.explanation_scope, PortfolioChangeExplanationScope.BROAD_INTERPRETIVE)
        self.assertTrue(result.broad_interpretive_movement)
        self.assertGreaterEqual(result.material_metric_count, 2)

    def test_pnl_improves_but_technical_worsens_is_mixed(self) -> None:
        result = _explanation(
            (
                _snapshot(snapshot_id=1, date="2026-06-09", pnl=-400.0, technical_score=70),
                _snapshot(snapshot_id=2, date="2026-06-10", pnl=100.0, technical_score=55),
            )
        )

        self.assertEqual(result.direction, PortfolioChangeExplanationDirection.MIXED)
        self.assertEqual(result.explanation_scope, PortfolioChangeExplanationScope.MIXED)
        self.assertIn("mixed", " ".join(result.limitations).lower())

    def test_rank_movement_confirms_deterioration(self) -> None:
        snapshots = (
            _with_rankings(
                _snapshot(snapshot_id=1, date="2026-06-09", technical_score=70, support_distance=12.0),
                PortfolioSnapshotRankName.ATTENTION_FIRST,
                (("MNTS", 1, 90.0), ("DRAM", 2, 70.0)),
            ),
            _with_rankings(
                _snapshot(snapshot_id=2, date="2026-06-10", technical_score=55, support_distance=5.0),
                PortfolioSnapshotRankName.ATTENTION_FIRST,
                (("DRAM", 1, 95.0), ("MNTS", 2, 70.0)),
            ),
        )

        result = _explanation(snapshots)

        self.assertEqual(result.direction, PortfolioChangeExplanationDirection.DETERIORATION)
        self.assertIn("attention_first", result.rank_confirmations)
        self.assertEqual(result.rank_conflicts, ())

    def test_recurring_risk_confirms_deterioration(self) -> None:
        result = _explanation(
            (
                _snapshot(snapshot_id=1, date="2026-06-09", technical_score=70, support_distance=2.0),
                _snapshot(snapshot_id=2, date="2026-06-10", technical_score=55, support_distance=2.5),
                _snapshot(snapshot_id=3, date="2026-06-11", technical_score=50, support_distance=3.0),
            )
        )

        self.assertEqual(result.direction, PortfolioChangeExplanationDirection.DETERIORATION)
        self.assertIn("support_pressure", result.recurring_risk_confirmations)

    def test_data_quality_only_improvement_is_coverage_driven(self) -> None:
        result = _explanation(
            (
                _snapshot(
                    snapshot_id=1,
                    date="2026-06-09",
                    data_quality_score=70.0,
                    freshness=Freshness.STALE_CACHE,
                ),
                _snapshot(
                    snapshot_id=2,
                    date="2026-06-10",
                    data_quality_score=5.0,
                    freshness=Freshness.REALTIME,
                ),
            )
        )

        self.assertEqual(result.direction, PortfolioChangeExplanationDirection.COVERAGE_DRIVEN)
        self.assertEqual(result.explanation_scope, PortfolioChangeExplanationScope.COVERAGE_DRIVEN)
        self.assertTrue(result.coverage_driven)
        self.assertIn("coverage-driven", " ".join(result.limitations).lower())

    def test_pnl_source_mismatch_limits_explanation(self) -> None:
        result = _explanation(
            (
                _snapshot(snapshot_id=1, date="2026-06-09", pnl=-150.0, pnl_source="estimated"),
                _snapshot(snapshot_id=2, date="2026-06-10", pnl=-350.0, pnl_source="broker_reported"),
            )
        )

        self.assertTrue(result.pnl_source_mismatch)
        self.assertIn("pnl_source_mismatch:65", result.confidence_caps)
        self.assertIn("source mismatch", " ".join(result.limitations).lower())

    def test_structured_explanation_contains_no_forbidden_trading_language(self) -> None:
        result = _explanation(
            (
                _snapshot(snapshot_id=1, date="2026-06-09", technical_score=70, support_distance=12.0),
                _snapshot(snapshot_id=2, date="2026-06-10", technical_score=55, support_distance=5.0),
            )
        )

        result_text = repr(result).lower()

        for word in ("buy", "sell", "add", "trim", "stop", "exit", "enter"):
            self.assertNotIn(word, result_text)


def _explanation(snapshots: tuple[PortfolioSnapshot, ...]):
    request = PortfolioPI3Request(
        portfolio_scope_id="scope-main",
        window=PortfolioTrendWindowRequest(policy=PortfolioTrendWindowPolicy.ALL_AVAILABLE),
    )
    selection = select_trend_window(snapshots, request)
    return explain_portfolio_change(selection, subject="DRAM")


def _snapshot(
    *,
    snapshot_id: int,
    date: str,
    pnl: float = 0.0,
    market_value: float = 10000.0,
    support_distance: float = 12.0,
    technical_score: int = 65,
    attention_score: float = 50.0,
    confidence_score: int = 70,
    data_quality_score: float = 0.0,
    freshness: Freshness = Freshness.REALTIME,
    pnl_source: str = "broker_reported",
) -> PortfolioSnapshot:
    snapshot = make_pi3_snapshot(
        snapshot_id=snapshot_id,
        market_date_et=date,
        broker_pnl=pnl,
        support_distance_pct=support_distance,
        technical_score=technical_score,
        attention_score=attention_score,
    )
    positions = tuple(
        _replace_dram_position(
            position,
            market_value=market_value,
            pnl=pnl,
            support_distance=support_distance,
            technical_score=technical_score,
            attention_score=attention_score,
            confidence_score=confidence_score,
            data_quality_score=data_quality_score,
            freshness=freshness,
            pnl_source=pnl_source,
        )
        if position.canonical_symbol == "DRAM"
        else replace(
            position,
            broker_pnl=0.0,
            broker_pnl_pct=0.0,
            support_distance_pct=12.0,
            technical_score=65,
            attention_score=40.0,
            data_quality_score=0.0,
            confidence_score=70,
            freshness=Freshness.REALTIME,
        )
        for position in snapshot.positions
    )
    return replace(
        snapshot,
        positions=positions,
        total_market_value=sum(position.market_value or 0.0 for position in positions),
        total_broker_reported_pnl=sum(position.broker_pnl or 0.0 for position in positions),
    )


def _replace_dram_position(
    position: PortfolioSnapshotPosition,
    *,
    market_value: float,
    pnl: float,
    support_distance: float,
    technical_score: int,
    attention_score: float,
    confidence_score: int,
    data_quality_score: float,
    freshness: Freshness,
    pnl_source: str,
) -> PortfolioSnapshotPosition:
    return replace(
        position,
        market_value=market_value,
        broker_pnl=pnl,
        broker_pnl_pct=(pnl / market_value) * 100.0 if market_value else None,
        pnl_source=pnl_source,
        support_distance_pct=support_distance,
        technical_score=technical_score,
        attention_score=attention_score,
        data_quality_score=data_quality_score,
        confidence_score=confidence_score,
        freshness=freshness,
        health_score_inputs={
            "attention_score": attention_score,
            "data_quality_score": data_quality_score,
            "support_distance_pct": support_distance,
            "technical_score": float(technical_score),
            "broker_pnl_available": 1.0,
            "market_value_available": 1.0,
        },
    )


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
