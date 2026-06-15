from __future__ import annotations

import unittest
from dataclasses import replace

from ai_market_workstation.models import (
    Freshness,
    PortfolioPI3Request,
    PortfolioRecurringRiskStatus,
    PortfolioSnapshot,
    PortfolioSnapshotPosition,
    PortfolioSnapshotRanking,
    PortfolioSnapshotRankName,
    PortfolioTrendWindowPolicy,
    PortfolioTrendWindowRequest,
)
from ai_market_workstation.portfolio_pi3 import compute_recurring_risks, select_trend_window
from tests.fixtures.portfolio_pi3_fixtures import make_pi3_snapshot


class PortfolioPI3RecurringRiskEngineTests(unittest.TestCase):
    def test_no_snapshots_returns_recurrence_unavailable(self) -> None:
        result = _recurring_result(())

        self.assertFalse(result.result_available)
        self.assertFalse(result.recurrence_available)
        self.assertEqual(result.independent_snapshot_count, 0)
        self.assertIn("insufficient", " ".join(result.limitations).lower())

    def test_one_snapshot_returns_recurrence_unavailable(self) -> None:
        result = _recurring_result((_snapshot(snapshot_id=1, date="2026-06-09", pnl=-400.0),))

        self.assertFalse(result.result_available)
        self.assertFalse(result.recurrence_available)
        self.assertEqual(result.independent_snapshot_ids, (1,))
        self.assertIn("fewer than two", " ".join(result.limitations).lower())

    def test_two_snapshots_can_report_recurring_but_not_persistent(self) -> None:
        result = _recurring_result(
            (
                _snapshot(snapshot_id=1, date="2026-06-09", pnl=-400.0),
                _snapshot(snapshot_id=2, date="2026-06-10", pnl=-450.0),
            )
        )

        risk = _risk(result, "negative_pnl_drag", "DRAM")

        self.assertEqual(risk.status, PortfolioRecurringRiskStatus.RECURRING)
        self.assertTrue(risk.active)
        self.assertFalse(risk.persistent)
        self.assertEqual(risk.observed_snapshot_ids, (1, 2))
        self.assertIn("not persistent", " ".join(risk.limitations).lower())

    def test_three_snapshots_can_report_persistent_when_severity_is_at_least_70_percent(self) -> None:
        result = _recurring_result(
            (
                _snapshot(snapshot_id=1, date="2026-06-09", support_distance=2.0),
                _snapshot(snapshot_id=2, date="2026-06-10", support_distance=3.0),
                _snapshot(snapshot_id=3, date="2026-06-11", support_distance=2.5),
            )
        )

        risk = _risk(result, "support_pressure", "DRAM")

        self.assertEqual(risk.status, PortfolioRecurringRiskStatus.PERSISTENT)
        self.assertTrue(risk.active)
        self.assertTrue(risk.persistent)
        self.assertEqual(risk.occurrence_count, 3)

    def test_repeated_rank_label_below_severity_is_not_recurring(self) -> None:
        snapshots = tuple(
            _with_rankings(
                _snapshot(snapshot_id=index, date=date, technical_score=55),
                PortfolioSnapshotRankName.WEAKEST_TECHNICAL,
                (("DRAM", 1, 55.0), ("MNTS", 2, 70.0)),
            )
            for index, date in enumerate(("2026-06-09", "2026-06-10", "2026-06-11"), start=1)
        )

        risk = _risk(_recurring_result(snapshots), "weakest_technical", "DRAM")

        self.assertEqual(risk.status, PortfolioRecurringRiskStatus.ABSENT)
        self.assertFalse(risk.active)
        self.assertEqual(risk.occurrence_count, 0)
        self.assertIn("severity", " ".join(risk.limitations).lower())

    def test_rank_score_margin_too_small_is_churn_not_recurring(self) -> None:
        snapshots = tuple(
            _with_rankings(
                _snapshot(snapshot_id=index, date=date, attention_score=82.0),
                PortfolioSnapshotRankName.ATTENTION_FIRST,
                (("DRAM", 1, 82.0), ("MNTS", 2, 80.0)),
            )
            for index, date in enumerate(("2026-06-09", "2026-06-10", "2026-06-11"), start=1)
        )

        risk = _risk(_recurring_result(snapshots), "attention_first", "DRAM")

        self.assertEqual(risk.status, PortfolioRecurringRiskStatus.RANK_CHURN)
        self.assertFalse(risk.active)
        self.assertTrue(risk.rank_churn)

    def test_latest_snapshot_resolved_is_historical_resolved_not_active(self) -> None:
        result = _recurring_result(
            (
                _snapshot(snapshot_id=1, date="2026-06-09", support_distance=2.0),
                _snapshot(snapshot_id=2, date="2026-06-10", support_distance=3.0),
                _snapshot(snapshot_id=3, date="2026-06-11", support_distance=12.0),
            )
        )

        risk = _risk(result, "support_pressure", "DRAM")

        self.assertEqual(risk.status, PortfolioRecurringRiskStatus.HISTORICAL_RESOLVED)
        self.assertFalse(risk.active)
        self.assertFalse(risk.persistent)
        self.assertEqual(risk.latest_observed_snapshot_id, 2)

    def test_duplicate_snapshots_are_excluded_from_recurrence_counts(self) -> None:
        duplicate = _snapshot(
            snapshot_id=1,
            date="2026-06-09",
            captured_at_utc="2026-06-09T14:00:00Z",
            support_distance=2.0,
        )
        latest_duplicate = replace(
            duplicate,
            snapshot_id=2,
            captured_at_utc="2026-06-09T14:30:00Z",
            captured_at_israel="2026-06-09T14:30:00+03:00",
        )
        later = _snapshot(snapshot_id=3, date="2026-06-10", support_distance=2.5)

        result = _recurring_result((duplicate, latest_duplicate, later))
        risk = _risk(result, "support_pressure", "DRAM")

        self.assertEqual(result.independent_snapshot_ids, (2, 3))
        self.assertEqual(result.excluded_duplicate_snapshot_ids, (1,))
        self.assertEqual(risk.occurrence_count, 2)
        self.assertEqual(risk.status, PortfolioRecurringRiskStatus.RECURRING)

    def test_near_duplicate_snapshots_are_excluded_from_recurrence_counts(self) -> None:
        first = _snapshot(
            snapshot_id=1,
            date="2026-06-09",
            captured_at_utc="2026-06-09T14:00:00Z",
            technical_score=55,
        )
        near = _snapshot(
            snapshot_id=2,
            date="2026-06-09",
            captured_at_utc="2026-06-09T14:30:00Z",
            technical_score=54,
        )
        later = _snapshot(snapshot_id=3, date="2026-06-10", technical_score=35)

        result = _recurring_result((first, near, later))
        risk = _risk(result, "technical_weakness", "DRAM")

        self.assertEqual(result.independent_snapshot_ids, (2, 3))
        self.assertEqual(result.excluded_near_duplicate_snapshot_ids, (1,))
        self.assertTrue(result.recurrence_available)
        self.assertEqual(risk.status, PortfolioRecurringRiskStatus.ABSENT)
        self.assertIn("near-duplicate", " ".join(result.limitations).lower())

    def test_data_quality_recurrence_is_labeled_data_quality(self) -> None:
        result = _recurring_result(
            (
                _snapshot(snapshot_id=1, date="2026-06-09", market_value=30000.0, freshness=Freshness.STALE_CACHE),
                _snapshot(snapshot_id=2, date="2026-06-10", market_value=30000.0, freshness=Freshness.STALE_CACHE),
                _snapshot(snapshot_id=3, date="2026-06-11", market_value=30000.0, freshness=Freshness.STALE_CACHE),
            )
        )

        risk = _risk(result, "data_quality_recurrence", "DRAM")

        self.assertEqual(risk.status, PortfolioRecurringRiskStatus.PERSISTENT)
        self.assertEqual(risk.category, "data_quality")
        self.assertTrue(risk.data_quality_driven)
        self.assertNotEqual(risk.category, "market")

    def test_confidence_caps_and_limitations_appear(self) -> None:
        result = _recurring_result(
            (
                _snapshot(
                    snapshot_id=1,
                    date="2026-06-09",
                    pnl=-400.0,
                    engine_version="portfolio_engine_v1",
                ),
                _snapshot(
                    snapshot_id=2,
                    date="2026-06-10",
                    pnl=-450.0,
                    engine_version="portfolio_engine_v2",
                ),
            )
        )
        risk = _risk(result, "negative_pnl_drag", "DRAM")

        self.assertIn("engine_version_mismatch:65", result.confidence_caps)
        self.assertIn("two_snapshots_recurring_only:60", result.confidence_caps)
        self.assertLessEqual(risk.confidence, 60)
        self.assertTrue(result.limitations)
        self.assertTrue(risk.limitations)

    def test_structured_recurring_risk_result_contains_no_forbidden_trading_language(self) -> None:
        result = _recurring_result(
            (
                _snapshot(snapshot_id=1, date="2026-06-09", support_distance=2.0),
                _snapshot(snapshot_id=2, date="2026-06-10", support_distance=2.5),
                _snapshot(snapshot_id=3, date="2026-06-11", support_distance=3.0),
            )
        )

        result_text = repr(result).lower()

        for word in ("buy", "sell", "add", "trim", "stop", "exit", "enter"):
            self.assertNotIn(word, result_text)


