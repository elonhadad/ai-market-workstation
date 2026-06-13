"""Tests for support/resistance level detection."""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_market_workstation.technical.levels import compute_levels
from tests.fixtures import _c


class SwingLevelTests(unittest.TestCase):
    def test_swing_high_detected(self):
        # Create a clear swing high at candle index 5 (high=55)
        candles = [
            _c(50, 51, 49, 50),
            _c(50, 52, 49, 51),
            _c(51, 53, 50, 52),
            _c(52, 54, 51, 53),
            _c(53, 55, 52, 54),
            _c(54, 56, 53, 55),  # swing high here
            _c(55, 55, 52, 53),
            _c(53, 54, 51, 52),
            _c(52, 53, 50, 51),
        ]
        levels = compute_levels(candles)
        resistance_prices = [r.price for r in levels.resistances]
        self.assertTrue(any(abs(p - 56) < 0.5 for p in resistance_prices),
                        f"Expected resistance near 56, got {resistance_prices}")

    def test_swing_low_detected(self):
        # Create a clear swing low
        candles = [
            _c(55, 56, 54, 55),
            _c(55, 55, 53, 54),
            _c(54, 54, 52, 53),
            _c(53, 53, 51, 52),
            _c(52, 52, 50, 51),
            _c(51, 52, 49, 50),  # swing low here
            _c(50, 52, 49, 51),
            _c(51, 53, 50, 52),
            _c(52, 54, 51, 53),
        ]
        levels = compute_levels(candles)
        support_prices = [s.price for s in levels.supports]
        self.assertTrue(any(abs(p - 49) < 0.5 for p in support_prices),
                        f"Expected support near 49, got {support_prices}")

    def test_empty_candles(self):
        levels = compute_levels([])
        self.assertEqual(levels.supports, ())
        self.assertEqual(levels.resistances, ())
        self.assertIsNone(levels.nearest_support)
        self.assertIsNone(levels.nearest_resistance)

    def test_few_candles_no_crash(self):
        candles = [_c(50, 51, 49, 50), _c(50, 51, 49, 50)]
        levels = compute_levels(candles)
        # Should not crash, may or may not find levels
        self.assertIsNotNone(levels)


class RepeatedTouchTests(unittest.TestCase):
    def test_repeated_touch_resistance(self):
        # Multiple touches near 52 without breaking
        candles = [
            _c(50, 52, 49, 51),
            _c(51, 51.5, 50, 50.5),
            _c(50.5, 52.1, 50, 51),
            _c(51, 51.5, 50, 50.5),
            _c(50.5, 52.05, 50, 51),
            _c(51, 51.5, 50, 50.5),
            _c(50.5, 52, 50, 51),
            _c(51, 51.5, 50, 50.5),
        ]
        levels = compute_levels(candles)
        resistance_prices = [r.price for r in levels.resistances]
        self.assertTrue(any(abs(p - 52) < 0.5 for p in resistance_prices),
                        f"Expected resistance near 52, got {resistance_prices}")

    def test_repeated_touch_support(self):
        # Multiple touches near 48 without breaking
        candles = [
            _c(50, 51, 48, 49),
            _c(49, 50, 49, 49.5),
            _c(49.5, 50, 48.05, 49),
            _c(49, 50, 49, 49.5),
            _c(49.5, 50, 47.95, 49),
            _c(49, 50, 49, 49.5),
            _c(49.5, 50, 48, 49),
            _c(49, 50, 49, 49.5),
        ]
        levels = compute_levels(candles)
        support_prices = [s.price for s in levels.supports]
        self.assertTrue(any(abs(p - 48) < 0.5 for p in support_prices),
                        f"Expected support near 48, got {support_prices}")


class OvernightLevelTests(unittest.TestCase):
    def test_overnight_close_as_support(self):
        candles = [_c(50, 51, 49, 50)] * 5
        levels = compute_levels(candles, overnight_close=48.0)
        support_prices = [s.price for s in levels.supports]
        self.assertIn(48.0, support_prices)
        matching = [s for s in levels.supports if s.price == 48.0]
        self.assertEqual(matching[0].source, "overnight")

    def test_overnight_high_as_resistance(self):
        candles = [_c(50, 51, 49, 50)] * 5
        levels = compute_levels(candles, overnight_high=53.0)
        resistance_prices = [r.price for r in levels.resistances]
        self.assertIn(53.0, resistance_prices)

    def test_overnight_low_as_support(self):
        candles = [_c(50, 51, 49, 50)] * 5
        levels = compute_levels(candles, overnight_low=46.0)
        support_prices = [s.price for s in levels.supports]
        self.assertIn(46.0, support_prices)


