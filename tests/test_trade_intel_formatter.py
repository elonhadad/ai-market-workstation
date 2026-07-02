from __future__ import annotations

import ast
import inspect
import re
import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import ai_market_workstation.trade_intel.formatter as formatter_module  # noqa: E402
from ai_market_workstation.trade_intel import (  # noqa: E402
    SetupKind,
    SetupStatus,
    TradeIntelQuestionFocus,
    analyze_trade_intel_from_analysis,
    format_trade_intel,
    format_trade_intel_answer,
)
from ai_market_workstation.models import Freshness  # noqa: E402
from ai_market_workstation.safety import SafetyViolation  # noqa: E402
from tests.fixtures.trade_intel_fixtures import (  # noqa: E402
    analysis_result,
    pattern,
    price_level,
    technical_analysis,
)


SECTION_TITLES = (
    "Setup",
    "Evidence",
    "Confirmation needed",
    "Invalidation",
    "Volume",
    "Catalyst",
    "Session context",
    "Confidence",
    "Limitations",
    "Advisory note",
)


def _report(technical, **analysis_kwargs):
    analysis = analysis_result(technical=technical, **analysis_kwargs)
    result = analyze_trade_intel_from_analysis(analysis)
    return result, format_trade_intel(result)


class TradeIntelFormatterScenarioTests(unittest.TestCase):
    def test_breakout_pending_report(self) -> None:
        result, output = _report(
            technical_analysis(
                resistance=price_level(100.3, "resistance"),
                relative_volume=1.8,
            )
        )
        self.assertIs(result.setup.kind, SetupKind.BREAKOUT)
        self.assertIs(result.setup.status, SetupStatus.PENDING_CONFIRMATION)
        self.assertTrue(output.startswith("Setup\nTEST: Breakout — pending confirmation"))
        self.assertIn("Observed resistance: 100.30", output)
        self.assertIn("Setup invalid if", output)

    def test_breakdown_pending_report(self) -> None:
        result, output = _report(
            technical_analysis(
                higher_trend="down",
                lower_trend="down",
                support=price_level(99.7, "support"),
                relative_volume=1.8,
            )
        )
        self.assertIs(result.setup.kind, SetupKind.BREAKDOWN)
        self.assertIn("TEST: Breakdown — pending confirmation", output)
        self.assertIn("remain below support 99.70", output)

    def test_reclaim_report(self) -> None:
        result, output = _report(
            technical_analysis(
                support=price_level(99.7, "support"),
                patterns=(pattern("failed_breakdown", direction="bullish"),),
            )
        )
        self.assertIs(result.setup.kind, SetupKind.RECLAIM)
        self.assertIn("TEST: Reclaim — pending confirmation", output)
        self.assertIn("reclaimed support 99.70", output)

    def test_pullback_report(self) -> None:
        result, output = _report(
            technical_analysis(
                higher_trend="up",
                lower_trend="down",
                support=price_level(99.7, "support"),
            )
        )
        self.assertIs(result.setup.kind, SetupKind.PULLBACK)
        self.assertIn("TEST: Pullback — developing", output)
        self.assertIn("respecting observed support 99.70", output)

    def test_range_report(self) -> None:
        result, output = _report(
            technical_analysis(
                higher_trend="sideways",
                lower_trend="sideways",
                support=price_level(98.0, "support"),
                resistance=price_level(102.0, "resistance"),
            )
        )
        self.assertIs(result.setup.kind, SetupKind.RANGE)
        self.assertIn("TEST: Range — developing", output)
        self.assertIn("support and resistance range boundaries", output)

    def test_no_clear_setup_report_leads_with_direct_answer(self) -> None:
        result, output = _report(technical_analysis())
        self.assertIs(result.setup.status, SetupStatus.NO_CLEAR_SETUP)
        self.assertTrue(output.startswith("Setup\nTEST: NO_CLEAR_SETUP"))
        self.assertIn("no supported breakout, breakdown, reclaim, pullback, or range", output)

    def test_unavailable_setup_names_missing_data(self) -> None:
        result = analyze_trade_intel_from_analysis(
            analysis_result(
                technical=None,
                volume_reliable=False,
                news_available=False,
                extended_hours_available=False,
                extended_hours=None,
            )
        )
        output = format_trade_intel(result)
        self.assertIs(result.setup.status, SetupStatus.UNAVAILABLE)
        self.assertTrue(output.startswith("Setup\nTEST: Setup unavailable"))
        self.assertIn("TechnicalAnalysis is unavailable", output)
        self.assertIn("Volume\nUnavailable", output)
        self.assertIn("Catalyst\nUnavailable", output)
        self.assertIn("Session context\nExtended-hours context unavailable", output)

    def test_failed_setup_report_explains_failure_and_repair(self) -> None:
        result, output = _report(
            technical_analysis(
                resistance=price_level(100.3, "resistance"),
                patterns=(pattern("failed_breakout", direction="bearish"),),
            )
        )
        self.assertIs(result.setup.status, SetupStatus.FAILED)
        self.assertIn("TEST: Breakout — failed", output)
        self.assertIn("Setup already failed", output)
        self.assertIn("Structural repair requires", output)


