from __future__ import annotations

import contextlib
import io
import os
import subprocess
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from ai_market_workstation import mcp_server
from ai_market_workstation.cli import main as cli_main
from ai_market_workstation.interaction import clear_today_session_cache
from ai_market_workstation.models import SnapshotKind
from ai_market_workstation.storage.portfolio_history import PortfolioHistoryStore
from tests.fixtures.portfolio_pi3_fixtures import make_pi3_snapshot


class InProcessCliRunner:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.commands: list[list[str]] = []

    def __call__(self, command, **kwargs):  # type: ignore[no-untyped-def]
        command = list(command)
        self.commands.append(command)
        stdout = io.StringIO()
        stderr = io.StringIO()
        with (
            contextlib.chdir(self.root),
            contextlib.redirect_stdout(stdout),
            contextlib.redirect_stderr(stderr),
        ):
            returncode = cli_main(command[3:])
        return subprocess.CompletedProcess(
            command,
            returncode,
            stdout=stdout.getvalue(),
            stderr=stderr.getvalue(),
        )


class McpQuestionRoutingTests(unittest.TestCase):
    def setUp(self) -> None:
        clear_today_session_cache()

    def tearDown(self) -> None:
        clear_today_session_cache()

    def test_primary_mcp_tools_share_completed_question_aware_routing(self) -> None:
        cases = (
            ("What is hurting my portfolio?", "Risk lenses"),
            ("What changed this week?", "Stored-history"),
            ("What should I review first?", "risk-review priority"),
            ("Does RGTI have a valid breakout?", "RGTI"),
            ("What invalidates DRAM?", "invalidation"),
            ("Compare RGTI QBTS IONQ", "MV-TIC structural evidence"),
            ("How does premarket look today?", "Premarket"),
            ("What deserves my attention today?", "Portfolio Attention"),
            ("What is near confirmation?", "Near Confirmation"),
            ("What is data limited?", "Data Limited"),
            ("Which holding deserves attention first?", "Portfolio Attention"),
            ("Any failed setups?", "Failed Setup"),
            ("Any developing setups?", "Developing Setup"),
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write_history(root / "data" / "portfolio_history.sqlite")
            for question, answer_marker in cases:
                with self.subTest(question=question):
                    outputs = []
                    for tool in (
                        mcp_server.ask_market,
                        mcp_server.portfolio_briefing,
                    ):
                        runner = InProcessCliRunner(root)
                        with patch.dict(os.environ, {"MARKET_PROVIDERS": "mock"}):
                            result = tool(question, runner=runner)
                        self.assertFalse(result.is_error)
                        self.assertTrue(result.text.startswith("Answer: "))
                        self.assertIn("\n\nEvidence:", result.text)
                        self.assertIn("\n\nConfidence:", result.text)
                        self.assertIn("\n\nLimitations:", result.text)
                        self.assertIn(answer_marker.lower(), result.text.lower())
                        self.assertNotIn("--force-portfolio", runner.commands[0])
                        outputs.append(result.text)
                    self.assertEqual(outputs[0], outputs[1])

    def test_mcp_primary_tools_reach_today_cockpit(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            outputs = []
            for tool in (
                mcp_server.ask_market,
                mcp_server.portfolio_briefing,
            ):
                runner = InProcessCliRunner(root)
                with patch.dict(os.environ, {"MARKET_PROVIDERS": "mock"}):
                    result = tool("Today", runner=runner)
                self.assertFalse(result.is_error)
                self.assertTrue(result.text.startswith("Answer: "))
                self.assertIn("\n\nTop priorities:", result.text)
                self.assertIn("\n\nChanged since last review:", result.text)
                self.assertIn("\n\nConfidence:", result.text)
                self.assertIn("\n\nLimitations:", result.text)
                self.assertNotIn("--force-portfolio", runner.commands[0])
                outputs.append(result.text)
            self.assertNotEqual(outputs[0], "")
            self.assertNotEqual(outputs[1], "")

    def test_mcp_reuses_warm_today_for_followups(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            first_runner = InProcessCliRunner(root)
            second_runner = InProcessCliRunner(root)
            with patch.dict(os.environ, {"MARKET_PROVIDERS": "mock"}):
                first = mcp_server.ask_market("Today", runner=first_runner)
                second = mcp_server.ask_market(
                    "What failed?",
                    runner=second_runner,
                )

        self.assertFalse(first.is_error)
        self.assertFalse(second.is_error)
        self.assertIn("Fresh Today briefing generated.", first.text)
        self.assertIn("Using Today state from 0 minutes ago.", second.text)
        self.assertNotIn("--force-portfolio", second_runner.commands[0])

    def test_tools_list_inventory_is_unchanged(self) -> None:
        response = mcp_server.handle_message(
            {"jsonrpc": "2.0", "id": 7, "method": "tools/list"}
        )

        tool_names = tuple(
            tool["name"] for tool in response["result"]["tools"]
        )
        self.assertEqual(tool_names, tuple(mcp_server.TOOL_NAMES_IN_ORDER))
        self.assertEqual(len(tool_names), 12)

    def test_mcp_ask_market_reaches_daily_state(self) -> None:
        cases = (
            ("What changed?", "no prior Daily State snapshot exists"),
            ("What became data-limited?", "No newly data-limited symbols detected."),
            (
                "What is no longer data-limited?",
                "No symbols are newly less data-limited.",
            ),
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            for question, marker in cases:
                with self.subTest(question=question):
                    runner = InProcessCliRunner(root)
                    with patch.dict(os.environ, {"MARKET_PROVIDERS": "mock"}):
                        result = mcp_server.ask_market(question, runner=runner)
                    self.assertFalse(result.is_error)
                    self.assertTrue(result.text.startswith("Answer: "))
                    self.assertIn("Daily State", result.text)
                    self.assertIn(marker, result.text)
                    self.assertNotIn("--force-portfolio", runner.commands[0])

    def test_mcp_tools_list_does_not_add_daily_state_tool(self) -> None:
        response = mcp_server.handle_message(
            {"jsonrpc": "2.0", "id": 8, "method": "tools/list"}
        )

        tool_names = tuple(
            tool["name"] for tool in response["result"]["tools"]
        )
        self.assertNotIn("daily_state", tool_names)
        self.assertNotIn("daily_state_briefing", tool_names)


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
