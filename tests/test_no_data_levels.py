"""Fail-closed behavior when technical levels are unavailable.

These tests verify that when there is no usable quote/candle data, the
analysis output does not invent generic-looking support/warning/recovery
levels. They also verify that valid candle data still produces levels.
"""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_market_workstation.analysis import analyze_with_router, build_mock_router  # noqa: E402
from ai_market_workstation.models import (  # noqa: E402
    AnalysisMode,
    AnalysisRequest,
    Candle,
    CostTier,
    Freshness,
    NewsItem,
    ProviderCapability,
    ProviderResult,
    Quote,
)
from ai_market_workstation.response import format_analysis  # noqa: E402
from ai_market_workstation.router import DataRouter  # noqa: E402


# Forbidden generic defaults that the engine used to emit when no data was
# available. None of these literal numbers should appear in no-data output.
FORBIDDEN_DEFAULT_NUMBERS = ("100.00", "95.00", "105.00")


class _UnavailableQuoteProvider:
    name = "test_no_quote"

    def get_quote(self, symbol: str) -> ProviderResult[Quote]:
        return ProviderResult(
            provider=self.name,
            capability=ProviderCapability.QUOTE,
            data=None,
            timestamp=None,
            freshness=Freshness.UNAVAILABLE,
            latency_ms=1,
            cost_tier=CostTier.FREE,
            cached=False,
            errors=("quote unavailable",),
            reliability_score=0,
        )


class _UnavailableCandleProvider:
    name = "test_no_candles"

    def get_candles(
        self,
        symbol: str,
        timeframe: str,
        extended_hours: bool = True,
        duration: str = "1 D",
    ) -> ProviderResult[list[Candle]]:
        return ProviderResult(
            provider=self.name,
            capability=ProviderCapability.CANDLES,
            data=None,
            timestamp=None,
            freshness=Freshness.UNAVAILABLE,
            latency_ms=1,
            cost_tier=CostTier.FREE,
            cached=False,
            errors=("candles unavailable",),
            reliability_score=0,
        )


class _UnavailableNewsProvider:
    name = "test_no_news"

    def get_news(self, symbol: str) -> ProviderResult[list[NewsItem]]:
        return ProviderResult(
            provider=self.name,
            capability=ProviderCapability.NEWS,
            data=None,
            timestamp=None,
            freshness=Freshness.UNAVAILABLE,
            latency_ms=1,
            cost_tier=CostTier.FREE,
            cached=False,
            errors=("news unavailable",),
            reliability_score=0,
        )


def _no_data_router() -> DataRouter:
    """Router whose quote, candle, and news providers all fail closed."""
    template = build_mock_router()
    return DataRouter(
        quote_providers=[_UnavailableQuoteProvider()],
        news_providers=[_UnavailableNewsProvider()],
        portfolio_provider=template.portfolio_provider,
        candle_providers=[_UnavailableCandleProvider()],
        account_provider=template.account_provider,
        health_provider=None,
    )


class NoDataTechnicalLevelsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.router = _no_data_router()
        # PYPL is not held in the mock portfolio, so this mirrors a watchlist
        # symbol with no usable price/candle data.
        self.result = analyze_with_router(
            AnalysisRequest("PYPL", AnalysisMode.DEEP),
            self.router,
        )

    def test_no_default_support_warning_recovery_numbers_in_key_levels(self) -> None:
        key_levels = self.result.sections["Key levels"]
        for forbidden in FORBIDDEN_DEFAULT_NUMBERS:
            self.assertNotIn(
                forbidden,
                key_levels,
                f"Found forbidden default level number {forbidden} in Key levels",
            )
        # No bare numeric "support: 100" / "warning area: 95" patterns at all.
        self.assertNotRegex(
            key_levels,
            r"\bSupport:\s*\d+(?:\.\d+)?\b",
            "Key levels must not present a numeric support without market evidence.",
        )
        self.assertNotRegex(
            key_levels,
            r"\bRecovery signal:\s*\d+(?:\.\d+)?\b",
            "Key levels must not present a numeric recovery without market evidence.",
        )
        self.assertNotRegex(
            key_levels,
            r"Warning area:\s*\d+(?:\.\d+)?\b",
            "Key levels must not present a numeric warning area without market evidence.",
        )

    def test_key_levels_section_states_unavailable(self) -> None:
        key_levels = self.result.sections["Key levels"].lower()
        self.assertIn("technical levels unavailable", key_levels)

    def test_scenarios_section_has_no_default_numeric_levels(self) -> None:
        scenarios = self.result.sections["Scenarios"]
        for forbidden in FORBIDDEN_DEFAULT_NUMBERS:
            self.assertNotIn(
                forbidden,
                scenarios,
                f"Found forbidden default level number {forbidden} in Scenarios",
            )
        # No price-shaped tokens at all (e.g., 100.00, 105.50) in the scenario
        # narration when levels are unavailable.
        price_pattern = re.compile(r"\b\d+\.\d{2}\b")
        self.assertEqual(
            price_pattern.findall(scenarios),
            [],
            f"Scenarios must not include numeric levels without market evidence: {scenarios}",
        )

    def test_no_data_caps_or_lowers_confidence(self) -> None:
        confidence = self.result.confidence
        self.assertIn("missing_technical_levels:55", confidence.caps_applied)
        self.assertLessEqual(
            confidence.final_score,
            55,
            "Confidence must be capped when technical levels are unavailable.",
        )

    def test_full_output_does_not_advertise_default_levels(self) -> None:
        rendered = format_analysis(self.result)
        # The combined response must not present any of the legacy default
        # numbers from the old hardcoded LEVELS dict / fallback.
        for forbidden in FORBIDDEN_DEFAULT_NUMBERS:
            self.assertNotIn(forbidden, rendered)


class ValidDataLevelsRegressionTests(unittest.TestCase):
    def test_valid_candles_still_produce_levels(self) -> None:
        result = analyze_with_router(
            AnalysisRequest("INTC", AnalysisMode.DEEP),
            build_mock_router(),
        )
        key_levels = result.sections["Key levels"]
        scenarios = result.sections["Scenarios"]

        # Mock candles for INTC have a real low/high range, so support and
        # recovery must both be reported with real numeric values, and the
        # output must not say "Technical levels unavailable".
        self.assertNotIn("Technical levels unavailable", key_levels)
        self.assertRegex(key_levels, r"\bSupport:\s*\d+(?:\.\d+)?")
        self.assertRegex(key_levels, r"\bRecovery signal:\s*\d+(?:\.\d+)?")

        # Bullish/Bearish branches still mention the support level.
        self.assertIn("Bullish:", scenarios)
        self.assertIn("Bearish:", scenarios)

        # And the confidence is not capped by the no-data guard.
        self.assertNotIn("missing_technical_levels:55", result.confidence.caps_applied)


if __name__ == "__main__":
    unittest.main()
