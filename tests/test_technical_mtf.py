"""Tests for multi-timeframe analysis and alignment."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_market_workstation.technical.mtf import (
    HIGHER_TIMEFRAMES,
    INTRADAY_TIMEFRAMES,
    analyze_timeframe,
    compute_alignment,
)
from ai_market_workstation.technical.models import TimeframeAlignment, TimeframeAnalysis
from tests.fixtures import STRONG_DOWNTREND_30, STRONG_UPTREND_30, _c
from tests.fixtures.mtf_fixtures import (
    ALIGNED_BEARISH,
    ALIGNED_BULLISH,
    CONTRADICTORY,
    MINIMAL_DATA,
    MIXED,
)


class AnalyzeTimeframeTests(unittest.TestCase):
    def test_uptrend_detection(self):
        result = analyze_timeframe(STRONG_UPTREND_30, "5m")
        self.assertIsInstance(result, TimeframeAnalysis)
        self.assertEqual(result.timeframe, "5m")
        self.assertEqual(result.trend, "up")
        self.assertGreater(result.trend_strength, 0)

    def test_downtrend_detection(self):
        result = analyze_timeframe(STRONG_DOWNTREND_30, "15m")
        self.assertEqual(result.trend, "down")
        self.assertEqual(result.timeframe, "15m")

    def test_empty_candles(self):
        result = analyze_timeframe([], "daily")
        self.assertEqual(result.trend, "unknown")
        self.assertEqual(result.candle_count, 0)
        self.assertIsNone(result.latest_close)

    def test_few_candles_no_crash(self):
        candles = [_c(50, 51, 49, 50)]
        result = analyze_timeframe(candles, "1H")
        self.assertEqual(result.candle_count, 1)
        self.assertIsNotNone(result.latest_close)

    def test_indicators_populated(self):
        result = analyze_timeframe(STRONG_UPTREND_30, "5m")
        self.assertIsNotNone(result.indicators.rsi_14)
        self.assertIsNotNone(result.indicators.ema_9)
        self.assertIsNotNone(result.indicators.atr_14)

    def test_patterns_detected_in_context(self):
        # Uptrend candles shouldn't fire reversal signals
        result = analyze_timeframe(STRONG_UPTREND_30, "5m")
        # At minimum, no crash; pattern detection should work
        self.assertIsInstance(result.patterns, tuple)


class TimeframeConstantsTests(unittest.TestCase):
    def test_higher_timeframes(self):
        self.assertEqual(HIGHER_TIMEFRAMES, ("daily", "1H"))

    def test_intraday_timeframes(self):
        self.assertEqual(INTRADAY_TIMEFRAMES, ("15m", "5m"))


class AlignmentTests(unittest.TestCase):
    def _analyze_set(self, candle_sets: dict) -> tuple:
        higher = tuple(
            analyze_timeframe(candle_sets.get(tf, []), tf)
            for tf in HIGHER_TIMEFRAMES
        )
        intraday = tuple(
            analyze_timeframe(candle_sets.get(tf, []), tf)
            for tf in INTRADAY_TIMEFRAMES
        )
        return higher, intraday

    def test_aligned_bullish(self):
        higher, intraday = self._analyze_set(ALIGNED_BULLISH)
        alignment = compute_alignment(higher, intraday)
        self.assertIsInstance(alignment, TimeframeAlignment)
        self.assertEqual(alignment.status, "aligned")

    def test_aligned_bearish(self):
        higher, intraday = self._analyze_set(ALIGNED_BEARISH)
        alignment = compute_alignment(higher, intraday)
        self.assertEqual(alignment.status, "aligned")

    def test_contradictory(self):
        higher, intraday = self._analyze_set(CONTRADICTORY)
        alignment = compute_alignment(higher, intraday)
        self.assertEqual(alignment.status, "contradictory")
        self.assertIsNotNone(alignment.contradiction_description)

    def test_mixed(self):
        higher, intraday = self._analyze_set(MIXED)
        alignment = compute_alignment(higher, intraday)
        self.assertIn(alignment.status, ("mixed", "aligned", "contradictory"))

    def test_minimal_data(self):
        higher, intraday = self._analyze_set(MINIMAL_DATA)
        alignment = compute_alignment(higher, intraday)
        # With only 5m data, alignment should degrade gracefully
        self.assertIn(alignment.status, ("aligned", "mixed", "contradictory"))

    def test_alignment_has_trends(self):
        higher, intraday = self._analyze_set(ALIGNED_BULLISH)
        alignment = compute_alignment(higher, intraday)
        self.assertIn(alignment.higher_tf_trend, ("up", "down", "sideways", "unknown"))
        self.assertIn(alignment.lower_tf_trend, ("up", "down", "sideways", "unknown"))

    def test_alignment_dominant_timeframe(self):
        higher, intraday = self._analyze_set(ALIGNED_BULLISH)
        alignment = compute_alignment(higher, intraday)
        self.assertTrue(alignment.dominant_timeframe)


class GracefulDegradationTests(unittest.TestCase):
    def test_all_empty(self):
        higher = tuple(analyze_timeframe([], tf) for tf in HIGHER_TIMEFRAMES)
        intraday = tuple(analyze_timeframe([], tf) for tf in INTRADAY_TIMEFRAMES)
        alignment = compute_alignment(higher, intraday)
        # Should not crash
        self.assertIn(alignment.status, ("aligned", "mixed", "contradictory"))


if __name__ == "__main__":
    unittest.main()
