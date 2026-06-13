"""Tests for confirmation quality scoring."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_market_workstation.technical.confirmation import compute_confirmation
from ai_market_workstation.technical.models import (
    ConfirmationQuality,
    PatternSignal,
    TimeframeAlignment,
)


def _signal(
    name: str = "test_pattern",
    direction: str = "bullish",
    strength: int = 60,
    volume_confirmed: bool = True,
    candle_count: int = 2,
    category: str = "reversal",
) -> PatternSignal:
    return PatternSignal(
        name=name,
        category=category,
        direction=direction,
        strength=strength,
        candle_count=candle_count,
        volume_confirmed=volume_confirmed,
        timeframe="5m",
        explanation="Test signal",
        failure_condition="Price reverses",
    )


def _alignment(
    status: str = "aligned",
    higher_tf_trend: str = "up",
    lower_tf_trend: str = "up",
) -> TimeframeAlignment:
    return TimeframeAlignment(
        status=status,
        dominant_timeframe="daily",
        higher_tf_trend=higher_tf_trend,
        lower_tf_trend=lower_tf_trend,
        contradiction_description=None if status != "contradictory" else "HTF up, intraday down",
    )


class BasicScoringTests(unittest.TestCase):
    def test_no_patterns_baseline(self):
        result = compute_confirmation((), _alignment(), True)
        self.assertIsInstance(result, ConfirmationQuality)
        self.assertGreaterEqual(result.score, 0)
        self.assertLessEqual(result.score, 100)

    def test_score_bounded_0_100(self):
        # Even with many penalties, score shouldn't go below 0
        patterns = (_signal(volume_confirmed=False, candle_count=1),)
        result = compute_confirmation(
            patterns,
            _alignment(status="contradictory"),
            False,
        )
        self.assertGreaterEqual(result.score, 0)
        self.assertLessEqual(result.score, 100)


class AlignmentEffectTests(unittest.TestCase):
    def test_aligned_boost(self):
        patterns = (_signal(),)
        aligned = compute_confirmation(patterns, _alignment(status="aligned"), True)
        mixed = compute_confirmation(patterns, _alignment(status="mixed"), True)
        self.assertGreater(aligned.score, mixed.score)

    def test_contradictory_penalty(self):
        patterns = (_signal(),)
        aligned = compute_confirmation(patterns, _alignment(status="aligned"), True)
        contradictory = compute_confirmation(
            patterns,
            _alignment(status="contradictory"),
            True,
        )
        self.assertGreater(aligned.score, contradictory.score)

    def test_contradiction_in_penalties(self):
        patterns = (_signal(),)
        result = compute_confirmation(
            patterns,
            _alignment(status="contradictory"),
            True,
        )
        self.assertTrue(any("contradiction" in p.lower() for p in result.penalties))


class VolumeEffectTests(unittest.TestCase):
    def test_volume_confirmed_boost(self):
        with_vol = (_signal(volume_confirmed=True),)
        without_vol = (_signal(volume_confirmed=False),)
        result_with = compute_confirmation(with_vol, _alignment(), True)
        result_without = compute_confirmation(without_vol, _alignment(), True)
        self.assertGreater(result_with.score, result_without.score)

    def test_no_volume_data_penalty(self):
        patterns = (_signal(),)
        with_data = compute_confirmation(patterns, _alignment(), True)
        without_data = compute_confirmation(patterns, _alignment(), False)
        self.assertGreater(with_data.score, without_data.score)

    def test_low_volume_reversal_penalty(self):
        patterns = (_signal(category="reversal", volume_confirmed=False),)
        result = compute_confirmation(patterns, _alignment(), True)
        self.assertTrue(any("vol" in p.lower() for p in result.penalties))


class SingleCandleTests(unittest.TestCase):
    def test_single_candle_penalty(self):
        multi = (_signal(candle_count=2),)
        single = (_signal(candle_count=1),)
        result_multi = compute_confirmation(multi, _alignment(), True)
        result_single = compute_confirmation(single, _alignment(), True)
        self.assertGreater(result_multi.score, result_single.score)


class MultipleSignalTests(unittest.TestCase):
    def test_agreeing_signals_boost(self):
        one = (_signal(direction="bullish"),)
        two = (
            _signal(name="sig1", direction="bullish"),
            _signal(name="sig2", direction="bullish"),
        )
        result_one = compute_confirmation(one, _alignment(), True)
        result_two = compute_confirmation(two, _alignment(), True)
        self.assertGreater(result_two.score, result_one.score)

    def test_conflicting_signals_penalty(self):
        agreeing = (
            _signal(name="sig1", direction="bullish"),
            _signal(name="sig2", direction="bullish"),
        )
        conflicting = (
            _signal(name="sig1", direction="bullish"),
            _signal(name="sig2", direction="bearish"),
        )
        result_agree = compute_confirmation(agreeing, _alignment(), True)
        result_conflict = compute_confirmation(conflicting, _alignment(), True)
        self.assertGreater(result_agree.score, result_conflict.score)


class OutputFieldTests(unittest.TestCase):
    def test_explanation_not_empty(self):
        result = compute_confirmation((_signal(),), _alignment(), True)
        self.assertTrue(result.explanation)

    def test_signal_count(self):
        patterns = (_signal(name="a"), _signal(name="b"))
        result = compute_confirmation(patterns, _alignment(), True)
        self.assertEqual(result.signal_count, 2)

    def test_confirmed_count(self):
        patterns = (
            _signal(name="a", volume_confirmed=True),
            _signal(name="b", volume_confirmed=False),
        )
        result = compute_confirmation(patterns, _alignment(), True)
        self.assertEqual(result.confirmed_count, 1)


if __name__ == "__main__":
    unittest.main()