def _recurring_result(snapshots: tuple[PortfolioSnapshot, ...]):
    request = PortfolioPI3Request(
        portfolio_scope_id="scope-main",
        window=PortfolioTrendWindowRequest(policy=PortfolioTrendWindowPolicy.ALL_AVAILABLE),
    )
    selection = select_trend_window(snapshots, request)
    return compute_recurring_risks(selection)


def _risk(result, lens: str, symbol: str):
    return next(risk for risk in result.risks if risk.lens == lens and risk.symbol == symbol)


def _snapshot(
    *,
    snapshot_id: int,
    date: str,
    captured_at_utc: str | None = None,
    pnl: float = 0.0,
    market_value: float = 10000.0,
    support_distance: float = 12.0,
    technical_score: int = 65,
    attention_score: float = 50.0,
    confidence_score: int = 70,
    data_quality_score: float = 0.0,
    freshness: Freshness = Freshness.REALTIME,
    engine_version: str = "portfolio_engine_v1",
) -> PortfolioSnapshot:
    snapshot = make_pi3_snapshot(
        snapshot_id=snapshot_id,
        market_date_et=date,
        captured_at_utc=captured_at_utc,
        broker_pnl=pnl,
        support_distance_pct=support_distance,
        technical_score=technical_score,
        attention_score=attention_score,
        engine_version=engine_version,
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
) -> PortfolioSnapshotPosition:
    return replace(
        position,
        market_value=market_value,
        broker_pnl=pnl,
        broker_pnl_pct=(pnl / market_value) * 100.0 if market_value else None,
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
