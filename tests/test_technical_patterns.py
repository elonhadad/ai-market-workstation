"""Tests for pattern detection — both positive detection and false-positive prevention."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_market_workstation.technical.patterns import detect_patterns
from tests.fixtures import (
    BEARISH_ENGULFING,
    BULLISH_ENGULFING,
    DOJI,
    FAILED_BREAKDOWN,
    FAILED_BREAKOUT,
    GAP_DOWN_REVERSAL,
    GAP_UP_REVERSAL,
    HAMMER,
    LONG_LOWER_WICK,
    LONG_UPPER_WICK,
    NO_SIGNAL_SIDEWAYS,
    SHOOTING_STAR,
)


class EngulfingTests(unittest.TestCase):
    def test_bullish_engulfing_detected(self):
        signals = detect_patterns(BULLISH_ENGULFING, "5m")
        names = [s.name for s in signals]
        self.assertIn("bullish_engulfing", names)
        sig = next(s for s in signals if s.name == "bullish_engulfing")
        self.assertEqual(sig.direction, "bullish")
        self.assertEqual(sig.category, "reversal")
        self.assertEqual(sig.candle_count, 2)

    def test_bearish_engulfing_detected(self):
        signals = detect_patterns(BEARISH_ENGULFING, "5m")
        names = [s.name for s in signals]
        self.assertIn("bearish_engulfing", names)
        sig = next(s for s in signals if s.name == "bearish_engulfing")
        self.assertEqual(sig.direction, "bearish")

    def test_bullish_engulfing_ignores_flat_market_noise(self):
        from tests.fixtures import _c

        flat_noise = [
            _c(100.00, 100.07, 99.94, 100.01, 1000)
            for _ in range(13)
        ]
        flat_noise.extend([
            _c(100.00, 100.04, 99.94, 99.95, 1000),
            _c(99.94, 100.04, 99.93, 100.02, 1000),
        ])

        signals = detect_patterns(flat_noise, "5m")
        names = [signal.name for signal in signals]

        self.assertNotIn("bullish_engulfing", names)

    def test_real_bullish_engulfing_fixture_still_detects(self):
        signals = detect_patterns(BULLISH_ENGULFING, "5m")
        names = [signal.name for signal in signals]

        self.assertIn("bullish_engulfing", names)


class HammerTests(unittest.TestCase):
    def test_hammer_detected(self):
        signals = detect_patterns(HAMMER, "5m")
        names = [s.name for s in signals]
        self.assertIn("hammer", names)
        sig = next(s for s in signals if s.name == "hammer")
        self.assertEqual(sig.direction, "bullish")
        self.assertEqual(sig.candle_count, 1)


class ShootingStarTests(unittest.TestCase):
    def test_shooting_star_detected(self):
        signals = detect_patterns(SHOOTING_STAR, "5m")
        names = [s.name for s in signals]
        self.assertIn("shooting_star", names)
        sig = next(s for s in signals if s.name == "shooting_star")
        self.assertEqual(sig.direction, "bearish")


class DojiTests(unittest.TestCase):
    def test_doji_detected(self):
        signals = detect_patterns(DOJI, "5m")
        names = [s.name for s in signals]
        self.assertIn("doji", names)
        sig = next(s for s in signals if s.name == "doji")
        self.assertEqual(sig.direction, "neutral")
        self.assertEqual(sig.strength, 40)


class WickRejectionTests(unittest.TestCase):
    def test_long_upper_wick_detected(self):
        signals = detect_patterns(LONG_UPPER_WICK, "5m")
        names = [s.name for s in signals]
        self.assertIn("long_upper_wick_rejection", names)

    def test_long_lower_wick_detected(self):
        signals = detect_patterns(LONG_LOWER_WICK, "5m")
        names = [s.name for s in signals]
        self.assertIn("long_lower_wick_rejection", names)


class GapReversalTests(unittest.TestCase):
    def test_gap_up_reversal_detected(self):
        signals = detect_patterns(GAP_UP_REVERSAL, "5m")
        names = [s.name for s in signals]
        self.assertIn("gap_up_reversal", names)

    def test_gap_down_reversal_detected(self):
        signals = detect_patterns(GAP_DOWN_REVERSAL, "5m")
        names = [s.name for s in signals]
        self.assertIn("gap_down_reversal", names)


class FailedBreakoutTests(unittest.TestCase):
    def test_failed_breakout_detected(self):
        signals = detect_patterns(FAILED_BREAKOUT, "5m")
        names = [s.name for s in signals]
        self.assertIn("failed_breakout", names)
        sig = next(s for s in signals if s.name == "failed_breakout")
        self.assertEqual(sig.direction, "bearish")
        self.assertEqual(sig.category, "structure")

    def test_failed_breakdown_detected(self):
        signals = detect_patterns(FAILED_BREAKDOWN, "5m")
        names = [s.name for s in signals]
        self.assertIn("failed_breakdown", names)
        sig = next(s for s in signals if s.name == "failed_breakdown")
        self.assertEqual(sig.direction, "bullish")


class FalsePositivePreventionTests(unittest.TestCase):
    """Verify that no signals fire on benign, sideways price action."""

    def test_no_signal_on_sideways(self):
        signals = detect_patterns(NO_SIGNAL_SIDEWAYS, "5m")
        # These candles have tiny bodies and balanced wicks — nothing should fire
        self.assertEqual(len(signals), 0, f"Unexpected signals: {[s.name for s in signals]}")

    def test_no_signal_on_empty(self):
        self.assertEqual(detect_patterns([], "5m"), ())

    def test_no_signal_on_single_candle(self):
        from tests.fixtures import _c
        self.assertEqual(detect_patterns([_c(50, 51, 49, 50)], "5m"), ())


class PatternMetadataTests(unittest.TestCase):
    """Verify all signals have proper metadata."""

    def test_all_signals_have_required_fields(self):
        all_fixtures = [
            BULLISH_ENGULFING, BEARISH_ENGULFING, HAMMER,
            SHOOTING_STAR, DOJI, LONG_UPPER_WICK,
            GAP_UP_REVERSAL, FAILED_BREAKOUT,
        ]
        for fixture in all_fixtures:
            signals = detect_patterns(fixture, "15m")
            for sig in signals:
                self.assertIn(sig.category, ("reversal", "structure"))
                self.assertIn(sig.direction, ("bullish", "bearish", "neutral"))
                self.assertGreaterEqual(sig.strength, 0)
                self.assertLessEqual(sig.strength, 100)
                self.assertEqual(sig.timeframe, "15m")
                self.assertTrue(sig.explanation)
                self.assertTrue(sig.failure_condition)


if __name__ == "__main__":
    unittest.main()
