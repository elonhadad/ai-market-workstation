"""Integration tests for the full multi-timeframe TA engine."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_market_workstation.technical import (
    analyze_candles,
    analyze_multi_timeframe,
)
from ai_market_workstation.technical.models import TechnicalAnalysis
from ai_market_workstation.models import TechnicalSummary
from tests.fixtures import STRONG_UPTREND_30, STRONG_DOWNTREND_30, _c
from tests.fixtures.mtf_fixtures import (
    ALIGNED_BEARISH,
    ALIGNED_BULLISH,
    CONTRADICTORY,
    MINIMAL_DATA,
    MIXED,
)


class BackwardCompatTests(unittest.TestCase):
    """Ensure analyze_candles() still works as before."""

    def test_produces_technical_summary(self):
        result = analyze_candles(STRONG_UPTREND_30)
        self.assertIsInstance(result, TechnicalSummary)
        self.assertEqual(result.trend, "up")
        self.assertIsNotNone(result.latest_close)
        self.assertIsNotNone(result.support)
        self.assertIsNotNone(result.resistance)
        self.assertEqual(result.candle_count, 30)

    def test_none_input(self):
        result = analyze_candles(None)
        self.assertEqual(result.trend, "unknown")
        self.assertEqual(result.candle_count, 0)

    def test_empty_input(self):
        result = analyze_candles([])
        self.assertEqual(result.trend, "unknown")
        self.assertEqual(result.candle_count, 0)

    def test_downtrend(self):
        result = analyze_candles(STRONG_DOWNTREND_30)
        self.assertEqual(result.trend, "down")


class MultiTimeframeIntegrationTests(unittest.TestCase):
    """Test analyze_multi_timeframe() end-to-end."""

    def test_aligned_bullish(self):
        result = analyze_multi_timeframe(ALIGNED_BULLISH)
        self.assertIsInstance(result, TechnicalAnalysis)
        self.assertEqual(result.alignment.status, "aligned")
        self.assertEqual(result.trend, "up")
        self.assertIsNotNone(result.latest_close)
        self.assertTrue(result.volume_available)
        self.assertGreater(result.candle_count, 0)

    def test_aligned_bearish(self):
        result = analyze_multi_timeframe(ALIGNED_BEARISH)
        self.assertEqual(result.alignment.status, "aligned")
        self.assertEqual(result.trend, "down")

    def test_contradictory(self):
        result = analyze_multi_timeframe(CONTRADICTORY)
        self.assertEqual(result.alignment.status, "contradictory")
        self.assertIsNotNone(result.alignment.contradiction_description)

    def test_mixed(self):
        result = analyze_multi_timeframe(MIXED)
        # Should produce some valid result without crashing
        self.assertIsInstance(result, TechnicalAnalysis)

    def test_minimal_data(self):
        result = analyze_multi_timeframe(MINIMAL_DATA)
        self.assertIsInstance(result, TechnicalAnalysis)
        # Should still produce a valid result with only 5m data
        self.assertGreater(result.candle_count, 0)

    def test_all_empty(self):
        result = analyze_multi_timeframe({
            "daily": [],
            "1H": [],
            "15m": [],
            "5m": [],
        })
        self.assertEqual(result.trend, "unknown")
        self.assertEqual(result.candle_count, 0)

    def test_none_values(self):
        result = analyze_multi_timeframe({
            "daily": None,
            "1H": None,
            "15m": None,
            "5m": STRONG_UPTREND_30,
        })
        self.assertIsInstance(result, TechnicalAnalysis)
        self.assertGreater(result.candle_count, 0)


class OvernightPremarketTests(unittest.TestCase):
    """Test overnight/premarket level integration."""

    def test_overnight_levels_in_output(self):
        result = analyze_multi_timeframe(
            ALIGNED_BULLISH,
            overnight_close=105.0,
            overnight_high=112.0,
            overnight_low=102.0,
        )
        # Overnight levels should appear in the level map
        all_supports = [s.price for s in result.levels.supports]
        all_resistances = [r.price for r in result.levels.resistances]
        # At minimum one overnight level should appear, reclassified relative to current price.
        overnight_in_supports = any(price in all_supports for price in (102.0, 105.0, 112.0))
        overnight_in_resistances = 112.0 in all_resistances
        self.assertTrue(
            overnight_in_supports or overnight_in_resistances,
            f"Overnight levels not found. Supports: {all_supports}, Resistances: {all_resistances}"
        )

    def test_premarket_levels_in_output(self):
        result = analyze_multi_timeframe(
            ALIGNED_BULLISH,
            premarket_high=130.0,
            premarket_low=100.0,
        )
        all_supports = [s.price for s in result.levels.supports]
        all_resistances = [r.price for r in result.levels.resistances]
        self.assertIn(130.0, all_resistances)
        self.assertIn(100.0, all_supports)


class ConfidenceScoreTests(unittest.TestCase):
    """Verify confidence score is bounded and reasonable."""

    def test_score_bounded(self):
        result = analyze_multi_timeframe(ALIGNED_BULLISH)
        self.assertGreaterEqual(result.technical_confidence_score, 0)
        self.assertLessEqual(result.technical_confidence_score, 100)

    def test_aligned_scores_higher_than_contradictory(self):
        aligned = analyze_multi_timeframe(ALIGNED_BULLISH)
        contradictory = analyze_multi_timeframe(CONTRADICTORY)
        self.assertGreaterEqual(
            aligned.technical_confidence_score,
            contradictory.technical_confidence_score,
        )

    def test_empty_has_low_score(self):
        result = analyze_multi_timeframe({
            "daily": [],
            "1H": [],
            "15m": [],
            "5m": [],
        })
        self.assertLessEqual(result.technical_confidence_score, 50)


class OutputStructureTests(unittest.TestCase):
    """Verify all output fields are populated correctly."""

    def test_higher_tf_tuple(self):
        result = analyze_multi_timeframe(ALIGNED_BULLISH)
        self.assertEqual(len(result.higher_tf), 2)  # daily, 1H
        self.assertEqual(result.higher_tf[0].timeframe, "daily")
        self.assertEqual(result.higher_tf[1].timeframe, "1H")

    def test_intraday_tuple(self):
        result = analyze_multi_timeframe(ALIGNED_BULLISH)
        self.assertEqual(len(result.intraday), 2)  # 15m, 5m
        self.assertEqual(result.intraday[0].timeframe, "15m")
        self.assertEqual(result.intraday[1].timeframe, "5m")

    def test_note_not_empty(self):
        result = analyze_multi_timeframe(ALIGNED_BULLISH)
        self.assertTrue(result.note)

    def test_reversal_signals_are_reversals(self):
        result = analyze_multi_timeframe(ALIGNED_BULLISH)
        for sig in result.reversal_signals:
            self.assertEqual(sig.category, "reversal")

    def test_continuation_signals_empty_in_ta1(self):
        result = analyze_multi_timeframe(ALIGNED_BULLISH)
        self.assertEqual(result.continuation_signals, ())


if __name__ == "__main__":
    unittest.main()
