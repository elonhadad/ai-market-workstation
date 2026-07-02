from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_market_workstation.analysis import _position_context, analyze_with_mocks, analyze_with_router, build_mock_router  # noqa: E402
from ai_market_workstation.models import AnalysisMode, AnalysisRequest, Position  # noqa: E402
from ai_market_workstation.providers.unavailable import UnavailablePortfolioProvider  # noqa: E402
from ai_market_workstation.response import format_analysis  # noqa: E402
from ai_market_workstation.technical.models import TechnicalAnalysis  # noqa: E402


class AnalysisResponseTests(unittest.TestCase):
    def test_held_position_includes_personalized_fields(self) -> None:
        result = analyze_with_mocks(AnalysisRequest("INTC", AnalysisMode.FAST))
        output = format_analysis(result)
        self.assertTrue(result.is_held)
        self.assertIn("Quantity: 120", output)
        self.assertIn("Average cost: 28.40", output)
        self.assertIn("Broker-reported PnL", output)
        self.assertNotIn("Estimated PnL", output)
        self.assertIn("Profit at risk", output)

    def test_position_context_labels_provider_reported_pnl(self) -> None:
        position = Position(
            symbol="DRAM",
            quantity=45,
            average_cost=53.15,
            market_value=2947.50,
            unrealized_pnl=555.95,
            unrealized_pnl_pct=23.2,
            snapshot_time="2026-06-13T17:32:26+00:00",
            concentration_pct=0,
        )

        output = _position_context(
            position,
            65.55,
            {"support": 62.29, "recovery": 66.17, "warning": 61.04},
            "ibkr",
        )

        self.assertIn("Broker-reported PnL: +555.95 (+23.2%).", output)
        self.assertNotIn("Estimated PnL: +555.95", output)
        self.assertNotIn("Estimated PnL: +555.95 (+23.2%, provider-reported)", output)

    def test_position_context_estimates_pnl_when_provider_values_are_empty(self) -> None:
        position = Position(
            symbol="IREN",
            quantity=18,
            average_cost=56.24,
            market_value=0,
            unrealized_pnl=0,
            unrealized_pnl_pct=0,
            snapshot_time="2026-05-13T05:38:56+00:00",
            concentration_pct=0,
        )

        output = _position_context(
            position,
            56.57,
            {"support": 53.0, "recovery": 57.22, "warning": 51.94},
            "yahoo_fallback",
        )

        self.assertIn("Estimated PnL: +5.94 (+0.6%, estimated from fallback market data price).", output)
        self.assertIn("giving back open gains", output)
        self.assertIn("Concentration: unavailable", output)

    def test_position_context_uses_downside_language_when_below_cost(self) -> None:
        position = Position(
            symbol="IREN",
            quantity=18,
            average_cost=56.24,
            market_value=0,
            unrealized_pnl=0,
            unrealized_pnl_pct=0,
            snapshot_time="2026-05-13T05:38:56+00:00",
            concentration_pct=0,
        )

        output = _position_context(
            position,
            55.63,
            {"support": 53.0, "recovery": 57.22, "warning": 51.94},
            "ibkr",
        )

        self.assertIn("Estimated PnL: -10.98 (-1.1%, estimated from broker market data price).", output)
        self.assertIn("further downside rather than giving back gains", output)

    def test_non_held_symbol_uses_watchlist_framing(self) -> None:
        result = analyze_with_mocks(AnalysisRequest("PYPL", AnalysisMode.FAST))
        output = format_analysis(result)
        self.assertFalse(result.is_held)
        self.assertIn("not held", output)
        self.assertIn("No portfolio context is required", output)
        self.assertIn("setup quality", output)

    def test_unavailable_portfolio_context_is_not_reported_as_non_held(self) -> None:
        router = build_mock_router(degraded=True)
        router.portfolio_provider = UnavailablePortfolioProvider("Portfolio context unavailable in configured degraded mode.")

        result = analyze_with_router(AnalysisRequest("INTC", AnalysisMode.FAST, degraded=True), router)
        output = format_analysis(result)

        self.assertFalse(result.is_held)
        self.assertIn("portfolio context is unavailable", output.lower())
        self.assertIn("No held-position fields are inferred", output)
        self.assertNotIn("Quantity: 120", output)
        self.assertNotIn("is not held in the current portfolio context", output)
        self.assertNotIn("not held", output.lower())

    def test_deep_response_discloses_session_and_quote_candle_mismatch(self) -> None:
        result = analyze_with_mocks(AnalysisRequest("INTC", AnalysisMode.DEEP))
        output = format_analysis(result)

        self.assertIn("Market session", output)
        self.assertIn("Current Israel time:", output)
        self.assertIn("Current ET time:", output)
        self.assertIn("Current market session:", output)
        self.assertIn("Price/candle check", output)
        self.assertIn("Quote source:", output)
        self.assertIn("Quote timestamp Israel:", output)
        self.assertIn("Latest candle timestamp Israel:", output)
        self.assertIn("Latest candle close:", output)
        self.assertIn("Difference:", output)
        self.assertIn("A mismatch can be expected", output)

    def test_degraded_mode_discloses_fallback_and_cap(self) -> None:
        result = analyze_with_mocks(AnalysisRequest("MU", AnalysisMode.FAST, degraded=True))
        output = format_analysis(result)
        self.assertTrue(result.is_held)
        self.assertIn("degraded mode", output)
        self.assertIn("fallback market data", output)
        self.assertIn("fallback", output.lower())
        self.assertLessEqual(result.confidence.final_score, 65)

    def test_response_shape_contains_required_sections(self) -> None:
        result = analyze_with_mocks(AnalysisRequest("INTC", AnalysisMode.FAST))
        self.assertIn("Fast read", result.sections)
        self.assertIn("Data status", result.sections)
        self.assertIn("Confidence", result.sections)
        self.assertIn("Risk notes", result.sections)

    def test_analysis_result_exposes_existing_multi_timeframe_artifact(self) -> None:
        for mode in (AnalysisMode.FAST, AnalysisMode.DEEP):
            with self.subTest(mode=mode):
                result = analyze_with_mocks(AnalysisRequest("INTC", mode))
                self.assertIsInstance(result.technical_analysis, TechnicalAnalysis)
                self.assertIsNotNone(result.technical)
                self.assertEqual(
                    result.technical.latest_close,
                    result.technical_analysis.latest_close,
                )


if __name__ == "__main__":
    unittest.main()
