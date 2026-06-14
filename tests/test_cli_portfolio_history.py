from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from ai_market_workstation.cli import main
from ai_market_workstation.storage.portfolio_history import PortfolioHistoryStore


class CliPortfolioHistoryTests(unittest.TestCase):
    def test_missing_db_message_does_not_create_database(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "missing.sqlite"
            exit_code, stdout, stderr = _run_history(db_path)
            exists_after = db_path.exists()

        self.assertEqual(exit_code, 0)
        self.assertEqual(stderr, "")
        self.assertIn("No portfolio history found", stdout)
        self.assertFalse(exists_after)

    def test_empty_db_message(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            PortfolioHistoryStore(db_path).initialize_database()

            exit_code, stdout, stderr = _run_history(db_path)

        self.assertEqual(exit_code, 0)
        self.assertEqual(stderr, "")
        self.assertIn("No snapshots captured yet", stdout)

    def test_lists_snapshot_metadata_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            _capture(db_path)

            exit_code, stdout, stderr = _run_history(db_path)

        self.assertEqual(exit_code, 0)
        self.assertEqual(stderr, "")
        self.assertIn("Portfolio history", stdout)
        self.assertIn("ID | Kind | Captured Israel | Market date ET | Session | Scope", stdout)
        self.assertIn("default_portfolio", stdout)
        self.assertIn("schema=1", stdout)
        self.assertIn("engine=portfolio_engine_v1", stdout)
        self.assertIn("confidence=portfolio_confidence_v1", stdout)
        self.assertIn("pi=pi-2", stdout)
        self.assertNotIn("INTC", stdout)
        self.assertNotIn("MU", stdout)

    def test_limit_works(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            _capture(db_path)
            _capture(db_path)

            exit_code, stdout, stderr = _run_history(db_path, "--limit", "1")

        self.assertEqual(exit_code, 0)
        self.assertNotIn("Portfolio history read failed", stderr)
        self.assertIn("Snapshots shown: 1", stdout)
        data_rows = [
            line
            for line in stdout.splitlines()
            if " | " in line and not line.startswith("ID |")
        ]
        self.assertEqual(len(data_rows), 1)

    def test_verbose_includes_versions_ranking_methods_and_review_note(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            _capture(
                db_path,
                "--snapshot-kind",
                "review",
                "--review-note",
                "manual review baseline",
            )

            exit_code, stdout, stderr = _run_history(db_path, "--verbose")

        self.assertEqual(exit_code, 0)
        self.assertEqual(stderr, "")
        self.assertIn("Snapshot schema version: 1", stdout)
        self.assertIn("Engine version: portfolio_engine_v1", stdout)
        self.assertIn("Confidence model version: portfolio_confidence_v1", stdout)
        self.assertIn("PI version: pi-2", stdout)
        self.assertIn("Review note: manual review baseline", stdout)
        self.assertIn("Ranking method/version:", stdout)
        self.assertIn("@pi1_ranking_v1", stdout)

    def test_corrupt_db_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            original_bytes = b"not sqlite"
            db_path.write_bytes(original_bytes)

            exit_code, stdout, stderr = _run_history(db_path)

            self.assertEqual(db_path.read_bytes(), original_bytes)

        self.assertEqual(exit_code, 1)
        self.assertEqual(stdout, "")
        self.assertIn("Portfolio history read failed", stderr)

    def test_history_is_read_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            _capture(db_path)
            store = PortfolioHistoryStore(db_path)
            before = tuple(item.snapshot_id for item in store.list_snapshots_metadata())

            exit_code, stdout, stderr = _run_history(db_path, "--verbose")
            after = tuple(item.snapshot_id for item in store.list_snapshots_metadata())

        self.assertEqual(exit_code, 0)
        self.assertEqual(stderr, "")
        self.assertIn("Portfolio history", stdout)
        self.assertEqual(after, before)


def _capture(db_path: Path, *extra_args: str) -> None:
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
    if exit_code != 0:
        raise AssertionError(stderr.getvalue() or stdout.getvalue())


def _run_history(db_path: Path, *extra_args: str) -> tuple[int, str, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    args = ["portfolio", "history", "--db-path", str(db_path), *extra_args]
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        exit_code = main(args)
    return exit_code, stdout.getvalue(), stderr.getvalue()


if __name__ == "__main__":
    unittest.main()
