from __future__ import annotations

import contextlib
import io
import re
import tempfile
import unittest
from pathlib import Path

from ai_market_workstation.cli import main


class CliPortfolioCompareTests(unittest.TestCase):
    def test_missing_db_message_does_not_create_database(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "missing.sqlite"
            exit_code, stdout, stderr = _run_compare(db_path)
            exists_after = db_path.exists()

        self.assertEqual(exit_code, 0)
        self.assertEqual(stderr, "")
        self.assertIn("No portfolio history found", stdout)
        self.assertFalse(exists_after)

    def test_cli_compare_previous_outputs_comparison(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            _capture(db_path)
            _capture(db_path)

            exit_code, stdout, stderr = _run_compare(db_path)

        self.assertEqual(exit_code, 0)
        self.assertEqual(stderr, "")
        self.assertIn("Comparison summary", stdout)
        self.assertIn("Compared stored portfolio snapshot", stdout)
        self.assertIn("Interval: previous snapshot", stdout)
        self.assertIn("Rank movement", stdout)
        self.assertIn("Confidence", stdout)

    def test_cli_compare_yesterday_without_baseline_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            _capture(db_path)

            exit_code, stdout, stderr = _run_compare(db_path, "--baseline", "yesterday")

        self.assertEqual(exit_code, 0)
        self.assertEqual(stderr, "")
        self.assertIn("No baseline snapshot exists for previous U.S. market date", stdout)
        self.assertIn("Rank movement is unavailable", stdout)
        self.assertNotIn("top symbol changed", stdout)

    def test_cli_compare_last_review_without_review_snapshot_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            _capture(db_path)

            exit_code, stdout, stderr = _run_compare(db_path, "--baseline", "last-review")

        self.assertEqual(exit_code, 0)
        self.assertEqual(stderr, "")
        self.assertIn("No baseline snapshot exists for last review snapshot", stdout)
        self.assertIn("Rank movement is unavailable", stdout)

    def test_cli_compare_output_has_no_forbidden_trading_language(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            _capture(db_path)
            _capture(db_path)

            exit_code, stdout, stderr = _run_compare(db_path)

        self.assertEqual(exit_code, 0)
        self.assertEqual(stderr, "")
        for word in ("buy", "sell", "hold", "stop", "action", "trade", "trading", "order"):
            with self.subTest(word=word):
                self.assertIsNone(re.search(rf"\b{word}\b", stdout.lower()))


def _capture(db_path: Path) -> None:
    stdout = io.StringIO()
    stderr = io.StringIO()
    args = [
        "portfolio",
        "capture",
        "--providers",
        "mock",
        "--db-path",
        str(db_path),
    ]
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        exit_code = main(args)
    if exit_code != 0:
        raise AssertionError(stderr.getvalue() or stdout.getvalue())


def _run_compare(db_path: Path, *extra_args: str) -> tuple[int, str, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    args = ["portfolio", "compare", "--db-path", str(db_path), *extra_args]
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        exit_code = main(args)
    return exit_code, stdout.getvalue(), stderr.getvalue()


if __name__ == "__main__":
    unittest.main()
