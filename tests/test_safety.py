from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_market_workstation.safety import (  # noqa: E402
    SafetyViolation,
    assert_safe_response,
    validate_advisory_text,
    validate_no_forbidden_api_names,
    validate_trade_intel_text,
)
from ai_market_workstation.analysis import analyze_with_router, build_mock_router  # noqa: E402
from ai_market_workstation.models import AnalysisMode, AnalysisRequest  # noqa: E402


class SafetyTests(unittest.TestCase):
    def test_allows_practical_advisory_guidance(self) -> None:
        validate_advisory_text("Risk is elevated below 34.50 and recovery above 36.40 would reduce concern.")

    def test_blocks_executable_trading_language(self) -> None:
        forbidden = (
            "Sell now because support broke.",
            "Buy shares if it reclaims the level.",
            "Sell the position below support.",
            "Enter here because volume improved.",
            "Exit here if the bounce fails.",
            "Stop loss at 48.50.",
        )
        for text in forbidden:
            with self.subTest(text=text):
                with self.assertRaises(SafetyViolation):
                    validate_advisory_text(text)

    def test_trade_intel_blocks_action_phrases(self) -> None:
        forbidden = (
            "Buy.",
            "Sell here.",
            "Hold this.",
            "Hold the position.",
            "Keep holding.",
            "Continue holding.",
            "Add.",
            "Add to your position.",
            "Trim the position.",
            "Enter here.",
            "Enter the trade.",
            "Exit here.",
            "Exit the trade.",
            "Place an order.",
            "Set a stop.",
            "Stop loss at 48.50.",
            "Use a stop-loss.",
            "Take profit.",
            "Use a take-profit.",
            "Use the target price as an order target.",
        )
        for text in forbidden:
            with self.subTest(text=text):
                with self.assertRaises(SafetyViolation):
                    validate_trade_intel_text(text)

    def test_trade_intel_allows_research_language(self) -> None:
        allowed = (
            "This is a held symbol.",
            "The held position has elevated volatility.",
            "Holding context is unavailable.",
            "Follow-through confirmation is still needed.",
            "Invalidation requires a close below support.",
            "Price must remain above resistance.",
            "Price must remain below support.",
            "The setup failed.",
            "Setup repair requires renewed confirmation.",
            "Price must hold this level for structural confirmation.",
            "Lower-timeframe trend must stop weakening.",
            "Cross-and-hold history is unavailable.",
            "The session may enter a higher-volatility state.",
            "Exit conditions are outside this research surface.",
            "Extended-hours context is unavailable.",
        )
        for text in allowed:
            with self.subTest(text=text):
                validate_trade_intel_text(text)

    def test_blocks_forbidden_api_names_outside_allowlist(self) -> None:
        with self.assertRaises(SafetyViolation):
            validate_no_forbidden_api_names("client.placeOrder(contract, order)")

    def test_response_sections_are_validated(self) -> None:
        assert_safe_response({"Risk notes": "This is advisory risk analysis, not an executable instruction."})

    def test_forbidden_order_api_names_are_confined_to_safety_module(self) -> None:
        root = Path(__file__).resolve().parents[1]
        forbidden = ("placeOrder", "cancelOrder", "reqGlobalCancel", "exerciseOptions")
        offenders: list[str] = []
        for path in (root / "src").rglob("*.py"):
            if path.name == "safety.py":
                continue
            text = path.read_text()
            if any(name in text for name in forbidden):
                offenders.append(str(path.relative_to(root)))
        self.assertEqual(offenders, [])


class EngineLayerSafetyTests(unittest.TestCase):
    """Regression tests: unsafe text cannot escape through AnalysisResult.sections."""

    def test_engine_blocks_forbidden_phrase_in_sections(self) -> None:
        """Injecting forbidden text into build_sections output triggers SafetyViolation at the engine layer."""
        from unittest.mock import patch

        request = AnalysisRequest("INTC", AnalysisMode.FAST)
        router = build_mock_router()

        # Patch build_sections to inject a forbidden phrase
        with patch("ai_market_workstation.analysis.build_sections") as mock_build:
            mock_build.return_value = {
                "Fast read": "Sell now because support broke.",
                "Data status": "Data is fine.",
            }
            with self.assertRaises(SafetyViolation):
                analyze_with_router(request, router)

    def test_engine_blocks_multiple_forbidden_phrases(self) -> None:
        """Multiple forbidden phrases in different sections all get caught."""
        from unittest.mock import patch

        request = AnalysisRequest("INTC", AnalysisMode.FAST)
        router = build_mock_router()

        with patch("ai_market_workstation.analysis.build_sections") as mock_build:
            mock_build.return_value = {
                "Fast read": "Buy shares if it reclaims the level.",
                "Risk notes": "Stop loss at 34.50 is recommended.",
            }
            with self.assertRaises(SafetyViolation):
                analyze_with_router(request, router)

    def test_engine_allows_clean_advisory_text(self) -> None:
        """Normal advisory text passes through without raising."""
        result = analyze_with_router(
            AnalysisRequest("INTC", AnalysisMode.FAST),
            build_mock_router(),
        )
        # Should return normally; assert we get a result with sections
        self.assertIn("Fast read", result.sections)


if __name__ == "__main__":
    unittest.main()
