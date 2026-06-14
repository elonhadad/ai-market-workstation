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
        self.assertIn("--force-portfolio", command)
        self.assertNotIn("ibkr", command)

    def test_portfolio_briefing_with_ticker_bearing_question_forces_portfolio(self) -> None:
        runner = FakeRunner(stdout="Portfolio summary\nportfolio output")

        result = mcp_server.portfolio_briefing("Has RGTI moved up in risk ranking?", runner=runner)

        self.assertFalse(result.is_error)
        command = runner.calls[0]["command"]
        self.assertIn("Has RGTI moved up in risk ranking?", command)
        self.assertIn("--force-portfolio", command)
        self.assertIn("Portfolio summary", result.text)

    def test_portfolio_briefing_with_ticker_question_returns_portfolio_output(self) -> None:
        with patch.dict(os.environ, {"MARKET_PROVIDERS": "mock"}):
            result = mcp_server.portfolio_briefing("Has RGTI moved up in risk ranking?")

        self.assertFalse(result.is_error)
        self.assertIn("Portfolio summary", result.text)
        self.assertNotIn("Fast read", result.text)

    def test_portfolio_briefing_defaults_when_question_missing(self) -> None:
        runner = FakeRunner()

        mcp_server.portfolio_briefing(runner=runner)

        command = runner.calls[0]["command"]
        self.assertIn("What is my biggest risk right now?", command)
        self.assertIn("--force-portfolio", command)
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

    def test_tool_names_and_descriptions_have_no_trading_terms(self) -> None:
        text = " ".join(
            f"{tool['name']} {tool['title']} {tool['description']}"
            for tool in mcp_server.tool_definitions()
        ).lower()

        self.assertNotIn("trade", text)
        self.assertNotIn("order", text)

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
        self.assertIn("--force-portfolio", command)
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
