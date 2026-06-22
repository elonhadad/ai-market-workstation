from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_market_workstation import mcp_server  # noqa: E402


class FakeRunner:
    def __init__(self, *, returncode: int = 0, stdout: str = "engine output", stderr: str = "") -> None:
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr
        self.calls: list[dict[str, object]] = []

    def __call__(self, command, **kwargs):  # type: ignore[no-untyped-def]
        self.calls.append({"command": command, "kwargs": kwargs})
        return subprocess.CompletedProcess(command, self.returncode, stdout=self.stdout, stderr=self.stderr)


class McpCommandTests(unittest.TestCase):
    def test_ask_market_builds_existing_ask_command(self) -> None:
        runner = FakeRunner(stdout="from engine")

        result = mcp_server.ask_market("Analyze DRAM", runner=runner)

        self.assertFalse(result.is_error)
        command = runner.calls[0]["command"]
        self.assertEqual(command[:4], [str(mcp_server.PYTHON), "-m", "ai_market_workstation.cli", "ask"])
        self.assertIn("Analyze DRAM", command)
        self.assertIn("--providers", command)
        self.assertIn("configured", command)
        self.assertIn("--config", command)
        self.assertNotIn("--force-portfolio", command)

    def test_ask_market_with_ticker_bearing_question_does_not_force_portfolio(self) -> None:
        runner = FakeRunner(stdout="symbol analysis")

        result = mcp_server.ask_market("Has RGTI moved up in risk ranking?", runner=runner)

        self.assertFalse(result.is_error)
        command = runner.calls[0]["command"]
        self.assertIn("Has RGTI moved up in risk ranking?", command)
        self.assertNotIn("--force-portfolio", command)

    def test_ask_market_adds_context_symbol_when_provided(self) -> None:
        runner = FakeRunner()

        mcp_server.ask_market("Is this breakdown dangerous or noise?", context_symbol="intc", runner=runner)

        command = runner.calls[0]["command"]
        self.assertIn("--context-symbol", command)
        context_index = command.index("--context-symbol")
        self.assertEqual(command[context_index + 1], "INTC")

    def test_ask_market_rejects_empty_question(self) -> None:
        runner = FakeRunner()

        result = mcp_server.ask_market("   ", runner=runner)

        self.assertTrue(result.is_error)
        self.assertIn("non-empty question", result.text)
        self.assertEqual(runner.calls, [])

    def test_ask_market_rejects_invalid_context_symbol(self) -> None:
        runner = FakeRunner()

        result = mcp_server.ask_market("Check it", context_symbol="../../secrets", runner=runner)

        self.assertTrue(result.is_error)
        self.assertIn("ticker symbol", result.text)
        self.assertEqual(runner.calls, [])

    def test_check_positions_uses_existing_ask_flow(self) -> None:
        runner = FakeRunner()

        mcp_server.check_positions(runner=runner)

        command = runner.calls[0]["command"]
        self.assertIn("ask", command)
        self.assertIn("Check my positions", command)
        self.assertNotIn("ibkr", command)

    def test_portfolio_briefing_builds_existing_ask_command(self) -> None:
        runner = FakeRunner(stdout="portfolio briefing")

        result = mcp_server.portfolio_briefing("Rank my holdings by risk", runner=runner)

        self.assertFalse(result.is_error)
        command = runner.calls[0]["command"]
        self.assertEqual(command[:4], [str(mcp_server.PYTHON), "-m", "ai_market_workstation.cli", "ask"])
        self.assertIn("Rank my holdings by risk", command)
        self.assertIn("--providers", command)
        self.assertIn("configured", command)
        self.assertNotIn("--force-portfolio", command)
        self.assertNotIn("ibkr", command)

    def test_portfolio_briefing_with_ticker_bearing_question_uses_question_aware_route(self) -> None:
        runner = FakeRunner(stdout="Portfolio summary\nportfolio output")

        result = mcp_server.portfolio_briefing("Has RGTI moved up in risk ranking?", runner=runner)

        self.assertFalse(result.is_error)
        command = runner.calls[0]["command"]
        self.assertIn("Has RGTI moved up in risk ranking?", command)
        self.assertNotIn("--force-portfolio", command)
        self.assertIn("Portfolio summary", result.text)

    def test_portfolio_briefing_with_ticker_question_returns_portfolio_output(self) -> None:
        with patch.dict(os.environ, {"MARKET_PROVIDERS": "mock"}):
            result = mcp_server.portfolio_briefing("Has RGTI moved up in risk ranking?")

        self.assertFalse(result.is_error)
        self.assertIn("Answer:", result.text)
        self.assertIn("Confidence:", result.text)
        self.assertIn("Limitations:", result.text)
        self.assertNotIn("Fast read", result.text)

    def test_portfolio_briefing_defaults_when_question_missing(self) -> None:
        runner = FakeRunner()

        mcp_server.portfolio_briefing(runner=runner)

        command = runner.calls[0]["command"]
        self.assertIn("What is my biggest risk right now?", command)
        self.assertNotIn("--force-portfolio", command)
        self.assertNotIn("ibkr", command)

    def test_portfolio_briefing_rejects_invalid_question(self) -> None:
        runner = FakeRunner()

        result = mcp_server.portfolio_briefing(123, runner=runner)

        self.assertTrue(result.is_error)
        self.assertIn("portfolio_briefing requires a string question", result.text)
        self.assertEqual(runner.calls, [])

    def test_portfolio_briefing_rejects_oversized_question(self) -> None:
        runner = FakeRunner()

        result = mcp_server.portfolio_briefing("x" * (mcp_server.MAX_QUESTION_LENGTH + 1), runner=runner)

        self.assertTrue(result.is_error)
        self.assertIn("portfolio_briefing question is too long", result.text)
        self.assertEqual(runner.calls, [])

    def test_portfolio_briefing_description_includes_session_questions(self) -> None:
        tools = {tool["name"]: tool for tool in mcp_server.tool_definitions()}
        description = tools["portfolio_briefing"]["description"]

        self.assertIn("premarket", description)
        self.assertIn("after-hours", description)
        self.assertIn("extended-hours", description)

    def test_capture_portfolio_snapshot_builds_existing_cli_command(self) -> None:
        runner = FakeRunner(stdout="Portfolio snapshot captured\nSnapshot id: 1")

        result = mcp_server.capture_portfolio_snapshot(
            snapshot_kind="review",
            review_note="manual validation",
            runner=runner,
        )

        self.assertFalse(result.is_error)
        command = runner.calls[0]["command"]
        self.assertEqual(command[:5], [str(mcp_server.PYTHON), "-m", "ai_market_workstation.cli", "portfolio", "capture"])
        self.assertIn("--providers", command)
        self.assertEqual(command[command.index("--providers") + 1], "configured")
        self.assertIn("--snapshot-kind", command)
        self.assertEqual(command[command.index("--snapshot-kind") + 1], "review")
        self.assertIn("--review-note", command)
        self.assertEqual(command[command.index("--review-note") + 1], "manual validation")
        self.assertNotIn("ibkr", command)

    def test_capture_portfolio_snapshot_uses_configured_even_if_market_providers_mock(self) -> None:
        runner = FakeRunner(stdout="snapshot")

        with patch.dict(os.environ, {"MARKET_PROVIDERS": "mock"}):
            result = mcp_server.capture_portfolio_snapshot(runner=runner)

        self.assertFalse(result.is_error)
        command = runner.calls[0]["command"]
        self.assertEqual(command[command.index("--providers") + 1], "configured")

    def test_capture_portfolio_snapshot_rejects_invalid_snapshot_kind(self) -> None:
        runner = FakeRunner()

        result = mcp_server.capture_portfolio_snapshot(snapshot_kind="weekly", runner=runner)

        self.assertTrue(result.is_error)
        self.assertIn("snapshot_kind must be one of", result.text)
        self.assertEqual(runner.calls, [])

    def test_portfolio_history_status_builds_existing_cli_command(self) -> None:
        runner = FakeRunner(stdout="Portfolio history")

        result = mcp_server.portfolio_history_status(limit=5, verbose=True, runner=runner)

        self.assertFalse(result.is_error)
        command = runner.calls[0]["command"]
        self.assertEqual(command[:5], [str(mcp_server.PYTHON), "-m", "ai_market_workstation.cli", "portfolio", "history"])
        self.assertIn("--limit", command)
        self.assertEqual(command[command.index("--limit") + 1], "5")
        self.assertIn("--verbose", command)
        self.assertNotIn("capture", command)

    def test_portfolio_history_status_rejects_invalid_limit(self) -> None:
        runner = FakeRunner()

        result = mcp_server.portfolio_history_status(limit=0, runner=runner)

        self.assertTrue(result.is_error)
        self.assertIn("limit must be between", result.text)
        self.assertEqual(runner.calls, [])

    def test_portfolio_change_briefing_defaults_to_previous(self) -> None:
        runner = FakeRunner(stdout="Comparison summary")

        result = mcp_server.portfolio_change_briefing(runner=runner)

        self.assertFalse(result.is_error)
        command = runner.calls[0]["command"]
        self.assertEqual(command[:5], [str(mcp_server.PYTHON), "-m", "ai_market_workstation.cli", "portfolio", "compare"])
        self.assertIn("--baseline", command)
        self.assertEqual(command[command.index("--baseline") + 1], "previous")

    def test_portfolio_change_briefing_accepts_yesterday_and_last_review(self) -> None:
        for baseline in ("yesterday", "last-review"):
            with self.subTest(baseline=baseline):
                runner = FakeRunner(stdout="Comparison summary")

                result = mcp_server.portfolio_change_briefing(baseline=baseline, runner=runner)

                self.assertFalse(result.is_error)
                command = runner.calls[0]["command"]
                self.assertEqual(command[command.index("--baseline") + 1], baseline)

    def test_portfolio_change_briefing_rejects_invalid_baseline(self) -> None:
        runner = FakeRunner()

        result = mcp_server.portfolio_change_briefing(baseline="seven-days", runner=runner)

        self.assertTrue(result.is_error)
        self.assertIn("baseline must be one of", result.text)
        self.assertEqual(runner.calls, [])

    def test_pi3_portfolio_tools_build_existing_cli_commands(self) -> None:
        cases = (
            (
                mcp_server.portfolio_trend_briefing,
                {},
                "trend",
                ("--days", "7"),
            ),
            (
                mcp_server.portfolio_weekly_summary,
                {},
                "weekly-summary",
                (),
            ),
            (
                mcp_server.portfolio_recurring_risks,
                {},
                "recurring-risks",
                ("--days", "30"),
            ),
            (
                mcp_server.portfolio_health_briefing,
                {},
                "health",
                (),
            ),
            (
                mcp_server.portfolio_review_briefing,
                {},
                "review",
                ("--baseline", "last-review"),
            ),
        )

        for function, kwargs, cli_command, expected_options in cases:
            with self.subTest(tool=function.__name__):
                runner = FakeRunner(stdout="PI-3 output")

                result = function(runner=runner, **kwargs)

                self.assertFalse(result.is_error)
                command = runner.calls[0]["command"]
                self.assertEqual(
                    command[:5],
                    [str(mcp_server.PYTHON), "-m", "ai_market_workstation.cli", "portfolio", cli_command],
                )
                for option in expected_options:
                    self.assertIn(option, command)
                self.assertNotIn("--providers", command)
                self.assertNotIn("capture", command)
                self.assertNotIn("ask", command)

    def test_pi3_days_override_builds_correct_cli_commands(self) -> None:
        trend_runner = FakeRunner()
        recurring_runner = FakeRunner()

        mcp_server.portfolio_trend_briefing(days=14, runner=trend_runner)
        mcp_server.portfolio_recurring_risks(days=45, runner=recurring_runner)

        trend_command = trend_runner.calls[0]["command"]
        recurring_command = recurring_runner.calls[0]["command"]
        self.assertEqual(trend_command[trend_command.index("--days") + 1], "14")
        self.assertEqual(recurring_command[recurring_command.index("--days") + 1], "45")

    def test_pi3_days_fail_closed_when_invalid(self) -> None:
        for function in (
            mcp_server.portfolio_trend_briefing,
            mcp_server.portfolio_recurring_risks,
        ):
            for invalid in (0, -1, True, "7", mcp_server.MAX_PI3_DAYS + 1):
                with self.subTest(tool=function.__name__, invalid=invalid):
                    runner = FakeRunner()

                    result = function(days=invalid, runner=runner)

                    self.assertTrue(result.is_error)
                    self.assertIn("days must be an integer between", result.text)
                    self.assertEqual(runner.calls, [])

    def test_pi3_review_accepts_supported_baselines(self) -> None:
        for baseline in ("last-review", "previous", "yesterday"):
            with self.subTest(baseline=baseline):
                runner = FakeRunner()

                result = mcp_server.portfolio_review_briefing(baseline=baseline, runner=runner)

                self.assertFalse(result.is_error)
                command = runner.calls[0]["command"]
                self.assertEqual(command[command.index("--baseline") + 1], baseline)

    def test_pi3_review_rejects_invalid_baseline(self) -> None:
        runner = FakeRunner()

        result = mcp_server.portfolio_review_briefing(baseline="weekly", runner=runner)

        self.assertTrue(result.is_error)
        self.assertIn("baseline must be one of", result.text)
        self.assertEqual(runner.calls, [])

    def test_market_health_uses_existing_ask_flow_with_engine_path(self) -> None:
        runner = FakeRunner(stdout="positions output")

        result = mcp_server.market_health(runner=runner)

        command = runner.calls[0]["command"]
        self.assertIn("ask", command)
        self.assertIn("Check my positions", command)
        self.assertIn("--show-engine-path", command)
        self.assertNotIn("ibkr", command)
        self.assertIn("existing ask/interaction flow", result.text)

    def test_process_failure_is_returned_as_tool_error(self) -> None:
        runner = FakeRunner(returncode=2, stderr="cli error")

        result = mcp_server.ask_market("Analyze DRAM", runner=runner)

        self.assertTrue(result.is_error)
        self.assertIn("cli error", result.text)


