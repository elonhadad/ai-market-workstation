from __future__ import annotations

from collections import Counter
import sys
import unittest
from dataclasses import replace
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_market_workstation.analysis import build_configured_router, build_mock_router  # noqa: E402
from ai_market_workstation.market_session import EASTERN  # noqa: E402
from ai_market_workstation.models import (  # noqa: E402
    AnalysisMode,
    Candle,
    CostTier,
    Freshness,
    NewsItem,
    PortfolioAnalysisRequest,
    PortfolioQuestionKind,
    Position,
    ProviderCapability,
    ProviderResult,
    Quote,
)
from ai_market_workstation.portfolio import analyze_portfolio_with_router  # noqa: E402
from ai_market_workstation.router import DataRouter, RouterMetrics  # noqa: E402


class CountingQuoteProvider:
    name = "counting_quote"

    def __init__(self) -> None:
        self.calls: Counter[str] = Counter()

    def get_quote(self, symbol: str) -> ProviderResult[Quote]:
        upper = symbol.upper()
        self.calls[upper] += 1
        return ProviderResult(
            provider=self.name,
            capability=ProviderCapability.QUOTE,
            data=Quote(upper, 100.0, "2026-06-23T14:00:00Z", volume=1000),
            timestamp="2026-06-23T14:00:00Z",
            freshness=Freshness.DELAYED,
            latency_ms=1,
            cost_tier=CostTier.CACHE,
            cached=False,
        )


class CountingNewsProvider:
    name = "counting_news"

    def __init__(self) -> None:
        self.calls: Counter[str] = Counter()

    def get_news(self, symbol: str) -> ProviderResult[list[NewsItem]]:
        upper = symbol.upper()
        self.calls[upper] += 1
        return ProviderResult(
            provider=self.name,
            capability=ProviderCapability.NEWS,
            data=[],
            timestamp="2026-06-23T14:00:00Z",
            freshness=Freshness.RECENT_CACHE,
            latency_ms=1,
            cost_tier=CostTier.CACHE,
            cached=False,
        )


class CountingCandleProvider:
    def __init__(self, name: str = "counting_candles", *, available: bool = True) -> None:
        self.name = name
        self.available = available
        self.calls: Counter[tuple[str, str, str, bool]] = Counter()

    def get_candles(
        self,
        symbol: str,
        timeframe: str,
        extended_hours: bool = True,
        duration: str = "1 D",
    ) -> ProviderResult[list[Candle]]:
        upper = symbol.upper()
        self.calls[(upper, timeframe, duration, extended_hours)] += 1
        if not self.available:
            return ProviderResult(
                provider=self.name,
                capability=ProviderCapability.CANDLES,
                data=None,
                timestamp="2026-06-23T14:00:00Z",
                freshness=Freshness.UNAVAILABLE,
                latency_ms=1,
                cost_tier=CostTier.CACHE,
                cached=False,
                errors=(f"{self.name} unavailable for {upper}",),
                reliability_score=0,
            )
        candles = [
            Candle(upper, timeframe, "2026-06-23T13:50:00Z", 99.0, 101.0, 98.5, 100.0, 1000, extended_hours),
            Candle(upper, timeframe, "2026-06-23T13:55:00Z", 100.0, 102.0, 99.5, 101.0, 1200, extended_hours),
            Candle(upper, timeframe, "2026-06-23T14:00:00Z", 101.0, 103.0, 100.5, 102.0, 1400, extended_hours),
        ]
        return ProviderResult(
            provider=self.name,
            capability=ProviderCapability.CANDLES,
            data=candles,
            timestamp=candles[-1].timestamp,
            freshness=Freshness.HISTORICAL_ONLY,
            latency_ms=1,
            cost_tier=CostTier.CACHE,
            cached=False,
        )