class TradeIntelFormatterContractTests(unittest.TestCase):
    def test_sections_render_in_exact_order(self) -> None:
        _, output = _report(technical_analysis())
        positions = [output.index(f"{title}\n") for title in SECTION_TITLES]
        self.assertEqual(positions, sorted(positions))

    def test_confidence_caps_are_visible(self) -> None:
        result, output = _report(
            technical_analysis(
                resistance=price_level(100.3, "resistance"),
            ),
            volume_reliable=False,
            confidence_caps=("delayed_price:85",),
            confidence_score=90,
        )
        self.assertTrue(result.confidence.caps_applied)
        self.assertIn("Confidence is limited mainly because:", output)
        self.assertIn("price data is delayed (confidence cap: 85%)", output)
        self.assertIn("volume confirmation is incomplete (confidence cap: 60%)", output)
        self.assertNotIn("delayed_price:85", output)

    def test_stale_data_is_visible_in_setup_lead(self) -> None:
        _, output = _report(
            technical_analysis(
                resistance=price_level(100.3, "resistance"),
            ),
            freshness=Freshness.STALE_CACHE,
        )
        setup_body = output.split("Setup\n", 1)[1].split("\n\n", 1)[0]
        self.assertIn("Data context: price stale cache", setup_body)

    def test_weak_anchor_limitation_is_visible(self) -> None:
        _, output = _report(
            technical_analysis(
                higher_trend="up",
                lower_trend="down",
                support=price_level(
                    99.7,
                    "support",
                    touch_count=1,
                    strength=55,
                ),
            )
        )
        self.assertIn(
            "Invalidation relies on a weak observed level; structural confidence is reduced.",
            output,
        )

    def test_advisory_note_is_exact(self) -> None:
        _, output = _report(technical_analysis())
        self.assertTrue(
            output.endswith(
                "Advisory note\n"
                "This is research context, not an instruction to trade."
            )
        )

    def test_forbidden_trade_and_action_wording_is_absent(self) -> None:
        _, output = _report(
            technical_analysis(
                resistance=price_level(100.3, "resistance"),
            )
        )
        forbidden = (
            r"\bbuy\b",
            r"\bsell\b",
            r"\bhold\s+the\s+position\b",
            r"\bkeep\s+holding\b",
            r"\bcontinue\s+holding\b",
            r"\badd\s+to\b",
            r"\btrim\b",
            r"\benter\s+(?:here|the trade)\b",
            r"\bexit\s+(?:here|the trade)\b",
            r"\bplace\s+an\s+order\b",
            r"\bstop[-\s]+loss\b",
            r"\btake[-\s]+profit\b",
        )
        for phrase in forbidden:
            with self.subTest(phrase=phrase):
                self.assertIsNone(re.search(phrase, output, re.IGNORECASE))
        self.assertNotIn("Entry zone", output)
        self.assertNotIn("Target", output)
        self.assertNotIn("Risk/reward", output)

    def test_formatter_is_deterministic_and_does_not_mutate_result(self) -> None:
        result = analyze_trade_intel_from_analysis(
            analysis_result(
                technical=technical_analysis(
                    resistance=price_level(100.3, "resistance"),
                )
            )
        )
        before = result
        expected = format_trade_intel(result)
        for _ in range(20):
            self.assertEqual(format_trade_intel(result), expected)
            self.assertEqual(result, before)

    def test_formatter_rejects_action_language_in_result_content(self) -> None:
        result = analyze_trade_intel_from_analysis(
            analysis_result(technical=technical_analysis())
        )
        unsafe = replace(result, limitations=("Hold the position.",))
        with self.assertRaises(SafetyViolation):
            format_trade_intel(unsafe)

    def test_formatter_module_has_no_engine_or_data_source_imports(self) -> None:
        tree = ast.parse(inspect.getsource(formatter_module))
        imported = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.append(node.module)
        self.assertFalse(
            any(
                name in {
                    "ai_market_workstation.analysis",
                    "ai_market_workstation.router",
                    "ai_market_workstation.trade_intel.engine",
                    "ai_market_workstation.trade_intel.setups",
                    "ai_market_workstation.trade_intel.structure",
                    "ai_market_workstation.trade_intel.context",
                    "ai_market_workstation.trade_intel.confidence",
                }
                or name.startswith("ai_market_workstation.providers")
                for name in imported
            )
        )


