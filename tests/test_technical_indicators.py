"""Tests for technical indicators."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_market_workstation.technical.indicators import (
    atr,
    compute_indicators,
    ema,
    relative_volume,
    rsi,
    sma,
    volatility_state,
    vwap,
)
from tests.fixtures import STRONG_DOWNTREND_30, STRONG_UPTREND_30, _c


class SMATests(unittest.TestCase):
    def test_sma_basic(self):
        closes = [10.0, 11.0, 12.0, 13.0, 14.0]
        self.assertAlmostEqual(sma(closes, 5), 12.0)

    def test_sma_insufficient_data(self):
        self.assertIsNone(sma([10.0, 11.0], 5))

    def test_sma_uses_last_n(self):
        closes = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]
        self.assertAlmostEqual(sma(closes, 3), 5.0)  # (4+5+6)/3


class EMATests(unittest.TestCase):
    def test_ema_basic(self):
        closes = [10.0] * 10 + [15.0]
        result = ema(closes, 10)
        self.assertIsNotNone(result)
        self.assertGreater(result, 10.0)
        self.assertLess(result, 15.0)

    def test_ema_insufficient_data(self):
        self.assertIsNone(ema([10.0, 11.0], 5))


class RSITests(unittest.TestCase):
    def test_rsi_overbought_in_uptrend(self):
        closes = [c.close for c in STRONG_UPTREND_30]
        result = rsi(closes, 14)
        self.assertIsNotNone(result)
        self.assertGreater(result, 60)

    def test_rsi_oversold_in_downtrend(self):
        closes = [c.close for c in STRONG_DOWNTREND_30]
        result = rsi(closes, 14)
        self.assertIsNotNone(result)
        self.assertLess(result, 40)

    def test_rsi_insufficient_data(self):
        self.assertIsNone(rsi([50.0] * 10, 14))

    def test_rsi_all_gains(self):
        closes = list(range(1, 20))
        result = rsi([float(x) for x in closes], 14)
        self.assertEqual(result, 100.0)


class ATRTests(unittest.TestCase):
    def test_atr_basic(self):
        candles = STRONG_UPTREND_30
        result = atr(candles, 14)
        self.assertIsNotNone(result)
        self.assertGreater(result, 0)

    def test_atr_insufficient_data(self):
        candles = [_c(50, 51, 49, 50)] * 5
        self.assertIsNone(atr(candles, 14))


class VWAPTests(unittest.TestCase):
    def test_vwap_basic(self):
        candles = [
            _c(10, 12, 9, 11, 100),
            _c(11, 13, 10, 12, 200),
        ]
        result = vwap(candles)
        self.assertIsNotNone(result)
        # Typical prices: (12+9+11)/3=10.67, (13+10+12)/3=11.67
        # VWAP = (10.67*100 + 11.67*200) / 300 = (1067+2334)/300 = 11.34
        self.assertAlmostEqual(result, 11.336, places=2)

    def test_vwap_no_volume(self):
        candles = [_c(10, 12, 9, 11, 0)]
        self.assertIsNone(vwap(candles))


class RelativeVolumeTests(unittest.TestCase):
    def test_rvol_high(self):
        candles = [_c(50, 51, 49, 50, 100)] * 19 + [_c(50, 51, 49, 50, 500)]
        result = relative_volume(candles)
        self.assertIsNotNone(result)
        self.assertAlmostEqual(result, 5.0)

    def test_rvol_insufficient_data(self):
        self.assertIsNone(relative_volume([_c(50, 51, 49, 50, 100)]))


class VolatilityStateTests(unittest.TestCase):
    def test_expanding(self):
        # Create candles with increasing ranges
        candles = []
        for i in range(30):
            spread = 0.5 + i * 0.1
            candles.append(_c(50, 50 + spread, 50 - spread, 50, 1000))
        result = volatility_state(candles, 14)
        self.assertEqual(result, "expanding")

    def test_contracting(self):
        # Create candles with decreasing ranges
        candles = []
        for i in range(30):
            spread = 3.0 - i * 0.08
            candles.append(_c(50, 50 + spread, 50 - spread, 50, 1000))
        result = volatility_state(candles, 14)
        self.assertEqual(result, "contracting")


class ComputeIndicatorsTests(unittest.TestCase):
    def test_full_set_with_30_candles(self):
        result = compute_indicators(STRONG_UPTREND_30)
        self.assertIsNotNone(result.sma_20)
        self.assertIsNotNone(result.ema_9)
        self.assertIsNotNone(result.ema_21)
        self.assertIsNotNone(result.rsi_14)
        self.assertIsNotNone(result.atr_14)
        self.assertIsNotNone(result.vwap)
        self.assertIsNotNone(result.relative_volume)
        self.assertIsNone(result.sma_50)  # Only 30 candles
        self.assertIsNone(result.sma_200)

    def test_empty_candles(self):
        result = compute_indicators([])
        self.assertIsNone(result.sma_20)
        self.assertIsNone(result.rsi_14)


if __name__ == "__main__":
    unittest.main()
