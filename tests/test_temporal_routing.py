from __future__ import annotations

import ast
import inspect
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import ai_market_workstation.portfolio_temporal as temporal_module  # noqa: E402
from ai_market_workstation.interaction import (  # noqa: E402
    InteractionIntent,
    route_query,
    run_interaction,
)
from ai_market_workstation.models import (  # noqa: E402
    PortfolioComparisonBaseline,
    PortfolioTrendWindowPolicy,
    SnapshotKind,
)
from ai_market_workstation.routing_contracts import RoutingDestination  # noqa: E402
from ai_market_workstation.storage.portfolio_history import (  # noqa: E402
    PortfolioHistoryStore,
)
from tests.fixtures.portfolio_pi3_fixtures import make_pi3_snapshot  # noqa: E402


class TemporalRoutingClassificationTests(unittest.TestCase):
    def test_pi2_baselines_are_deterministic(self) -> None:
        cases = (
            (
                "What changed in my portfolio since yesterday?",
                PortfolioComparisonBaseline.YESTERDAY,
            ),
            (
                "What changed since my last review?",
                PortfolioComparisonBaseline.LAST_REVIEW,
            ),
            (
                "What got worse?",
                PortfolioComparisonBaseline.PREVIOUS,
            ),
            (
                "What improved?",
                PortfolioComparisonBaseline.PREVIOUS,
            ),
        )

        for query, expected in cases:
            with self.subTest(query=query):
                plan = route_query(query)
                self.assertIs(plan.intent, InteractionIntent.PORTFOLIO_HISTORY)
                self.assertIs(
                    plan.routing_destination,
                    RoutingDestination.PI2_CHANGE_HISTORY,
                )
                self.assertIs(plan.portfolio_baseline, expected)

    def test_pi3_destinations_are_deterministic(self) -> None:
        cases = (
            (
                "What changed since last week?",
                InteractionIntent.PORTFOLIO_TREND,
                RoutingDestination.PI3_TREND,
            ),
            (
                "What risks keep recurring?",
                InteractionIntent.PORTFOLIO_RECURRING_RISK,
                RoutingDestination.PI3_RECURRING_RISK,
            ),
            (
                "What should I review first?",
                InteractionIntent.PORTFOLIO_REVIEW,
                RoutingDestination.PI3_REVIEW,
            ),
            (
                "How healthy is my portfolio?",
                InteractionIntent.PORTFOLIO_HEALTH,
                RoutingDestination.PI3_HEALTH,
            ),
            (
                "Summarize my portfolio week.",
                InteractionIntent.PORTFOLIO_WEEKLY_SUMMARY,
                RoutingDestination.PI3_WEEKLY_SUMMARY,
            ),
        )

        for query, intent, destination in cases:
            with self.subTest(query=query):
                plan = route_query(query)
                self.assertIs(plan.intent, intent)
                self.assertIs(plan.routing_destination, destination)
                self.assertIn("portfolio_temporal.run_portfolio_temporal", plan.engine_paths[0])

    def test_completed_week_and_week_to_date_policies_are_distinct(self) -> None:
        completed = route_query("Summarize last week.")
        current = route_query("Summarize my portfolio week.")

        self.assertIs(
            completed.weekly_policy,
            PortfolioTrendWindowPolicy.LAST_COMPLETED_WEEK,
        )
        self.assertIs(
            current.weekly_policy,
            PortfolioTrendWindowPolicy.WEEK_TO_DATE,
        )

    def test_current_state_attention_question_routes_to_daily_attention(self) -> None:
        plan = route_query("Which position deserves attention first?")

        self.assertIs(plan.intent, InteractionIntent.DAILY_ATTENTION)
        self.assertIs(plan.routing_destination, RoutingDestination.DAILY_ATTENTION)

    def test_temporal_conflicts_fail_closed(self) -> None:
        cases = (
            "What changed since yesterday and what risks keep recurring?",
            "Review portfolio health and recurring risks",
        )

        for query in cases:
            with self.subTest(query=query):
                plan = route_query(query)
                self.assertIs(plan.intent, InteractionIntent.UNKNOWN)
                self.assertIs(
                    plan.routing_destination,
                    RoutingDestination.UNKNOWN_SAFE_FALLBACK,
                )
                self.assertEqual(plan.engine_paths, ())


