from __future__ import annotations

import contextlib
import io
import re
import tempfile
import unittest
from pathlib import Path

from ai_market_workstation.cli import main
from ai_market_workstation.storage.portfolio_history import PortfolioHistoryStore
from tests.fixtures.portfolio_pi3_fixtures import make_pi3_snapshot


class CliPortfolioPI3Tests(unittest.TestCase):
    def test_cli_trend_insufficient_history_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            _write_snapshots(db_path, (_snapshot("2026-06-10"),))

            exit_code, stdout, stderr = _run("trend", db_path, "--days", "7")

        self.assertEqual(exit_code, 0)
        self.assertEqual(stderr, "")
        self.assertIn("trend-unavailable", stdout)
        self.assertIn("Trend unavailable", stdout)
        self.assertNotIn("improving trend", stdout.lower())
        self.assertNotIn("deteriorating trend", stdout.lower())

    def test_cli_trend_with_fixture_db(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            _write_weekly_fixture(db_path)

            exit_code, stdout, stderr = _run("trend", db_path, "--days", "7")

        self.assertEqual(exit_code, 0)
        self.assertEqual(stderr, "")
        self.assertIn("Portfolio trend report", stdout)
        self.assertIn("Snapshot context", stdout)
        self.assertIn("snapshot 3", stdout.lower())
        self.assertIn("2026-06-10T14:00:00+03:00", stdout)

    def test_cli_weekly_summary(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            _write_weekly_fixture(db_path)

            exit_code, stdout, stderr = _run("weekly-summary", db_path)

        self.assertEqual(exit_code, 0)
        self.assertEqual(stderr, "")
        self.assertIn("Weekly portfolio summary", stdout)
        self.assertIn("week-to-date", stdout)
        self.assertIn("Review queue", stdout)

    def test_cli_recurring_risks(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            _write_weekly_fixture(db_path, support_distances=(2.0, 2.5, 3.0))

            exit_code, stdout, stderr = _run("recurring-risks", db_path, "--days", "30")

        self.assertEqual(exit_code, 0)
        self.assertEqual(stderr, "")
        self.assertIn("Recurring risk report", stdout)
        self.assertIn("support_pressure", stdout)

    def test_cli_health(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            _write_weekly_fixture(db_path)

            exit_code, stdout, stderr = _run("health", db_path)

        self.assertEqual(exit_code, 0)
        self.assertEqual(stderr, "")
        self.assertIn("Portfolio health report", stdout)
        self.assertIn("Snapshot context", stdout)
        self.assertIn("Health score", stdout)

    def test_cli_review_last_review_no_review_snapshot_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            _write_weekly_fixture(db_path)

            exit_code, stdout, stderr = _run("review", db_path, "--baseline", "last-review")

        self.assertEqual(exit_code, 0)
        self.assertEqual(stderr, "")
        self.assertIn("Portfolio review assistant", stdout)
        self.assertIn("review snapshot", stdout.lower())
        self.assertIn("requires", stdout.lower())

    def test_cli_review_previous_uses_previous_stored_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            _write_weekly_fixture(db_path)

            exit_code, stdout, stderr = _run("review", db_path, "--baseline", "previous")

        self.assertEqual(exit_code, 0)
        self.assertEqual(stderr, "")
        self.assertIn("Workflow previous", stdout)
        self.assertIn("baseline review snapshot 2", stdout)
        self.assertIn("current snapshot 3", stdout)

    def test_cli_review_yesterday_uses_previous_us_market_date(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            _write_snapshots(
                db_path,
                (
                    _snapshot("2026-06-09", technical_score=70),
                    _snapshot("2026-06-10", technical_score=55),
                ),
            )

            exit_code, stdout, stderr = _run("review", db_path, "--baseline", "yesterday")

        self.assertEqual(exit_code, 0)
        self.assertEqual(stderr, "")
        self.assertIn("Workflow yesterday", stdout)
        self.assertIn("baseline review snapshot 1", stdout)
        self.assertIn("current snapshot 2", stdout)

    def test_commands_do_not_capture_snapshots(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            store = PortfolioHistoryStore(db_path)
            _write_weekly_fixture(db_path)
            before = tuple(item.snapshot_id for item in store.list_snapshots_metadata())

            for command in ("trend", "weekly-summary", "recurring-risks", "health"):
                exit_code, _, stderr = _run(command, db_path)
                self.assertEqual(exit_code, 0, command)
                self.assertEqual(stderr, "", command)
            exit_code, _, stderr = _run("review", db_path, "--baseline", "last-review")
            after = tuple(item.snapshot_id for item in store.list_snapshots_metadata())

        self.assertEqual(exit_code, 0)
        self.assertEqual(stderr, "")
        self.assertEqual(after, before)

    def test_missing_db_fails_closed_without_creating_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "missing.sqlite"
            exit_code, stdout, stderr = _run("trend", db_path, "--days", "7")
            exists_after = db_path.exists()

        self.assertEqual(exit_code, 0)
        self.assertEqual(stderr, "")
        self.assertIn("history-unavailable", stdout)
        self.assertFalse(exists_after)

    def test_forbidden_language_absent(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            _write_weekly_fixture(db_path)
            outputs = []
            for command in ("trend", "weekly-summary", "recurring-risks", "health"):
                exit_code, stdout, stderr = _run(command, db_path)
                self.assertEqual(exit_code, 0)
                self.assertEqual(stderr, "")
                outputs.append(stdout)
            exit_code, stdout, stderr = _run("review", db_path, "--baseline", "last-review")
            self.assertEqual(exit_code, 0)
            self.assertEqual(stderr, "")
            outputs.append(stdout)

        lowered = "\n".join(outputs).lower()
        for word in ("buy", "sell", "hold", "add", "trim", "stop", "exit", "enter"):
            with self.subTest(word=word):
                self.assertIsNone(re.search(rf"\b{word}\b", lowered))
        self.assertNotIn("action-plan", lowered)
        self.assertNotIn("action plan", lowered)


def _run(command: str, db_path: Path, *extra_args: str) -> tuple[int, str, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    args = ["portfolio", command, "--db-path", str(db_path), *extra_args]
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        exit_code = main(args)
    return exit_code, stdout.getvalue(), stderr.getvalue()


def _write_weekly_fixture(
    db_path: Path,
    *,
    support_distances: tuple[float, float, float] = (12.0, 8.0, 5.0),
) -> None:
    _write_snapshots(
        db_path,
        (
            _snapshot("2026-06-08", technical_score=70, support_distance=support_distances[0]),
            _snapshot("2026-06-09", technical_score=60, support_distance=support_distances[1]),
            _snapshot("2026-06-10", technical_score=55, support_distance=support_distances[2]),
        ),
    )


def _write_snapshots(db_path: Path, snapshots) -> None:
    store = PortfolioHistoryStore(db_path)
    store.initialize_database()
    for snapshot in snapshots:
        store.insert_snapshot(snapshot)


def _snapshot(
    date: str,
    *,
    technical_score: int = 65,
    support_distance: float = 12.0,
):
    return make_pi3_snapshot(
        market_date_et=date,
        scope_id="default_portfolio",
        broker_pnl=0.0,
        support_distance_pct=support_distance,
        technical_score=technical_score,
        attention_score=50.0,
    )


if __name__ == "__main__":
    unittest.main()