class FocusedTradeIntelFormatterTests(unittest.TestCase):
    def test_setup_answer_leads_with_pending_not_confirmed(self) -> None:
        analysis = analysis_result(
            technical=technical_analysis(
                resistance=price_level(100.3, "resistance"),
            )
        )
        result = analyze_trade_intel_from_analysis(
            analysis,
            "Does TEST have a valid breakout?",
        )
        output = format_trade_intel_answer(
            result,
            TradeIntelQuestionFocus.SETUP,
        )

        self.assertTrue(
            output.startswith(
                "Answer\nTEST does not have a confirmed breakout setup."
            )
        )
        self.assertIn("pending confirmation", output)
        self.assertIn("Evidence\n", output)
        self.assertIn("Confidence and limitations\n", output)
        self.assertNotIn("Session context\n", output)

    def test_setup_answer_rejects_requested_kind_when_classifier_differs(self) -> None:
        analysis = analysis_result(
            technical=technical_analysis(
                higher_trend="up",
                lower_trend="down",
                support=price_level(99.7, "support"),
            )
        )
        result = analyze_trade_intel_from_analysis(
            analysis,
            "Does TEST have a breakout?",
        )
        output = format_trade_intel_answer(
            result,
            TradeIntelQuestionFocus.SETUP,
        )

        self.assertIn(
            "TEST does not have a supported breakout setup",
            output,
        )
        self.assertIn("pullback setup with status developing", output)

    def test_invalidation_answer_is_direct_and_fail_closed(self) -> None:
        result = analyze_trade_intel_from_analysis(
            analysis_result(technical=technical_analysis()),
            "What invalidates TEST?",
        )
        output = format_trade_intel_answer(
            result,
            TradeIntelQuestionFocus.INVALIDATION,
        )

        self.assertTrue(output.startswith("Answer\nTEST: Invalidation unavailable"))
        self.assertNotRegex(output, r"Observed invalidation anchor: \d")
        self.assertIn("Confidence and limitations\n", output)

    def test_confirmation_answer_lists_existing_requirements(self) -> None:
        result = analyze_trade_intel_from_analysis(
            analysis_result(
                technical=technical_analysis(
                    resistance=price_level(100.3, "resistance"),
                )
            ),
            "What confirmation does TEST need?",
        )
        output = format_trade_intel_answer(
            result,
            TradeIntelQuestionFocus.CONFIRMATION,
        )

        self.assertTrue(
            output.startswith(
                "Answer\nTEST's breakout setup still needs the listed "
                "structural confirmation."
            )
        )
        self.assertIn("A 5m close is needed above observed resistance", output)
        self.assertIn("Volume state:", output)

    def test_focused_answer_preserves_caps_limitations_and_advisory_note(self) -> None:
        result = analyze_trade_intel_from_analysis(
            analysis_result(
                technical=technical_analysis(
                    resistance=price_level(100.3, "resistance"),
                ),
                volume_reliable=False,
                freshness=Freshness.STALE_CACHE,
                confidence_score=90,
                confidence_caps=("stale_cache_primary_source:65",),
            ),
            "Does TEST have a valid breakout?",
        )
        output = format_trade_intel_answer(
            result,
            TradeIntelQuestionFocus.SETUP,
        )

        self.assertIn("Confidence is limited mainly because:", output)
        self.assertIn("price data is stale or cached (confidence cap: 65%)", output)
        self.assertNotIn("stale_cache_primary_source:65", output)
        self.assertIn("Limitations:", output)
        self.assertTrue(
            output.endswith(
                "Advisory note\n"
                "This is research context, not an instruction to trade."
            )
        )

    def test_focused_answer_is_deterministic_and_safe(self) -> None:
        result = analyze_trade_intel_from_analysis(
            analysis_result(
                technical=technical_analysis(
                    resistance=price_level(100.3, "resistance"),
                )
            ),
            "Does TEST have a valid breakout?",
        )
        expected = format_trade_intel_answer(
            result,
            TradeIntelQuestionFocus.SETUP,
        )

        for _ in range(20):
            self.assertEqual(
                format_trade_intel_answer(
                    result,
                    TradeIntelQuestionFocus.SETUP,
                ),
                expected,
            )

        unsafe = replace(result, limitations=("Hold the position.",))
        with self.assertRaises(SafetyViolation):
            format_trade_intel_answer(
                unsafe,
                TradeIntelQuestionFocus.SETUP,
            )


if __name__ == "__main__":
    unittest.main()
