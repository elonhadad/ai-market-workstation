from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_market_workstation.analysis import analyze_with_mocks  # noqa: E402
from ai_market_workstation.models import AnalysisMode, AnalysisRequest, Candle  # noqa: E402
from ai_market_workstation.response import format_analysis  # noqa: E402
from ai_market_workstation.technical import analyze_candles  # noqa: E402


class Phase3AnalysisTests(unittest.TestCase):
    def test_basic_technical_analysis_uses_candle_data(self) -> None:
        summary = analyze_candles(
            [
                Candle("T", "5 mins", "t1", 10.0, 11.0, 9.8, 10.5, 100, True),
                Candle("T", "5 mins", "t2", 10.5, 12.0, 10.4, 12.0, 150, True),
            ]
        )
        self.assertEqual(summary.trend, "up")
        self.assertEqual(summary.support, 9.8)
        self.assertEqual(summary.resistance, 12.0)
        self.assertTrue(summary.volume_available)

    def test_response_discloses_quote_and_candle_extended_hours_separately(self) -> None:
        result = analyze_with_mocks(AnalysisRequest("PYPL", AnalysisMode.FAST))
        output = format_analysis(result)
        self.assertIn("Quote extended hours available: no", output)
        self.assertIn("Candle extended hours available: yes", output)

    def test_degraded_response_discloses_fallback_confidence_penalties(self) -> None:
        result = analyze_with_mocks(AnalysisRequest("PYPL", AnalysisMode.FAST, degraded=True))
        output = format_analysis(result)
        self.assertIn("fallback", output.lower())
        self.assertIn("Main confidence blockers:", output)
        self.assertIn("Why confidence is not higher:", output)
        self.assertLessEqual(result.confidence.final_score, 75)


if __name__ == "__main__":
    unittest.main()
