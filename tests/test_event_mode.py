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
    format_event_mode_follow_up,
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

    def test_why_moving_follow_up_uses_focused_cached_answer(self) -> None:
        result = _cached_event_result()

        output = format_event_mode_follow_up(
            result,
            "Why is DRAM moving?",
            "Using Event Mode state from 0 minutes ago.",
        )

        self.assertIn("Answer: Using Event Mode state from 0 minutes ago.", output)
        self.assertIn("DRAM has catalyst evidence plus session/setup context", output)
        self.assertIn("Evidence:", output)
        self.assertIn("Session context flags an abnormal move.", output)
        self.assertIn("Company-specific catalyst evidence is present.", output)
        self.assertNotIn("What happened:", output)
        self.assertNotIn("MV-TIC", output)
        self.assertIn("Research context, not an instruction to trade.", output)

    def test_why_moving_follow_up_does_not_invent_reason(self) -> None:
        result = _cached_event_result(
            what_happened=("No reliable company-specific catalyst explanation is available.",),
            setup_read=("Setup context is unavailable.",),
            why_it_matters=("Data quality limits how strongly the event can be interpreted.",),
        )

        output = format_event_mode_follow_up(
            result,
            "Why is DRAM moving?",
            "Using Event Mode state from 0 minutes ago.",
        )

        self.assertIn("No supported explanation is currently available for DRAM's move.", output)
        self.assertNotIn("Company-specific catalyst evidence is present.", output)

    def test_serious_follow_up_has_direct_judgment(self) -> None:
        result = _cached_event_result()

        output = format_event_mode_follow_up(
            result,
            "Is this move serious?",
            "Using Event Mode state from 0 minutes ago.",
        )

        self.assertIn("The move appears notable, but there is not enough evidence to judge it confidently.", output)
        self.assertIn("Premarket move: -5.4%.", output)
        self.assertNotIn("What happened:", output)

    def test_setup_break_follow_up_has_direct_answer(self) -> None:
        result = _cached_event_result(
            setup_read=(
                "Setup: breakdown; status pending confirmation; direction bearish.",
                "No setup failure is confirmed by the current setup read.",
            )
        )

        output = format_event_mode_follow_up(
            result,
            "Did the setup break?",
            "Using Event Mode state from 0 minutes ago.",
        )

        self.assertIn("No confirmed setup break is detected.", output)
        self.assertIn("No setup failure is confirmed by the current setup read.", output)

    def test_revived_follow_up_has_direct_answer(self) -> None:
        result = _cached_event_result(
            answer="No setup revival is confirmed for DRAM in cached event state.",
            setup_read=("DRAM: no cached setup revival is confirmed.",),
        )

        output = format_event_mode_follow_up(
            result,
            "Did it revive?",
            "Using Event Mode state from 0 minutes ago.",
        )

        self.assertIn("No meaningful recovery is currently supported.", output)
        self.assertIn("DRAM: no cached setup revival is confirmed.", output)

    def test_generic_what_happened_follow_up_keeps_incident_summary(self) -> None:
        result = _cached_event_result()

        output = format_event_mode_follow_up(
            result,
            "What happened to DRAM?",
            "Using Event Mode state from 0 minutes ago.",
        )

        self.assertIn("What happened:", output)
        self.assertIn("Why it matters:", output)
        self.assertIn("Setup read:", output)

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


def _cached_event_result(
    *,
    answer: str = "DRAM event read is available from current price, session, catalyst, and setup context.",
    what_happened: tuple[str, ...] = (
        "Price snapshot is available from ibkr; freshness is delayed.",
        "Session context flags an abnormal move.",
        "Premarket move: -5.4%.",
        "Company-specific catalyst evidence is present.",
    ),
    why_it_matters: tuple[str, ...] = (
        "DRAM is held; portfolio exposure is 12.0%.",
        "The setup read is pending confirmation.",
        "Data quality limits how strongly the event can be interpreted.",
    ),
    setup_read: tuple[str, ...] = (
        "Setup: breakdown; status pending confirmation; direction bearish.",
        "Invalidation context: Setup invalid if price reclaims the observed anchor.",
        "Confirmation still needed: Follow-through confirmation is needed.",
    ),
) -> event_module.EventModeResult:
    return event_module.EventModeResult(
        symbol="DRAM",
        answer=answer,
        what_happened=what_happened,
        why_it_matters=why_it_matters,
        setup_read=setup_read,
        confidence="Event read uses setup confidence 60% — Medium confidence.",
        limitations=(
            "Price data is delayed.",
            "Volume confirmation is incomplete.",
        ),
        recheck=("Recheck DRAM against the setup read.",),
    )


if __name__ == "__main__":
    unittest.main()