class CountingPortfolioProvider:
    name = "counting_portfolio"

    def __init__(self, symbols: tuple[str, ...] = ("INTC",)) -> None:
        self.positions_calls = 0
        self.position_calls: Counter[str] = Counter()
        self.positions = tuple(
            Position(
                symbol=symbol,
                quantity=10,
                average_cost=90.0,
                market_value=1000.0,
                unrealized_pnl=100.0,
                unrealized_pnl_pct=10.0,
                snapshot_time="2026-06-23T14:00:00Z",
                concentration_pct=5.0,
                correlation_cluster=None,
            )
            for symbol in symbols
        )

    def get_positions(self) -> ProviderResult[list[Position]]:
        self.positions_calls += 1
        return ProviderResult(
            provider=self.name,
            capability=ProviderCapability.PORTFOLIO,
            data=list(self.positions),
            timestamp="2026-06-23T14:00:00Z",
            freshness=Freshness.DELAYED,
            latency_ms=1,
            cost_tier=CostTier.CACHE,
            cached=False,
        )

    def get_position(self, symbol: str) -> ProviderResult[Position]:
        upper = symbol.upper()
        self.position_calls[upper] += 1
        position = next((item for item in self.positions if item.symbol == upper), None)
        return ProviderResult(
            provider=self.name,
            capability=ProviderCapability.POSITION,
            data=position,
            timestamp="2026-06-23T14:00:00Z",
            freshness=Freshness.DELAYED,
            latency_ms=1,
            cost_tier=CostTier.CACHE,
            cached=False,
        )


