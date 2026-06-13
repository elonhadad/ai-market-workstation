from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_market_workstation.analysis import analyze_with_mocks, watchlist_summary_with_mocks  # noqa: E402
from ai_market_workstation.extended_hours import analyze_extended_hours  # noqa: E402
from ai_market_workstation.models import AnalysisMode, AnalysisRequest, Candle, NewsItem  # noqa: E402
from ai_market_workstation.news import analyze_news  # noqa: E402
from ai_market_workstation.response import format_analysis  # noqa: E402


class Phase4IntelligenceTests(unittest.TestCase):
    def test_generic_market_headline_is_low_relevance(self) -> None:
        summary = analyze_news(
            "INTC",
            [
                NewsItem(
                    "INTC",
                    "These S&P 500 stocks are moving as broader market pressure builds",
                    "mock",
                    "2026-05-12T14:30:00Z",
                    "market",
                    "medium",
                )
            ],
        )
        self.assertEqual(summary.generic_count, 1)
        self.assertFalse(summary.has_strong_company_catalyst)
        self.assertLess(summary.average_relevance, 40)
        self.assertLess(summary.confidence_impact, 0)

    def test_symbol_specific_headline_scores_higher(self) -> None:
        summary = analyze_news(
            "PYPL",
            [
                NewsItem(
                    "PYPL",
                    "PYPL raises guidance as checkout volume improves",
                    "mock",
                    "2026-05-12T14:30:00Z",
                    "company_specific",
                    "high",
                )
            ],
        )
        self.assertEqual(summary.strong_company_specific_count, 1)
        self.assertGreaterEqual(summary.average_relevance, 80)
        self.assertGreater(summary.confidence_impact, 0)

    def test_extended_hours_detects_abnormal_gap(self) -> None:
        summary = analyze_extended_hours(
            [
                Candle("INTC", "5 mins", "2026-05-12T04:00:00-04:00", 105, 106, 104, 105, 1000, True),
                Candle("INTC", "5 mins", "2026-05-12T09:30:00-04:00", 100, 101, 99, 100, 5000, True),
            ]
        )
        self.assertTrue(summary.premarket_detected)
        self.assertTrue(summary.regular_detected)
        self.assertTrue(summary.abnormal_move)
        self.assertIsNotNone(summary.overnight_support)

    def test_analysis_includes_sector_contradiction_and_news_explanation(self) -> None:
        result = analyze_with_mocks(AnalysisRequest("INTC", AnalysisMode.DEEP))
        output = format_analysis(result)
        self.assertIn("News intelligence", output)
        self.assertIn("Generic/low-relevance items: 1", output)
        self.assertIn("Contradictions", output)
        self.assertIn("no strong company-specific news catalyst", output)

    def test_watchlist_summary_identifies_movers_and_clusters(self) -> None:
        summary = watchlist_summary_with_mocks(("INTC", "MU", "PYPL", "IREN"))
        self.assertTrue(summary.strongest)
        self.assertTrue(summary.weakest)
        self.assertIn("semiconductors_and_ai", summary.correlated_risk_clusters)


if __name__ == "__main__":
    unittest.main()
