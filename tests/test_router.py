from __future__ import annotations

import sys
import unittest
from dataclasses import replace
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_market_workstation.analysis import build_configured_router, build_mock_router  # noqa: E402
from ai_market_workstation.market_session import EASTERN  # noqa: E402
from ai_market_workstation.models import Candle, CostTier, Freshness, NewsItem, ProviderCapability, ProviderResult, Quote  # noqa: E402


class RouterTests(unittest.TestCase):
    def test_uses_primary_mock_provider_when_available(self) -> None:
        router = build_mock_router(degraded=False)
        result = router.get_quote("INTC")
        self.assertEqual(result.provider, "mock_ibkr")
        self.assertEqual(result.fallback_chain, ("mock_ibkr",))
        self.assertFalse(result.is_fallback)

    def test_falls_back_when_primary_unavailable(self) -> None:
        router = build_mock_router(degraded=True)
        result = router.get_quote("MU")
        self.assertEqual(result.provider, "mock_yahoo_fallback")
        self.assertEqual(result.fallback_chain, ("mock_ibkr", "mock_yahoo_fallback"))
        self.assertTrue(result.is_fallback)
        self.assertEqual(result.freshness, Freshness.DELAYED)

    def test_non_held_symbol_does_not_fail_position_lookup(self) -> None:
        router = build_mock_router()
        result = router.get_position("PYPL")
        self.assertIsNone(result.data)
        self.assertTrue(result.available)

    def test_configured_degraded_router_does_not_use_mock_portfolio(self) -> None:
        router = build_configured_router(degraded=True)
        result = router.get_position("INTC")

        self.assertEqual(result.provider, "portfolio_unavailable")
        self.assertIsNone(result.data)
        self.assertFalse(result.available)
        self.assertNotEqual(result.provider, "mock_portfolio")

    def test_data_status_flags_stale_active_session_candles(self) -> None:
        router = build_mock_router()
        quote = ProviderResult(
            provider="ibkr",
            capability=ProviderCapability.QUOTE,
            data=Quote("MNTS", 13.75, "2026-06-12T12:15:00+00:00", volume=1000),
            timestamp="2026-06-12T12:15:00+00:00",
            freshness=Freshness.DELAYED,
            latency_ms=1,
            cost_tier=CostTier.PREMIUM_LOCAL,
            cached=False,
        )
        news = ProviderResult(
            provider="finnhub",
            capability=ProviderCapability.NEWS,
            data=[],
            timestamp="2026-06-12T12:00:00+00:00",
            freshness=Freshness.DELAYED,
            latency_ms=1,
            cost_tier=CostTier.METERED,
            cached=False,
        )
        candles = ProviderResult(
            provider="ibkr",
            capability=ProviderCapability.CANDLES,
            data=[
                Candle("MNTS", "5 mins", "2026-06-12T07:50:00-04:00", 15.2, 15.3, 15.1, 15.15, 1000, True)
            ],
            timestamp="2026-06-12T07:50:00-04:00",
            freshness=Freshness.HISTORICAL_ONLY,
            latency_ms=1,
            cost_tier=CostTier.PREMIUM_LOCAL,
            cached=False,
        )

        status = router.get_data_status(
            quote,
            news,
            candles,
            now=datetime(2026, 6, 12, 8, 15, tzinfo=EASTERN),
        )

        self.assertIn(
            "Latest candle is 25 minutes old during premarket; active-session data may be stale.",
            status.limitations,
        )

    def test_data_status_does_not_emit_active_session_warning_on_weekend(self) -> None:
        router = build_mock_router()
        quote = ProviderResult(
            provider="ibkr",
            capability=ProviderCapability.QUOTE,
            data=Quote("DRAM", 63.25, "2026-06-12T19:55:00+00:00", volume=1000),
            timestamp="2026-06-12T19:55:00+00:00",
            freshness=Freshness.DELAYED,
            latency_ms=1,
            cost_tier=CostTier.PREMIUM_LOCAL,
            cached=False,
        )
        news = ProviderResult(
            provider="finnhub",
            capability=ProviderCapability.NEWS,
            data=[],
            timestamp="2026-06-12T19:00:00+00:00",
            freshness=Freshness.DELAYED,
            latency_ms=1,
            cost_tier=CostTier.METERED,
            cached=False,
        )
        candles = ProviderResult(
            provider="ibkr",
            capability=ProviderCapability.CANDLES,
            data=[
                Candle("DRAM", "5 mins", "2026-06-12T15:55:00-04:00", 63.2, 63.4, 63.0, 63.25, 1000, False)
            ],
            timestamp="2026-06-12T15:55:00-04:00",
            freshness=Freshness.HISTORICAL_ONLY,
            latency_ms=1,
            cost_tier=CostTier.PREMIUM_LOCAL,
            cached=False,
        )

        status = router.get_data_status(
            quote,
            news,
            candles,
            now=datetime(2026, 6, 13, 13, 15, tzinfo=EASTERN),
        )

        limitations = " ".join(status.limitations)
        self.assertNotIn("during regular", limitations)
        self.assertNotIn("active-session data may be stale", limitations)

    def test_volume_reliability_uses_current_candle_volume_not_quote_volume(self) -> None:
        router = build_mock_router()
        original_quote = router.get_quote("INTC")
        quote = replace(
            original_quote,
            data=replace(original_quote.data, volume=None),
        )
        candles = ProviderResult(
            provider="ibkr",
            capability=ProviderCapability.CANDLES,
            data=[
                Candle("INTC", "5 mins", "2026-06-12T09:50:00-04:00", 100, 101, 99, 100, 900, True),
                Candle("INTC", "5 mins", "2026-06-12T09:55:00-04:00", 100, 102, 100, 101, 1200, True),
            ],
            timestamp="2026-06-12T10:00:00-04:00",
            freshness=Freshness.HISTORICAL_ONLY,
            latency_ms=1,
            cost_tier=CostTier.PREMIUM_LOCAL,
            cached=False,
        )

        status = router.get_data_status(
            quote,
            router.get_news("INTC"),
            candles,
            now=datetime(2026, 6, 12, 10, 0, tzinfo=EASTERN),
        )

        self.assertTrue(status.volume_reliable)
        self.assertNotIn("Volume confirmation is incomplete.", status.limitations)

    def test_volume_reliability_fails_closed_when_latest_candle_volume_is_missing(self) -> None:
        router = build_mock_router()
        candles = ProviderResult(
            provider="ibkr",
            capability=ProviderCapability.CANDLES,
            data=[
                Candle("INTC", "5 mins", "2026-06-12T09:50:00-04:00", 100, 101, 99, 100, 900, True),
                Candle("INTC", "5 mins", "2026-06-12T09:55:00-04:00", 100, 102, 100, 101, 0, True),
            ],
            timestamp="2026-06-12T09:55:00-04:00",
            freshness=Freshness.HISTORICAL_ONLY,
            latency_ms=1,
            cost_tier=CostTier.PREMIUM_LOCAL,
            cached=False,
        )

        status = router.get_data_status(
            router.get_quote("INTC"),
            router.get_news("INTC"),
            candles,
            now=datetime(2026, 6, 12, 10, 0, tzinfo=EASTERN),
        )

        self.assertFalse(status.volume_reliable)
        self.assertIn("Volume confirmation is incomplete.", status.limitations)

    def test_volume_reliability_fails_closed_for_stale_candles(self) -> None:
        router = build_mock_router()
        candles = ProviderResult(
            provider="ibkr",
            capability=ProviderCapability.CANDLES,
            data=[
                Candle("INTC", "5 mins", "2026-06-12T08:50:00-04:00", 100, 101, 99, 100, 900, True),
                Candle("INTC", "5 mins", "2026-06-12T09:00:00-04:00", 100, 102, 100, 101, 1200, True),
            ],
            timestamp="2026-06-12T10:00:00-04:00",
            freshness=Freshness.HISTORICAL_ONLY,
            latency_ms=1,
            cost_tier=CostTier.PREMIUM_LOCAL,
            cached=False,
        )

        status = router.get_data_status(
            router.get_quote("INTC"),
            router.get_news("INTC"),
            candles,
            now=datetime(2026, 6, 12, 10, 0, tzinfo=EASTERN),
        )

        self.assertIs(status.candles.freshness, Freshness.STALE_CACHE)
        self.assertFalse(status.volume_reliable)


if __name__ == "__main__":
    unittest.main()
