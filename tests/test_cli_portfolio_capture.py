from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ai_market_workstation.cli import main
from ai_market_workstation.models import (
    AnalysisMode,
    Freshness,
    PortfolioAnalysisRequest,
    PortfolioAnalysisResult,
    PortfolioConfidenceBreakdown,
    PortfolioQuestionKind,
)
from ai_market_workstation.storage.portfolio_history import PortfolioHistoryStore


class CliPortfolioCaptureTests(unittest.TestCase):
    def test_cli_capture_mock_writes_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            exit_code, stdout, stderr = _run_cli_capture(db_path)
            store = PortfolioHistoryStore(db_path)
            snapshot = store.get_latest_snapshot()

        self.assertEqual(exit_code, 0)
        self.assertEqual(stderr, "")
        self.assertIsNotNone(snapshot)
        assert snapshot is not None
        self.assertEqual(snapshot.snapshot_kind.value, "capture")
        self.assertGreater(snapshot.position_count, 0)
        self.assertGreater(len(snapshot.rankings), 0)
        self.assertIn("Portfolio snapshot captured", stdout)
        self.assertIn("Snapshot id:", stdout)
        self.assertIn(f"Database path: {db_path}", stdout)

    def test_review_snapshot_stores_note(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            exit_code, stdout, stderr = _run_cli_capture(
                db_path,
                "--snapshot-kind",
                "review",
                "--review-note",
                "manual morning review",
            )
            snapshot = PortfolioHistoryStore(db_path).get_latest_snapshot()

        self.assertEqual(exit_code, 0)
        self.assertEqual(stderr, "")
        self.assertIn("Snapshot kind: review", stdout)
        self.assertIsNotNone(snapshot)
        assert snapshot is not None
        self.assertEqual(snapshot.snapshot_kind.value, "review")
        self.assertEqual(snapshot.review_note, "manual morning review")

    def test_unavailable_portfolio_does_not_write_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            with patch(
                "ai_market_workstation.cli.analyze_portfolio_with_router",
                return_value=_unavailable_result(),
            ):
                exit_code, stdout, stderr = _run_cli_capture(db_path)

            self.assertFalse(db_path.exists())

        self.assertEqual(exit_code, 1)
        self.assertEqual(stdout, "")
        self.assertIn("Portfolio snapshot capture failed", stderr)

    def test_custom_db_path_works(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "custom" / "portfolio.sqlite"
            exit_code, stdout, stderr = _run_cli_capture(db_path)
            snapshot = PortfolioHistoryStore(db_path).get_latest_snapshot()

        self.assertEqual(exit_code, 0)
        self.assertEqual(stderr, "")
        self.assertIn(f"Database path: {db_path}", stdout)
        self.assertIsNotNone(snapshot)

    def test_output_has_no_trading_or_order_language(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            exit_code, stdout, stderr = _run_cli_capture(db_path)

        forbidden = ("buy", "sell", "stop", "trade", "trading", "order")
        combined = f"{stdout}\n{stderr}".lower()
        self.assertEqual(exit_code, 0)
        for word in forbidden:
            with self.subTest(word=word):
                self.assertNotIn(word, combined)


def _run_cli_capture(db_path: Path, *extra_args: str) -> tuple[int, str, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    args = [
        "portfolio",
        "capture",
        "--providers",
        "mock",
        "--db-path",
        str(db_path),
        *extra_args,
    ]
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        exit_code = main(args)
    return exit_code, stdout.getvalue(), stderr.getvalue()


def _unavailable_result() -> PortfolioAnalysisResult:
    return PortfolioAnalysisResult(
        request=PortfolioAnalysisRequest(
            question="mock unavailable",
            kind=PortfolioQuestionKind.BRIEFING,
            mode=AnalysisMode.DEEP,
        ),
        positions_provider="portfolio_unavailable",
        positions_freshness=Freshness.UNAVAILABLE,
        positions_timestamp=None,
        positions_available=False,
        assessments=(),
        rankings=None,
        confidence=PortfolioConfidenceBreakdown(
            final_score=20,
            band="low",
            data=20,
            portfolio=0,
            technical=0,
            freshness=0,
            coverage=0,
            reason="mock unavailable",
        ),
        summary="Portfolio context is unavailable.",
        biggest_risk=None,
        strongest_current_read=None,
        attention_first=None,
        changed_latest_session="No stored prior portfolio snapshot is available.",
        limitations=("Portfolio context is unavailable.",),
        sections={"Portfolio summary": "Portfolio context is unavailable."},
    )


if __name__ == "__main__":
    unittest.main()