class RouterActionCacheTests(unittest.TestCase):
    def test_action_cache_collapses_duplicate_candle_calls_within_one_action(self) -> None:
        candle_provider = CountingCandleProvider()
        router = DataRouter(
            quote_providers=(),
            news_providers=(),
            portfolio_provider=CountingPortfolioProvider(),
            candle_providers=(candle_provider,),
            metrics=RouterMetrics(enabled=True),
        )

        with router.action_cache():
            first = router.get_candles("spy", "5 mins", extended_hours=True, duration="1 D")
            second = router.get_candles("SPY", "5 mins", extended_hours=True, duration="1 D")

        self.assertIs(first, second)
        self.assertEqual(candle_provider.calls[("SPY", "5 mins", "1 D", True)], 1)
        self.assertEqual(router.metrics.call_count(), 1)
        self.assertEqual(router.metrics.by_capability(), {"candles": 1})

        with router.action_cache():
            third = router.get_candles("SPY", "5 mins", extended_hours=True, duration="1 D")

        self.assertIsNot(first, third)
        self.assertEqual(candle_provider.calls[("SPY", "5 mins", "1 D", True)], 2)
        self.assertEqual(router.metrics.call_count(), 2)

    def test_action_cache_covers_quote_news_positions_and_position_lookup(self) -> None:
        quote_provider = CountingQuoteProvider()
        news_provider = CountingNewsProvider()
        portfolio_provider = CountingPortfolioProvider(("INTC",))
        router = DataRouter(
            quote_providers=(quote_provider,),
            news_providers=(news_provider,),
            portfolio_provider=portfolio_provider,
            candle_providers=(),
            metrics=RouterMetrics(enabled=True),
        )

        with router.action_cache():
            first_quote = router.get_quote("intc")
            second_quote = router.get_quote("INTC")
            first_news = router.get_news("intc")
            second_news = router.get_news("INTC")
            first_positions = router.get_positions()
            second_positions = router.get_positions()
            first_position = router.get_position("intc")
            second_position = router.get_position("INTC")

        self.assertIs(first_quote, second_quote)
        self.assertIs(first_news, second_news)
        self.assertIs(first_positions, second_positions)
        self.assertIs(first_position, second_position)
        self.assertEqual(first_position.data.symbol, "INTC")
        self.assertEqual(quote_provider.calls["INTC"], 1)
        self.assertEqual(news_provider.calls["INTC"], 1)
        self.assertEqual(portfolio_provider.positions_calls, 1)
        self.assertEqual(portfolio_provider.position_calls, Counter())
        self.assertEqual(
            router.metrics.by_capability(),
            {"quote": 1, "news": 1, "portfolio": 1},
        )

    def test_action_cache_does_not_leak_provider_errors_between_actions(self) -> None:
        candle_provider = CountingCandleProvider(available=False)
        router = DataRouter(
            quote_providers=(),
            news_providers=(),
            portfolio_provider=CountingPortfolioProvider(),
            candle_providers=(candle_provider,),
            metrics=RouterMetrics(enabled=True),
        )

        with router.action_cache():
            first = router.get_candles("DRAM", "5 mins", extended_hours=True, duration="1 D")
            second = router.get_candles("DRAM", "5 mins", extended_hours=True, duration="1 D")

        self.assertIs(first, second)
        self.assertFalse(first.available)
        self.assertIn("unavailable", first.errors[0])
        self.assertEqual(candle_provider.calls[("DRAM", "5 mins", "1 D", True)], 1)

        with router.action_cache():
            third = router.get_candles("DRAM", "5 mins", extended_hours=True, duration="1 D")

        self.assertIsNot(first, third)
        self.assertFalse(third.available)
        self.assertEqual(candle_provider.calls[("DRAM", "5 mins", "1 D", True)], 2)

    def test_action_cache_preserves_fallback_result_within_one_action(self) -> None:
        primary = CountingCandleProvider("primary_ibkr", available=False)
        fallback = CountingCandleProvider("fallback_yahoo", available=True)
        router = DataRouter(
            quote_providers=(),
            news_providers=(),
            portfolio_provider=CountingPortfolioProvider(),
            candle_providers=(primary, fallback),
            metrics=RouterMetrics(enabled=True),
        )

        with router.action_cache():
            first = router.get_candles("DRAM", "5 mins", extended_hours=True, duration="1 D")
            second = router.get_candles("DRAM", "5 mins", extended_hours=True, duration="1 D")

        self.assertIs(first, second)
        self.assertTrue(first.available)
        self.assertEqual(first.provider, "fallback_yahoo")
        self.assertEqual(first.fallback_chain, ("primary_ibkr", "fallback_yahoo"))
        self.assertTrue(first.is_fallback)
        self.assertEqual(primary.calls[("DRAM", "5 mins", "1 D", True)], 1)
        self.assertEqual(fallback.calls[("DRAM", "5 mins", "1 D", True)], 1)

        with router.action_cache():
            router.get_candles("DRAM", "5 mins", extended_hours=True, duration="1 D")

        self.assertEqual(primary.calls[("DRAM", "5 mins", "1 D", True)], 2)
        self.assertEqual(fallback.calls[("DRAM", "5 mins", "1 D", True)], 2)

    def test_portfolio_analysis_collapses_duplicate_default_sector_candles(self) -> None:
        candle_provider = CountingCandleProvider()
        portfolio_provider = CountingPortfolioProvider(("RGTI", "QBTS"))
        router = DataRouter(
            quote_providers=(CountingQuoteProvider(),),
            news_providers=(CountingNewsProvider(),),
            portfolio_provider=portfolio_provider,
            candle_providers=(candle_provider,),
            metrics=RouterMetrics(enabled=True),
        )

        analyze_portfolio_with_router(
            PortfolioAnalysisRequest(
                kind=PortfolioQuestionKind.BRIEFING,
                mode=AnalysisMode.DEEP,
            ),
            router,
        )

        self.assertEqual(candle_provider.calls[("SPY", "5 mins", "1 D", True)], 1)
        self.assertEqual(candle_provider.calls[("QQQ", "5 mins", "1 D", True)], 1)
        self.assertEqual(candle_provider.calls[("RGTI", "5 mins", "1 D", True)], 1)
        self.assertEqual(candle_provider.calls[("QBTS", "5 mins", "1 D", True)], 1)
        self.assertEqual(portfolio_provider.positions_calls, 1)
        self.assertEqual(portfolio_provider.position_calls, Counter())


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
