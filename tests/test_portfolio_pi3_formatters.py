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
    PortfolioTrendWindowPolicy,
    PortfolioTrendWindowRequest,
)
from ai_market_workstation.portfolio_pi3 import (
    build_review_assistant,
    build_weekly_portfolio_summary,
    compute_portfolio_trends,
    compute_recurring_risks,
    explain_portfolio_change,
    score_portfolio_health,
    select_trend_window,
)
from ai_market_workstation.portfolio_pi3_formatters import (
    format_pi3_change_explanation_report,
    format_pi3_health_report,
    format_pi3_recurring_risk_report,
    format_pi3_review_assistant_report,
    format_pi3_trend_report,
    format_pi3_weekly_summary_report,
)
from tests.fixtures.portfolio_pi3_fixtures import make_pi3_health_snapshot, make_pi3_snapshot


class PortfolioPI3FormatterTests(unittest.TestCase):
    def test_all_required_sections_render(self) -> None:
        snapshots = _weekly_snapshots()
        window = _window(snapshots)
        health_snapshot = snapshots[-1]
        outputs = (
            format_pi3_health_report(score_portfolio_health(health_snapshot), snapshot=health_snapshot),
            format_pi3_trend_report(compute_portfolio_trends(window)),
            format_pi3_recurring_risk_report(compute_recurring_risks(window)),
            format_pi3_change_explanation_report(explain_portfolio_change(window, subject="DRAM")),
            format_pi3_weekly_summary_report(build_weekly_portfolio_summary(snapshots, _weekly_request())),
            format_pi3_review_assistant_report(
                build_review_assistant(snapshots, _weekly_request(), workflow=PortfolioReviewWorkflow.WEEKLY_SUMMARY)
            ),
        )

        for output in outputs:
            with self.subTest(output=output.splitlines()[0]):
                self.assertIn("Snapshot context", output)
                self.assertIn("Confidence", output)
                self.assertIn("Limitations", output)
                self.assertIn("Risk-review note", output)
                self.assertIn("snapshot 3", output.lower())
                self.assertIn("2026-06-10T14:00:00+03:00", output)

    def test_insufficient_history_renders_unavailable_not_invented_trend(self) -> None:
        result = compute_portfolio_trends(_window((_snapshot(snapshot_id=1, date="2026-06-10"),)))

        output = format_pi3_trend_report(result)

        self.assertIn("Trend unavailable", output)
        self.assertIn("fewer than two", output.lower())
        self.assertNotIn("improving trend", output.lower())
        self.assertNotIn("deteriorating trend", output.lower())

    def test_no_material_movers_renders_no_material_movers(self) -> None:
        summary = build_weekly_portfolio_summary(
            (
                _snapshot(snapshot_id=1, date="2026-06-08", technical_score=65),
                _snapshot(snapshot_id=2, date="2026-06-09", technical_score=66),
                _snapshot(snapshot_id=3, date="2026-06-10", technical_score=67),
            ),
            _weekly_request(),
        )

        output = format_pi3_weekly_summary_report(summary)

        self.assertIn("No material movers", output)
        self.assertIn("No material improvements or deteriorations", output)

    def test_weekly_current_status_only_does_not_claim_material_mover(self) -> None:
        summary = build_weekly_portfolio_summary(
            (
                _snapshot(
                    snapshot_id=1,
                    date="2026-06-10",
                    technical_score=65,
                    captured_at_utc="2026-06-10T14:00:00Z",
                ),
                _snapshot(
                    snapshot_id=2,
                    date="2026-06-10",
                    technical_score=65,
                    captured_at_utc="2026-06-10T14:30:00Z",
                ),
            ),
            _weekly_request(),
        )

        output = format_pi3_weekly_summary_report(summary)

        self.assertIn("current weekly status only", output)
        self.assertIn("No material-change outcome is available", output)
        self.assertNotIn("At least one material mover", output)

    def test_review_snapshot_context_uses_independent_snapshot_ids(self) -> None:
        snapshots = (
            _snapshot(
                snapshot_id=1,
                date="2026-06-10",
                technical_score=65,
                captured_at_utc="2026-06-10T14:00:00Z",
            ),
            _snapshot(
                snapshot_id=2,
                date="2026-06-10",
                technical_score=65,
                captured_at_utc="2026-06-10T14:30:00Z",
            ),
        )
        result = build_review_assistant(
            snapshots,
            _weekly_request(),
            workflow=PortfolioReviewWorkflow.WEEKLY_SUMMARY,
        )

        output = format_pi3_review_assistant_report(result)

        self.assertIn("1 independent", output)
        self.assertIn("snapshot 1; market date 2026-06-10", output)
        self.assertIn("excluded", output)
        self.assertIn("snapshot 2; market date 2026-06-10", output)
        self.assertIn("independent", output)

    def test_coverage_driven_movement_is_labeled_correctly(self) -> None:
        result = compute_portfolio_trends(
            _window(
                (
                    make_pi3_health_snapshot(
                        snapshot_id=1,
                        market_date_et="2026-06-08",
                        broker_pnls=(100.0, None),
                        market_values=(10000.0, None),
                        support_distances=(10.0, None),
                        technical_scores=(70, None),
                        confidence_scores=(55, 55),
                    ),
                    make_pi3_health_snapshot(
                        snapshot_id=2,
                        market_date_et="2026-06-09",
                        broker_pnls=(100.0, 100.0),
                        market_values=(10000.0, 10000.0),
                        support_distances=(10.0, 10.0),
                        technical_scores=(70, 70),
                        confidence_scores=(75, 75),
                    ),
                    make_pi3_health_snapshot(
                        snapshot_id=3,
                        market_date_et="2026-06-10",
                        broker_pnls=(100.0, 100.0),
                        market_values=(10000.0, 10000.0),
                        support_distances=(10.0, 10.0),
                        technical_scores=(70, 70),
                        confidence_scores=(85, 85),
                    ),
                )
            )
        )

        output = format_pi3_trend_report(result)

        self.assertIn("Coverage-driven changes", output)
        self.assertIn("coverage-driven", output.lower())
        self.assertIn("not market/technical movement", output)

    def test_weekly_summary_labels_week_to_date(self) -> None:
        output = format_pi3_weekly_summary_report(
            build_weekly_portfolio_summary(_weekly_snapshots(), _weekly_request())
        )

        self.assertIn("week-to-date", output)
        self.assertIn("Market dates: 2026-06-08 to 2026-06-10", output)

    def test_review_queue_wording_is_advisory_only(self) -> None:
        output = format_pi3_review_assistant_report(
            build_review_assistant(_weekly_snapshots(), _weekly_request(), workflow=PortfolioReviewWorkflow.WEEKLY_SUMMARY)
        )

        self.assertIn("risk-review priority", output)
        self.assertIn("not a recommendation", output.lower())
        self.assertNotIn("action priority", output.lower())

    def test_forbidden_language_absent(self) -> None:
        snapshots = _weekly_snapshots()
        window = _window(snapshots)
        outputs = (
            format_pi3_health_report(score_portfolio_health(snapshots[-1]), snapshot=snapshots[-1]),
            format_pi3_trend_report(compute_portfolio_trends(window)),
            format_pi3_recurring_risk_report(compute_recurring_risks(window)),
            format_pi3_change_explanation_report(explain_portfolio_change(window, subject="DRAM")),
            format_pi3_weekly_summary_report(build_weekly_portfolio_summary(snapshots, _weekly_request())),
            format_pi3_review_assistant_report(
                build_review_assistant(snapshots, _weekly_request(), workflow=PortfolioReviewWorkflow.WEEKLY_SUMMARY)
            ),
        )

        for output in outputs:
            lowered = output.lower()
            with self.subTest(header=output.splitlines()[0]):
                for word in ("buy", "sell", "hold", "add", "trim", "stop", "exit", "enter"):
                    self.assertIsNone(re.search(rf"\b{word}\b", lowered))
                self.assertNotIn("action-plan", lowered)
                self.assertNotIn("action plan", lowered)


def _weekly_request() -> PortfolioPI3Request:
    return PortfolioPI3Request(
        portfolio_scope_id="scope-main",
        window=PortfolioTrendWindowRequest(policy=PortfolioTrendWindowPolicy.WEEK_TO_DATE),
    )


def _window(snapshots: tuple[PortfolioSnapshot, ...]):
    request = PortfolioPI3Request(
        portfolio_scope_id="scope-main",
        window=PortfolioTrendWindowRequest(policy=PortfolioTrendWindowPolicy.ALL_AVAILABLE),
    )
    return select_trend_window(snapshots, request)


def _weekly_snapshots() -> tuple[PortfolioSnapshot, ...]:
    return (
        _snapshot(snapshot_id=1, date="2026-06-08", technical_score=70, support_distance=12.0),
        _snapshot(snapshot_id=2, date="2026-06-09", technical_score=60, support_distance=8.0),
        _snapshot(snapshot_id=3, date="2026-06-10", technical_score=55, support_distance=5.0),
    )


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
    captured_at_utc: str | None = None,
) -> PortfolioSnapshot:
    snapshot = make_pi3_snapshot(
        snapshot_id=snapshot_id,
        market_date_et=date,
        captured_at_utc=captured_at_utc,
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