class TemporalRoutingExecutionTests(unittest.TestCase):
    def test_temporal_workflows_reuse_existing_engines_and_formatters(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            _write_history(db_path)
            cases = (
                (
                    "What changed in my portfolio since yesterday?",
                    "Comparison summary",
                    RoutingDestination.PI2_CHANGE_HISTORY,
                ),
                (
                    "What changed since last week?",
                    "PI-3 trend report",
                    RoutingDestination.PI3_TREND,
                ),
                (
                    "What risks keep recurring?",
                    "PI-3 recurring risk report",
                    RoutingDestination.PI3_RECURRING_RISK,
                ),
                (
                    "What should I review first?",
                    "PI-3 review assistant report",
                    RoutingDestination.PI3_REVIEW,
                ),
                (
                    "How healthy is my portfolio?",
                    "Health score",
                    RoutingDestination.PI3_HEALTH,
                ),
                (
                    "Summarize my portfolio week.",
                    "PI-3 weekly summary report",
                    RoutingDestination.PI3_WEEKLY_SUMMARY,
                ),
            )

            for query, heading, destination in cases:
                with self.subTest(query=query):
                    result = run_interaction(
                        query,
                        providers="mock",
                        history_db_path=db_path,
                    )
                    self.assertIsNotNone(result.temporal_result)
                    self.assertIs(
                        result.temporal_result.destination,
                        destination,
                    )
                    self.assertTrue(result.output.startswith("Answer: "))
                    self.assertIn(heading, result.output)
                    self.assertIn("\n\nEvidence:", result.output)
                    self.assertIn("\n\nConfidence:", result.output)
                    self.assertIn("\n\nLimitations:", result.output)
                    self.assertEqual(result.analysis_results, ())
                    self.assertIsNone(result.portfolio_result)

    def test_temporal_execution_does_not_call_providers_or_capture_snapshots(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            _write_history(db_path)
            store = PortfolioHistoryStore(db_path)
            before = tuple(
                item.snapshot_id for item in store.list_snapshots_metadata()
            )

            with (
                patch(
                    "ai_market_workstation.interaction.analyze_with_mocks"
                ) as analyze,
                patch(
                    "ai_market_workstation.interaction.build_mock_router"
                ) as build_router,
            ):
                result = run_interaction(
                    "Summarize my portfolio week.",
                    providers="mock",
                    history_db_path=db_path,
                )

            after = tuple(
                item.snapshot_id for item in store.list_snapshots_metadata()
            )

        analyze.assert_not_called()
        build_router.assert_not_called()
        self.assertEqual(after, before)
        self.assertTrue(result.output.startswith("Answer: "))
        self.assertIn("PI-3 weekly summary report", result.output)

    def test_last_review_change_uses_stored_review_baseline(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            _write_history(db_path)

            result = run_interaction(
                "What changed since my last review?",
                history_db_path=db_path,
            )

        self.assertIs(
            result.plan.portfolio_baseline,
            PortfolioComparisonBaseline.LAST_REVIEW,
        )
        self.assertIn("last review snapshot", result.output)
        self.assertIn("Baseline snapshot: 1", result.output)
        self.assertIn("Current snapshot: 3", result.output)

    def test_missing_history_fails_closed_without_creating_database(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "missing.sqlite"
            result = run_interaction(
                "What changed in my portfolio since yesterday?",
                history_db_path=db_path,
            )
            exists_after = db_path.exists()

        self.assertIn("history-unavailable", result.output)
        self.assertFalse(result.temporal_result.history_available)
        self.assertFalse(exists_after)

    def test_corrupt_history_fails_closed_without_modifying_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "corrupt.sqlite"
            original = b"not sqlite"
            db_path.write_bytes(original)

            result = run_interaction(
                "How healthy is my portfolio?",
                history_db_path=db_path,
            )
            bytes_after = db_path.read_bytes()

        self.assertIn("history-unavailable", result.output)
        self.assertIn("read failed", result.output)
        self.assertFalse(result.temporal_result.history_available)
        self.assertEqual(bytes_after, original)

    def test_confidence_caps_and_limitations_remain_visible(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            store = PortfolioHistoryStore(db_path)
            store.initialize_database()
            store.insert_snapshot(
                make_pi3_snapshot(
                    market_date_et="2026-06-10",
                    scope_id="default_portfolio",
                )
            )

            result = run_interaction(
                "What changed since last week?",
                history_db_path=db_path,
            )

        self.assertIn("Trend unavailable", result.output)
        self.assertIn("fewer than two independent snapshots", result.output)
        self.assertIn("Confidence", result.output)

    def test_temporal_adapter_has_no_provider_router_cli_or_capture_imports(self) -> None:
        tree = ast.parse(inspect.getsource(temporal_module))
        imported = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.append(node.module)

        forbidden = (
            "ai_market_workstation.analysis",
            "ai_market_workstation.cli",
            "ai_market_workstation.router",
            "ai_market_workstation.providers",
        )
        self.assertFalse(
            any(
                name == blocked or name.startswith(f"{blocked}.")
                for name in imported
                for blocked in forbidden
            )
        )
        source = inspect.getsource(temporal_module)
        self.assertNotIn("capture_portfolio_snapshot", source)
        self.assertNotIn("build_portfolio_snapshot", source)


def _write_history(db_path: Path) -> None:
    store = PortfolioHistoryStore(db_path)
    store.initialize_database()
    snapshots = (
        replace(
            make_pi3_snapshot(
                market_date_et="2026-06-08",
                scope_id="default_portfolio",
                broker_pnl=-100.0,
                technical_score=70,
            ),
            snapshot_kind=SnapshotKind.REVIEW,
            review_note="review baseline",
        ),
        make_pi3_snapshot(
            market_date_et="2026-06-09",
            scope_id="default_portfolio",
            broker_pnl=-180.0,
            technical_score=60,
        ),
        make_pi3_snapshot(
            market_date_et="2026-06-10",
            scope_id="default_portfolio",
            broker_pnl=-260.0,
            technical_score=50,
        ),
    )
    for snapshot in snapshots:
        store.insert_snapshot(snapshot)


if __name__ == "__main__":
    unittest.main()
