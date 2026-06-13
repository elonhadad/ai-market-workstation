from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_market_workstation.models import ProviderCapability, Quote  # noqa: E402
from ai_market_workstation.providers.interfaces import (  # noqa: E402
    NewsProvider,
    PortfolioProvider,
    QuoteProvider,
)
from ai_market_workstation.providers.mock import (  # noqa: E402
    MockNewsProvider,
    MockPortfolioProvider,
    MockQuoteProvider,
)


class ProviderInterfaceTests(unittest.TestCase):
    def test_mock_quote_provider_matches_protocol(self) -> None:
        provider = MockQuoteProvider()
        self.assertIsInstance(provider, QuoteProvider)
        result = provider.get_quote("INTC")
        self.assertEqual(result.capability, ProviderCapability.QUOTE)
        self.assertIsInstance(result.data, Quote)

    def test_mock_news_provider_matches_protocol(self) -> None:
        self.assertIsInstance(MockNewsProvider(), NewsProvider)

    def test_mock_portfolio_provider_matches_protocol(self) -> None:
        self.assertIsInstance(MockPortfolioProvider(), PortfolioProvider)


if __name__ == "__main__":
    unittest.main()