class McpProtocolTests(unittest.TestCase):
    def test_initialize_response_declares_tools_capability(self) -> None:
        response = mcp_server.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2025-06-18"},
            }
        )

        self.assertEqual(response["result"]["capabilities"], {"tools": {"listChanged": False}})
        self.assertIn("instructions", response["result"])

    def test_tools_list_exposes_only_read_only_market_tools(self) -> None:
        response = mcp_server.handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})

        tool_names = [tool["name"] for tool in response["result"]["tools"]]
        self.assertEqual(
            tool_names,
            [
                "ask_market",
                "portfolio_briefing",
                "capture_portfolio_snapshot",
                "portfolio_history_status",
                "portfolio_change_briefing",
                "portfolio_trend_briefing",
                "portfolio_weekly_summary",
                "portfolio_recurring_risks",
                "portfolio_health_briefing",
                "portfolio_review_briefing",
                "check_positions",
                "market_health",
            ],
        )
        self.assertNotIn("trade", " ".join(tool_names))
        self.assertNotIn("order", " ".join(tool_names))

    def test_tools_list_includes_pi2_history_tools(self) -> None:
        response = mcp_server.handle_message({"jsonrpc": "2.0", "id": 20, "method": "tools/list"})

        tool_names = {tool["name"] for tool in response["result"]["tools"]}
        self.assertIn("capture_portfolio_snapshot", tool_names)
        self.assertIn("portfolio_history_status", tool_names)
        self.assertIn("portfolio_change_briefing", tool_names)

    def test_tools_list_includes_pi3_portfolio_tools(self) -> None:
        response = mcp_server.handle_message({"jsonrpc": "2.0", "id": 21, "method": "tools/list"})

        tool_names = {tool["name"] for tool in response["result"]["tools"]}
        self.assertTrue(
            {
                "portfolio_trend_briefing",
                "portfolio_weekly_summary",
                "portfolio_recurring_risks",
                "portfolio_health_briefing",
                "portfolio_review_briefing",
            }.issubset(tool_names)
        )

    def test_pi3_tool_descriptions_state_read_only_boundaries(self) -> None:
        tools = {tool["name"]: tool for tool in mcp_server.tool_definitions()}
        pi3_names = (
            "portfolio_trend_briefing",
            "portfolio_weekly_summary",
            "portfolio_recurring_risks",
            "portfolio_health_briefing",
            "portfolio_review_briefing",
        )

        for name in pi3_names:
            with self.subTest(name=name):
                description = tools[name]["description"]
                self.assertIn("stored snapshots only", description)
                self.assertIn("No implicit snapshot capture", description)
                self.assertIn("No broker/provider calls", description)
                self.assertIn("No trading, order, or action-plan output", description)

    def test_pi2_tool_descriptions_document_local_sqlite_boundaries(self) -> None:
        tools = {tool["name"]: tool for tool in mcp_server.tool_definitions()}

        capture_description = tools["capture_portfolio_snapshot"]["description"]
        history_description = tools["portfolio_history_status"]["description"]
        compare_description = tools["portfolio_change_briefing"]["description"]

        self.assertIn("local SQLite history DB", capture_description)
        self.assertIn("configured providers", capture_description)
        self.assertIn("Read-only local SQLite DB", history_description)
        self.assertIn("Read-only local SQLite DB", compare_description)
        self.assertIn("fail-closed", compare_description)

    def test_tool_names_have_no_trading_or_order_terms(self) -> None:
        names = " ".join(tool["name"] for tool in mcp_server.tool_definitions()).lower()

        self.assertNotIn("trade", names)
        self.assertNotIn("order", names)

    def test_tools_call_returns_mcp_text_content(self) -> None:
        runner = FakeRunner(stdout="engine output")

        response = mcp_server.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "ask_market", "arguments": {"question": "Analyze DRAM"}},
            },
            runner=runner,
        )

        result = response["result"]
        self.assertFalse(result["isError"])
        self.assertEqual(result["content"], [{"type": "text", "text": "engine output"}])

    def test_tools_call_portfolio_briefing_defaults_safely(self) -> None:
        runner = FakeRunner(stdout="portfolio output")

        response = mcp_server.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 30,
                "method": "tools/call",
                "params": {"name": "portfolio_briefing", "arguments": {}},
            },
            runner=runner,
        )

        command = runner.calls[0]["command"]
        self.assertIn("What is my biggest risk right now?", command)
        self.assertNotIn("--force-portfolio", command)
        result = response["result"]
        self.assertFalse(result["isError"])
        self.assertEqual(result["content"], [{"type": "text", "text": "portfolio output"}])

    def test_tools_call_portfolio_change_defaults_safely(self) -> None:
        runner = FakeRunner(stdout="comparison output")

        response = mcp_server.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 31,
                "method": "tools/call",
                "params": {"name": "portfolio_change_briefing", "arguments": {}},
            },
            runner=runner,
        )

        command = runner.calls[0]["command"]
        self.assertIn("compare", command)
        self.assertEqual(command[command.index("--baseline") + 1], "previous")
        result = response["result"]
        self.assertFalse(result["isError"])
        self.assertEqual(result["content"], [{"type": "text", "text": "comparison output"}])

    def test_unknown_tool_returns_protocol_error(self) -> None:
        response = mcp_server.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "place_order", "arguments": {}},
            }
        )

        self.assertEqual(response["error"]["code"], -32602)
        self.assertIn("Unknown tool", response["error"]["message"])

    def test_initialized_notification_has_no_response(self) -> None:
        response = mcp_server.handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"})

        self.assertIsNone(response)


if __name__ == "__main__":
    unittest.main()
