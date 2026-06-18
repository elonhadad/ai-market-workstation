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

    def test_extended_hours_calculates_current_premarket_movement(self) -> None:
        summary = analyze_extended_hours(
            [
                Candle("INTC", "5 mins", "2026-05-12T04:05:00-04:00", 101, 106, 100, 105, 1000, True),
                Candle("INTC", "5 mins", "2026-05-12T04:00:00-04:00", 100, 102, 99, 101, 1000, True),
                Candle("INTC", "5 mins", "2026-05-12T09:30:00-04:00", 100, 101, 99, 100, 5000, True),
            ],
            prior_session_comparison_close=100,
        )
        self.assertTrue(summary.premarket_detected)
        self.assertTrue(summary.regular_detected)
        self.assertTrue(summary.abnormal_move)
        self.assertEqual(summary.prior_session_comparison_close, 100)
        self.assertEqual(summary.premarket_price, 105)
        self.assertEqual(summary.premarket_price_timestamp, "2026-05-12T04:05:00-04:00")
        self.assertAlmostEqual(summary.premarket_change_pct or 0, 5.0)
        self.assertAlmostEqual(summary.overnight_gap_pct or 0, 0.0)
        self.assertIsNotNone(summary.overnight_support)

    def test_extended_hours_missing_comparison_close_is_unavailable_not_flat(self) -> None:
        summary = analyze_extended_hours(
            [
                Candle("INTC", "5 mins", "2026-05-12T04:00:00-04:00", 100, 102, 99, 101, 1000, True),
                Candle("INTC", "5 mins", "2026-05-12T04:05:00-04:00", 101, 103, 100, 102, 1000, True),
            ]
        )

        self.assertTrue(summary.premarket_detected)
        self.assertEqual(summary.premarket_price, 102)
        self.assertIsNone(summary.prior_session_comparison_close)
        self.assertIsNone(summary.premarket_change_pct)
        self.assertIsNone(summary.overnight_gap_pct)
        self.assertFalse(summary.abnormal_move)
        self.assertIn("unavailable", summary.note)
        self.assertNotIn("+0.00%", summary.note)

    def test_extended_hours_uses_latest_premarket_market_date(self) -> None:
        summary = analyze_extended_hours(
            [
                Candle("INTC", "5 mins", "2026-05-11T09:00:00-04:00", 90, 91, 89, 90, 1000, True),
                Candle("INTC", "5 mins", "2026-05-12T09:10:00-04:00", 102, 104, 101, 103, 1000, True),
                Candle("INTC", "5 mins", "2026-05-12T09:00:00-04:00", 100, 103, 99, 101, 1000, True),
            ],
            prior_session_comparison_close=100,
        )

        self.assertEqual(summary.premarket_price, 103)
        self.assertEqual(summary.premarket_price_timestamp, "2026-05-12T09:10:00-04:00")
        self.assertAlmostEqual(summary.premarket_change_pct or 0, 3.0)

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
