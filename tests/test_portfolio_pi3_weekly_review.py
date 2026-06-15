from __future__ import annotations

import re
import unittest
from dataclasses import replace

from ai_market_workstation.models import (
    Freshness,
    PortfolioPI3Request,
    PortfolioReviewWorkflow,
    PortfolioSnapshot,
    PortfolioSnapshotPosition,
    PortfolioTrendDirection,
    PortfolioTrendWindowPolicy,
    PortfolioTrendWindowRequest,
    PortfolioWeeklySummaryMode,
    SnapshotKind,
)
from ai_market_workstation.portfolio_pi3 import (
    build_review_assistant,
    build_weekly_portfolio_summary,
)
from tests.fixtures.portfolio_pi3_fixtures import make_pi3_snapshot


class PortfolioPI3WeeklyReviewTests(unittest.TestCase):
    def test_one_snapshot_weekly_status_only(self) -> None:
        result = _weekly((_snapshot(snapshot_id=1, date="2026-06-10"),))

        self.assertTrue(result.result_available)
        self.assertEqual(result.summary_mode, PortfolioWeeklySummaryMode.CURRENT_STATUS_ONLY)
        self.assertFalse(result.weekly_trend_available)
        self.assertIsNotNone(result.current_health_score)
        self.assertIn("status only", " ".join(result.limitations).lower())

    def test_two_snapshots_low_confidence_start_to_end_summary(self) -> None:
        result = _weekly(
            (
                _snapshot(snapshot_id=1, date="2026-06-08", technical_score=70),
                _snapshot(snapshot_id=2, date="2026-06-10", technical_score=55),
            )
        )

        self.assertEqual(result.summary_mode, PortfolioWeeklySummaryMode.START_TO_END)
        self.assertTrue(result.low_confidence)
        self.assertFalse(result.weekly_trend_available)
        self.assertIn("weekly_two_snapshots:60", result.confidence_caps)

    def test_three_snapshots_weekly_trend_allowed(self) -> None:
        result = _weekly(
            (
                _snapshot(snapshot_id=1, date="2026-06-08", technical_score=70, support_distance=12.0),
                _snapshot(snapshot_id=2, date="2026-06-09", technical_score=60, support_distance=8.0),
                _snapshot(snapshot_id=3, date="2026-06-10", technical_score=55, support_distance=5.0),
            )
        )

        self.assertEqual(result.summary_mode, PortfolioWeeklySummaryMode.TREND)
        self.assertTrue(result.weekly_trend_available)
        self.assertTrue(result.material_deteriorations)

    def test_current_week_is_labeled_week_to_date(self) -> None:
        result = _weekly(
            (
                _snapshot(snapshot_id=1, date="2026-06-08"),
                _snapshot(snapshot_id=2, date="2026-06-10"),
            )
        )

        self.assertTrue(result.week_to_date)
        self.assertEqual(result.week_start_market_date_et, "2026-06-08")
        self.assertEqual(result.week_end_market_date_et, "2026-06-10")
        self.assertIn("week-to-date", result.week_label)

    def test_last_completed_week_selection(self) -> None:
        result = _weekly(
            (
                _snapshot(snapshot_id=1, date="2026-06-08"),
                _snapshot(snapshot_id=2, date="2026-06-10"),
                _snapshot(snapshot_id=3, date="2026-06-12"),
                _snapshot(snapshot_id=4, date="2026-06-15"),
            ),
            policy=PortfolioTrendWindowPolicy.LAST_COMPLETED_WEEK,
        )

        self.assertFalse(result.week_to_date)
        self.assertEqual(result.week_start_market_date_et, "2026-06-08")
        self.assertEqual(result.week_end_market_date_et, "2026-06-12")
        self.assertEqual(result.snapshot_ids, (1, 2, 3))

    def test_missing_no_capture_days_are_disclosed(self) -> None:
        result = _weekly(
            (
                _snapshot(snapshot_id=1, date="2026-06-08"),
                _snapshot(snapshot_id=2, date="2026-06-10"),
            )
        )

        self.assertIn("2026-06-09", result.no_capture_market_dates_et)
        self.assertIn("no-capture", " ".join(result.limitations).lower())

    def test_no_material_movers_output(self) -> None:
        result = _weekly(
            (
                _snapshot(snapshot_id=1, date="2026-06-08", technical_score=65),
                _snapshot(snapshot_id=2, date="2026-06-09", technical_score=66),
                _snapshot(snapshot_id=3, date="2026-06-10", technical_score=67),
            )
        )

        self.assertTrue(result.no_material_movers)
        self.assertEqual(result.material_improvements, ())
        self.assertEqual(result.material_deteriorations, ())
        self.assertIn("no material improvements or deteriorations", " ".join(result.limitations).lower())

    def test_review_queue_includes_evidence_snapshots_and_limitations(self) -> None:
        result = _weekly(
            (
                _snapshot(snapshot_id=1, date="2026-06-08", technical_score=70, support_distance=2.0),
                _snapshot(snapshot_id=2, date="2026-06-09", technical_score=55, support_distance=2.5),
                _snapshot(snapshot_id=3, date="2026-06-10", technical_score=50, support_distance=3.0),
            )
        )

        self.assertTrue(result.review_queue)
        self.assertTrue(any(item.evidence_snapshot_ids for item in result.review_queue))
        self.assertTrue(any(item.limitations for item in result.review_queue))
        self.assertTrue(any(item.suggested_review_question for item in result.review_queue))

    def test_last_review_workflow_requires_review_snapshot(self) -> None:
        result = _review(
            (
                _snapshot(snapshot_id=1, date="2026-06-08"),
                _snapshot(snapshot_id=2, date="2026-06-10"),
            ),
            workflow=PortfolioReviewWorkflow.LAST_REVIEW,
        )

        self.assertFalse(result.result_available)
        self.assertTrue(result.requires_review_snapshot)
        self.assertIn("review snapshot", " ".join(result.limitations).lower())

    def test_fresh_snapshot_suggestion_does_not_capture(self) -> None:
        result = _review((), anchor="2026-06-10")

        self.assertFalse(result.result_available)
        self.assertTrue(result.fresh_snapshot_suggested)
        self.assertFalse(result.snapshot_capture_attempted)

    def test_review_wording_contains_no_forbidden_trading_language(self) -> None:
        result = _weekly(
            (
                _snapshot(snapshot_id=1, date="2026-06-08", technical_score=70, support_distance=12.0),
                _snapshot(snapshot_id=2, date="2026-06-09", technical_score=60, support_distance=8.0),
                _snapshot(snapshot_id=3, date="2026-06-10", technical_score=55, support_distance=5.0),
            )
        )
        review_text = " ".join(
            (
                result.advisory_note,
                *(
                    " ".join(
                        (
                            item.review_reason,
                            item.current_rank_or_metric,
                            item.suggested_review_question,
                            *item.limitations,
                        )
                    )
                    for item in result.review_queue
                ),
            )
        ).lower()

        for word in ("buy", "sell", "hold", "add", "trim", "stop"):
            self.assertIsNone(re.search(rf"\b{word}\b", review_text))
        self.assertNotIn("action-plan", review_text)
        self.assertNotIn("action plan", review_text)