class PremarketLevelTests(unittest.TestCase):
    def test_premarket_high_as_resistance(self):
        candles = [_c(50, 51, 49, 50)] * 5
        levels = compute_levels(candles, premarket_high=54.0)
        resistance_prices = [r.price for r in levels.resistances]
        self.assertIn(54.0, resistance_prices)
        matching = [r for r in levels.resistances if r.price == 54.0]
        self.assertEqual(matching[0].source, "premarket")

    def test_premarket_low_as_support(self):
        candles = [_c(50, 51, 49, 50)] * 5
        levels = compute_levels(candles, premarket_low=45.0)
        support_prices = [s.price for s in levels.supports]
        self.assertIn(45.0, support_prices)


class NearestLevelTests(unittest.TestCase):
    def test_nearest_support_below_current_price(self):
        # Use only 3 candles — not enough for swing pivot detection (lookback=3 needs 7+)
        candles = [_c(50, 50.1, 49.9, 50), _c(50, 50.1, 49.9, 50), _c(50, 50.1, 49.9, 50)]
        levels = compute_levels(candles, overnight_low=47.0, premarket_low=45.0)
        # Current price ~50, nearest support should be 47 (closer than 45)
        if levels.nearest_support:
            self.assertEqual(levels.nearest_support.price, 47.0)

    def test_nearest_resistance_above_current_price(self):
        # Use only 3 candles — not enough for swing pivot detection (lookback=3 needs 7+)
        candles = [_c(50, 50.1, 49.9, 50), _c(50, 50.1, 49.9, 50), _c(50, 50.1, 49.9, 50)]
        levels = compute_levels(candles, overnight_high=53.0, premarket_high=56.0)
        # Current price ~50, nearest resistance should be 53 (closer than 56)
        if levels.nearest_resistance:
            self.assertEqual(levels.nearest_resistance.price, 53.0)

    def test_nearest_support_and_resistance_remain_correct_after_filtering(self):
        candles = [_c(50, 50.1, 49.9, 50), _c(50, 50.1, 49.9, 50), _c(50, 50.1, 49.9, 50)]
        levels = compute_levels(
            candles,
            overnight_low=47.0,
            premarket_low=45.0,
            overnight_high=53.0,
            premarket_high=56.0,
        )

        self.assertIsNotNone(levels.nearest_support)
        self.assertIsNotNone(levels.nearest_resistance)
        self.assertEqual(levels.nearest_support.price, 47.0)
        self.assertEqual(levels.nearest_resistance.price, 53.0)


class LevelHardeningTests(unittest.TestCase):
    def test_dense_levels_are_capped_and_filtered(self):
        candles = []
        for i in range(30):
            base = 100 + math.sin(i * 1.15) * 0.8
            candles.append(_c(base - 0.05, base + 0.22, base - 0.22, base + 0.05))

        levels = compute_levels(candles)

        self.assertLessEqual(len(levels.supports), 5)
        self.assertLessEqual(len(levels.resistances), 5)
        self.assertLessEqual(len(levels.supports) + len(levels.resistances), 10)

    def test_levels_are_reclassified_relative_to_latest_close(self):
        candles = [_c(50, 50.1, 49.9, 50), _c(50, 50.1, 49.9, 50), _c(50, 50.1, 49.9, 50)]

        levels = compute_levels(candles, overnight_close=53.0, premarket_low=52.0, overnight_high=47.0)

        support_prices = [level.price for level in levels.supports]
        resistance_prices = [level.price for level in levels.resistances]
        self.assertNotIn(53.0, support_prices)
        self.assertNotIn(52.0, support_prices)
        self.assertNotIn(47.0, resistance_prices)
        self.assertIn(53.0, resistance_prices)
        self.assertIn(52.0, resistance_prices)
        self.assertIn(47.0, support_prices)
        self.assertTrue(all(level.price < 50 for level in levels.supports))
        self.assertTrue(all(level.price > 50 for level in levels.resistances))


if __name__ == "__main__":
    unittest.main()
