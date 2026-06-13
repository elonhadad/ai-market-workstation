from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_market_workstation.config import FinnhubConfig, YahooConfig  # noqa: E402
from ai_market_workstation.models import CostTier, Freshness  # noqa: E402
from ai_market_workstation.providers.finnhub import FinnhubNewsProvider  # noqa: E402
from ai_market_workstation.providers.mock import MockPortfolioProvider, MockQuoteProvider  # noqa: E402
from ai_market_workstation.providers.yahoo import YahooFallbackProvider  # noqa: E402
from ai_market_workstation.router import DataRouter  # noqa: E402


def yahoo_payload() -> dict:
    return {
        "chart": {
            "result": [
                {
                    "meta": {"regularMarketPrice": 65.10, "regularMarketTime": 1_778_600_000},
                    "timestamp": [1_778_599_700, 1_778_600_000],
                    "indicators": {
                        "quote": [
                            {
                                "open": [64.80, 65.00],
                                "high": [65.20, 65.30],
                                "low": [64.50, 64.90],
                                "close": [65.00, 65.10],
                                "volume": [1000, 1200],
                            }
                        ]
                    },
                }
            ],
            "error": None,
        }
    }


class Phase3ProviderTests(unittest.TestCase):
    def test_finnhub_company_news_maps_to_news_items(self) -> None:
        with patch.dict("os.environ", {"MARKET_WORKSTATION_TEST_NEWS_KEY": "fixture"}):
            provider = FinnhubNewsProvider(
                FinnhubConfig(api_key_env="MARKET_WORKSTATION_TEST_NEWS_KEY"),
                fetcher=lambda url, timeout: [
                    {"headline": "INTC announces update", "source": "Finnhub", "datetime": 1_778_600_000}
                ],
            )
            result = provider.get_news("INTC")
        self.assertTrue(result.available)
        self.assertEqual(result.freshness, Freshness.DELAYED)
        self.assertEqual(result.data[0].classification, "company_specific")

    def test_finnhub_missing_key_is_unavailable_without_crashing(self) -> None:
        result = FinnhubNewsProvider(FinnhubConfig(api_key=None, api_key_env="MISSING_TEST_KEY")).get_news("INTC")
        self.assertFalse(result.available)
        self.assertIn("FINNHUB_API_KEY", result.errors[0])

    def test_yahoo_quote_and_candles_are_labeled_fallback(self) -> None:
        provider = YahooFallbackProvider(YahooConfig(), fetcher=lambda url, timeout: yahoo_payload())
        quote = provider.get_quote("PYPL")
        candles = provider.get_candles("PYPL", "5 mins")
        self.assertTrue(quote.available)
        self.assertTrue(quote.is_fallback)
        self.assertEqual(quote.cost_tier, CostTier.FREE_UNOFFICIAL)
        self.assertTrue(candles.available)
        self.assertTrue(candles.is_fallback)
        self.assertTrue(candles.data[0].extended_hours)

    def test_router_falls_back_to_yahoo_provider(self) -> None:
        yahoo = YahooFallbackProvider(YahooConfig(), fetcher=lambda url, timeout: yahoo_payload())
        router = DataRouter(
            quote_providers=[MockQuoteProvider(available=False), yahoo],
            news_providers=[FinnhubNewsProvider(FinnhubConfig(api_key=None, api_key_env="MISSING_TEST_KEY"))],
            portfolio_provider=MockPortfolioProvider(),
            candle_providers=[yahoo],
        )
        quote = router.get_quote("PYPL")
        candles = router.get_candles("PYPL", "5 mins")
        status = router.get_data_status(quote, router.get_news("PYPL"), candles)
        self.assertEqual(quote.provider, "yahoo_fallback")
        self.assertTrue(quote.is_fallback)
        self.assertTrue(status.candle_extended_hours_available)
        self.assertFalse(status.quote_extended_hours_available)


if __name__ == "__main__":
    unittest.main()
