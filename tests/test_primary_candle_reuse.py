"""Regression tests for primary candle window reuse in symbol analysis.

The audit in docs/PROVIDER_LATENCY_AUDIT.md showed the
(symbol, "5 mins", "1 D", extended_hours=True) candle window was being
fetched 3x per DEEP analysis. The fix reuses the multi-timeframe loop's
5m result for data_status, technical analysis, and extended-hours
analysis. These tests pin that contract so the duplicate cannot return
silently.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_market_workstation.analysis import analyze_with_router, build_mock_router  # noqa: E402
from ai_market_workstation.models import AnalysisMode, AnalysisRequest, ProviderCapability  # noqa: E402
from ai_market_workstation.router import RouterMetrics  # noqa: E402


def _candle_calls_for(metrics: RouterMetrics, symbol: str, timeframe: str) -> int:
    return sum(
        1
        for record in metrics.records
        if record.capability is ProviderCapability.CANDLES
        and record.symbol == symbol
        and record.timeframe == timeframe
    )


class PrimaryCandleReuseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.router = build_mock_router()
        self.router.metrics = RouterMetrics(enabled=True)

    def test_deep_mode_fetches_primary_5m_window_once(self) -> None:
        analyze_with_router(AnalysisRequest("INTC", AnalysisMode.DEEP), self.router)

        intc_5m_calls = _candle_calls_for(self.router.metrics, "INTC", "5 mins")
        # The analyzed symbol's primary 5-min window should be fetched
        # exactly once for data_status + multi-timeframe + technical
        # analysis to all share. Sector context still calls into _symbol_move
        # for INTC's peers and sector members, but those use different
        # symbols, not the analyzed symbol. INTC overlaps both peer and
        # sector lists in its taxonomy, which adds at most one peer-side
        # call for INTC itself.
        self.assertLessEqual(
            intc_5m_calls,
            2,
            f"Expected at most 2 INTC 5m candle calls (1 primary + at most 1 peer-side), got {intc_5m_calls}",
        )
        self.assertGreaterEqual(intc_5m_calls, 1)

    def test_fast_mode_fetches_primary_5m_window_once(self) -> None:
        analyze_with_router(AnalysisRequest("PYPL", AnalysisMode.FAST), self.router)

        pypl_5m_calls = _candle_calls_for(self.router.metrics, "PYPL", "5 mins")
        self.assertLessEqual(
            pypl_5m_calls,
            2,
            f"Expected at most 2 PYPL 5m candle calls (1 primary + at most 1 peer-side), got {pypl_5m_calls}",
        )
        self.assertGreaterEqual(pypl_5m_calls, 1)

    def test_other_timeframes_remain_single_fetches(self) -> None:
        analyze_with_router(AnalysisRequest("INTC", AnalysisMode.DEEP), self.router)

        # Higher timeframes are only requested by the multi-timeframe loop
        # for the analyzed symbol; nothing else fetches them.
        self.assertEqual(_candle_calls_for(self.router.metrics, "INTC", "15 mins"), 1)
        self.assertEqual(_candle_calls_for(self.router.metrics, "INTC", "1 hour"), 1)
        self.assertEqual(_candle_calls_for(self.router.metrics, "INTC", "1 day"), 1)


class AnalysisStillProducesValidOutputTests(unittest.TestCase):
    def test_deep_analysis_produces_levels_and_sections(self) -> None:
        router = build_mock_router()
        result = analyze_with_router(AnalysisRequest("INTC", AnalysisMode.DEEP), router)

        # Levels still derive from real candle data after the reuse fix.
        self.assertIsNotNone(result.technical)
        self.assertIsNotNone(result.technical.support)
        self.assertIsNotNone(result.technical.resistance)
        self.assertIn("Key levels", result.sections)
        self.assertIn("Scenarios", result.sections)
        self.assertNotIn("Technical levels unavailable", result.sections["Key levels"])

        # data_status candle stream and the technical summary agree on the
        # latest close — proving they came from the same 5m fetch.
        ds_candles = result.data_status.candles
        self.assertIsNotNone(ds_candles)
        self.assertIsNotNone(ds_candles.data)
        self.assertEqual(ds_candles.data[-1].close, result.technical.latest_close)
        self.assertIsNotNone(result.technical_analysis)
        self.assertEqual(ds_candles.data[-1].close, result.technical_analysis.latest_close)


if __name__ == "__main__":
    unittest.main()