def _weekly(
    snapshots: tuple[PortfolioSnapshot, ...],
    *,
    policy: PortfolioTrendWindowPolicy = PortfolioTrendWindowPolicy.WEEK_TO_DATE,
    anchor: str | None = None,
):
    request = PortfolioPI3Request(
        portfolio_scope_id="scope-main",
        window=PortfolioTrendWindowRequest(policy=policy, anchor_market_date_et=anchor),
    )
    return build_weekly_portfolio_summary(snapshots, request)


def _review(
    snapshots: tuple[PortfolioSnapshot, ...],
    *,
    workflow: PortfolioReviewWorkflow = PortfolioReviewWorkflow.WEEKLY_SUMMARY,
    anchor: str | None = None,
):
    request = PortfolioPI3Request(
        portfolio_scope_id="scope-main",
        window=PortfolioTrendWindowRequest(
            policy=PortfolioTrendWindowPolicy.WEEK_TO_DATE,
            anchor_market_date_et=anchor,
        ),
    )
    return build_review_assistant(snapshots, request, workflow=workflow)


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
    snapshot_kind: SnapshotKind = SnapshotKind.CAPTURE,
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
        snapshot_kind=snapshot_kind,
        review_note="review baseline" if snapshot_kind is SnapshotKind.REVIEW else None,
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
