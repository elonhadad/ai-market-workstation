from __future__ import annotations

import ast
import inspect
import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import ai_market_workstation.event_mode as event_module
from ai_market_workstation.event_mode import (
    EventSessionCache,
    analyze_event_from_analysis,
    build_event_from_today,
    format_event_mode,
    format_event_mode_with_disclosure,
    format_stale_event_session,
    unavailable_event_result,
)
from ai_market_workstation.today import TodayResult
from ai_market_workstation.trade_intel import analyze_trade_intel_from_analysis
from tests.fixtures.trade_intel_fixtures import analysis_result


class EventModeTests(unittest.TestCase):
    def test_event_from_analysis_does_not_invent_catalyst(self) -> None:
        analysis = replace(analysis_result(news_available=True, news_data=[]), symbol="MNTS")
        trade_intel = analyze_trade_intel_from_analysis(
            analysis,
            "Why is MNTS moving?",
        )

        result = analyze_event_from_analysis(
            "Why is MNTS moving?",
            analysis,
            trade_intel,
        )
        output = format_event_mode(result)

        self.assertIn("MNTS event read is available", output)
        self.assertIn("No reliable company-specific catalyst explanation is available.", output)
        self.assertNotIn("Company-specific catalyst evidence is present.", output)
        self.assertIn("Research context, not an instruction to trade.", output)

    def test_setup_break_question_does_not_fake_setup_failure(self) -> None:
        analysis = replace(analysis_result(), symbol="DRAM")
        trade_intel = analyze_trade_intel_from_analysis(
            analysis,
            "Did the setup break?",
        )

        result = analyze_event_from_analysis(
            "Did the setup break?",
            analysis,
            trade_intel,
        )
        output = format_event_mode(result)

        self.assertIn("No setup failure is confirmed for DRAM", output)
        self.assertIn("No setup failure is confirmed by the current setup read.", output)
        self.assertNotIn("classified as failed", output)

    def test_event_from_today_reuses_cached_priority(self) -> None:
        today = _today_result()

        result = build_event_from_today(
            today,
            "What happened to DRAM?",
            "DRAM",
        )

        self.assertIsNotNone(result)
        assert result is not None
        output = format_event_mode_with_disclosure(
            result,
            "Using Today state from 0 minutes ago.",
        )

        self.assertIn("Using Today state from 0 minutes ago.", output)
        self.assertIn("DRAM is in the cached Today priorities", output)
        self.assertIn("warm Today briefing", output)
        self.assertIn("Research context, not an instruction to trade.", output)

    def test_event_from_today_returns_none_when_symbol_not_present(self) -> None:
        self.assertIsNone(
            build_event_from_today(
                _today_result(),
                "What happened to QBTS?",
                "QBTS",
            )
        )

    def test_unavailable_event_fails_closed(self) -> None:
        output = format_event_mode(
            unavailable_event_result(
                "What happened?",
                reason="A single event symbol could not be identified.",
            )
        )

        self.assertIn("Event briefing is unavailable", output)
        self.assertIn("Ask with a specific symbol", output)

    def test_event_cache_reuses_warm_entry_and_stales(self) -> None:
        current = datetime(2026, 6, 30, 14, 0, tzinfo=UTC)
        cache = EventSessionCache(clock=lambda: current)
        result = unavailable_event_result("What happened to DRAM?", symbol="DRAM")

        cache.store(("session", "DRAM"), result)
        warm = cache.get(("session", "DRAM"))
        current = current + timedelta(minutes=6)
        stale = cache.get(("session", "DRAM"))

        self.assertTrue(warm.warm)
        self.assertIs(warm.result, result)
        self.assertTrue(stale.stale)
        self.assertEqual(stale.age_minutes, 6)

    def test_stale_event_output_fails_closed(self) -> None:
        output = format_stale_event_session(7)

        self.assertIn("Warm Event Mode state is stale (7 minutes old).", output)
        self.assertIn("Ask the event question again for the latest state.", output)

    def test_event_module_has_no_provider_router_or_storage_imports(self) -> None:
        tree = ast.parse(inspect.getsource(event_module))
        imported = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.append(node.module)

        forbidden = (
            "ai_market_workstation.analysis",
            "ai_market_workstation.cli",
            "ai_market_workstation.interaction",
            "ai_market_workstation.mcp_server",
            "ai_market_workstation.router",
            "ai_market_workstation.providers",
            "ai_market_workstation.storage",
        )
        self.assertFalse(
            any(
                name == blocked or name.startswith(f"{blocked}.")
                for name in imported
                for blocked in forbidden
            )
        )


def _today_result() -> TodayResult:
    return TodayResult(
        top_summary=("Today has one priority.", "Look first: DRAM — Developing setup."),
        top_priorities=(
            "DRAM — Developing setup. Setup is developing but confirmation is incomplete. Confidence: 42% - Medium confidence.",
        ),
        changed_since_last_review=("No material change detected since the last comparable review.",),
        confidence="Current read: 42% - Medium confidence.",
        limitations=("Fallback candles affect the current setup read.",),
        advisory="Research context, not an instruction to trade.",
    )


if __name__ == "__main__":
    unittest.main()
