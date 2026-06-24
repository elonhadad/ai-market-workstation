from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from ai_market_workstation.cli import main
from ai_market_workstation.models import SnapshotKind
from ai_market_workstation.storage.portfolio_history import PortfolioHistoryStore
from tests.fixtures.portfolio_pi3_fixtures import make_pi3_snapshot


class CliQuestionRoutingTests(unittest.TestCase):
    def test_existing_ask_command_reaches_completed_question_aware_routes(self) -> None:
        cases = (
            (
                "What is hurting my portfolio?",
                "analyze_portfolio_with_router",
                "Risk lenses",
            ),
            (
                "What changed this week?",
                "compute_portfolio_trends",
                "Stored-history",
            ),
            (
                "What should I review first?",
                "build_review_assistant",
                "risk-review priority",
            ),
            (
                "Does RGTI have a valid breakout?",
                "analyze_trade_intel_from_analysis",
                "RGTI",
            ),
            (
                "What invalidates DRAM?",
                "analyze_trade_intel_from_analysis",
                "invalidation",
            ),
            (
                "Compare RGTI QBTS IONQ",
                "symbol_comparison.compare_symbols",
                "MV-TIC structural evidence",
            ),
            (
                "How does premarket look today?",
                "analyze_portfolio_with_router",
                "Premarket",
            ),
            (
                "What deserves my attention today?",
                "daily_attention.analyze_daily_attention",
                "Portfolio Attention",
            ),
            (
                "What is near confirmation?",
                "daily_attention.analyze_daily_attention",
                "Near Confirmation",
            ),
            (
                "What is data limited?",
                "daily_attention.analyze_daily_attention",
                "Data Limited",
            ),
            (
                "Which holding deserves attention first?",
                "daily_attention.analyze_daily_attention",
                "Portfolio Attention",
            ),
            (
                "Any failed setups?",
                "daily_attention.analyze_daily_attention",
                "Failed Setup",
            ),
            (
                "Any developing setups?",
                "daily_attention.analyze_daily_attention",
                "Developing Setup",
            ),
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write_history(root / "data" / "portfolio_history.sqlite")
            with contextlib.chdir(root):
                for question, engine_marker, answer_marker in cases:
                    with self.subTest(question=question):
                        exit_code, output = _run_ask(question)
                        self.assertEqual(exit_code, 0)
                        self.assertTrue(output.startswith("Answer: "))
                        self.assertIn("\n\nEvidence:", output)
                        self.assertIn("\n\nConfidence:", output)
                        self.assertIn("\n\nLimitations:", output)
                        self.assertIn(engine_marker, output)
                        self.assertIn(answer_marker.lower(), output.lower())


def _run_ask(question: str) -> tuple[int, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        exit_code = main(
            [
                "ask",
                question,
                "--providers",
                "mock",
                "--show-engine-path",
            ]
        )
    if stderr.getvalue():
        raise AssertionError(stderr.getvalue())
    return exit_code, stdout.getvalue()


def _write_history(db_path: Path) -> None:
    store = PortfolioHistoryStore(db_path)
    store.initialize_database()
    snapshots = (
        replace(
            make_pi3_snapshot(
                market_date_et="2026-06-18",
                scope_id="default_portfolio",
                broker_pnl=-100.0,
                technical_score=70,
            ),
            snapshot_kind=SnapshotKind.REVIEW,
            review_note="review baseline",
        ),
        make_pi3_snapshot(
            market_date_et="2026-06-19",
            scope_id="default_portfolio",
            broker_pnl=-180.0,
            technical_score=60,
        ),
        make_pi3_snapshot(
            market_date_et="2026-06-22",
            scope_id="default_portfolio",
            broker_pnl=-260.0,
            technical_score=50,
        ),
    )
    for snapshot in snapshots:
        store.insert_snapshot(snapshot)


if __name__ == "__main__":
    unittest.main()
