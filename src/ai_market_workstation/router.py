"""Data router skeleton with mock-provider fallback support."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from ai_market_workstation.models import (
    AccountSummary,
    Candle,
    DataStatus,
    NewsItem,
    Position,
    ProvenanceEntry,
    ProviderCapability,
    ProviderResult,
    Quote,
)
from ai_market_workstation.providers.interfaces import (
    AccountSummaryProvider,
    CandleProvider,
    HealthProvider,
    NewsProvider,
    PortfolioProvider,
    QuoteProvider,
)
from ai_market_workstation.market_session import (
    MarketSession,
    apply_age_aware_freshness,
    classify_et_time,
    parse_timestamp_to_eastern,
    to_eastern,
)

ACTIVE_CANDLE_STALE_AFTER = timedelta(minutes=10)


class DataRouter:
    """Single access point for market, news, and portfolio data."""

    def __init__(
        self,
        quote_providers: Sequence[QuoteProvider],
        news_providers: Sequence[NewsProvider],
        portfolio_provider: PortfolioProvider,
        candle_providers: Sequence[CandleProvider] | None = None,
        account_provider: AccountSummaryProvider | None = None,
        health_provider: HealthProvider | None = None,
    ) -> None:
        self.quote_providers = list(quote_providers)
        self.news_providers = list(news_providers)
        self.portfolio_provider = portfolio_provider
        self.candle_providers = list(candle_providers or [])
        self.account_provider = account_provider
        self.health_provider = health_provider

    def get_quote(self, symbol: str) -> ProviderResult[Quote]:
        return self._first_available(symbol, ProviderCapability.QUOTE, self.quote_providers)

    def get_news(self, symbol: str) -> ProviderResult[list[NewsItem]]:
        return self._first_available(symbol, ProviderCapability.NEWS, self.news_providers)

    def get_candles(
        self, symbol: str, timeframe: str, extended_hours: bool = True, duration: str = "1 D"
    ) -> ProviderResult[list[Candle]]:
        fallback_chain: list[str] = []
        last_result: ProviderResult[list[Candle]] | None = None
        for provider in self.candle_providers:
            fallback_chain.append(provider.name)
            result = provider.get_candles(symbol, timeframe, extended_hours=extended_hours, duration=duration)
            last_result = result
            if result.available:
                return ProviderResult(
                    provider=result.provider,
                    capability=result.capability,
                    data=result.data,
                    timestamp=result.timestamp,
                    freshness=result.freshness,
                    latency_ms=result.latency_ms,
                    cost_tier=result.cost_tier,
                    cached=result.cached,
                    fallback_chain=tuple(fallback_chain),
                    confidence_impact=result.confidence_impact,
                    reliability_score=result.reliability_score,
                    errors=result.errors,
                    is_fallback=result.is_fallback or len(fallback_chain) > 1,
                )
        if last_result is None:
            raise ValueError("No candle providers configured")
        return last_result

    def get_account_summary(self) -> ProviderResult[AccountSummary]:
        if self.account_provider is None:
            raise ValueError("No account summary provider configured")
        return self.account_provider.get_account_summary()

    def check_health(self):
        if self.health_provider is None:
            raise ValueError("No health provider configured")
        return self.health_provider.check_health()

    def get_positions(self) -> ProviderResult[list[Position]]:
        return self.portfolio_provider.get_positions()

    def get_position(self, symbol: str) -> ProviderResult[Position]:
        return self.portfolio_provider.get_position(symbol)

    def get_data_status(
        self,
        price: ProviderResult[Quote],
        news: ProviderResult[list[NewsItem]],
        candles: ProviderResult[list[Candle]] | None = None,
        now: datetime | None = None,
    ) -> DataStatus:
        price = apply_age_aware_freshness(price, now=now)
        news = apply_age_aware_freshness(news, now=now)
        candles = apply_age_aware_freshness(candles, now=now) if candles else None
        limitations: list[str] = []
        quote = price.data
        volume_reliable = bool(quote and quote.volume and not price.is_fallback)
        quote_extended_hours_available = bool(quote and quote.extended_hours_available)
        candle_extended_hours_available = bool(
            candles and candles.data and any(candle.extended_hours for candle in candles.data)
        )

        if price.is_fallback:
            limitations.append("Price data is from a fallback provider.")
        if price.freshness.value == "stale_cache":
            limitations.append("Price data is stale.")
        elif price.freshness.value == "recent_cache":
            limitations.append("Price data is a recent cache.")
        elif price.freshness.value == "delayed":
            limitations.append("Price data is delayed.")
        if price.cached:
            limitations.append("Price data is cached.")
        if not volume_reliable:
            limitations.append("Volume confirmation is incomplete.")
        if not quote_extended_hours_available:
            limitations.append("Quote snapshot does not include explicit extended-hours data.")
        if not candle_extended_hours_available:
            limitations.append("Extended-hours candles are unavailable.")
        if not news.available:
            limitations.append("Fresh news is unavailable.")
        elif news.freshness.value == "stale_cache":
            limitations.append("News is stale.")
        if candles and candles.is_fallback:
            limitations.append("Candles are from a fallback provider.")
        if candles and candles.cached:
            limitations.append("Candles are cached.")
        stale_candle_warning = active_candle_staleness_warning(candles.data if candles else None, now=now)
        if stale_candle_warning:
            limitations.append(stale_candle_warning)

        return DataStatus(
            price=price,
            news=news,
            candles=candles,
            volume_reliable=volume_reliable,
            quote_extended_hours_available=quote_extended_hours_available,
            candle_extended_hours_available=candle_extended_hours_available,
            limitations=tuple(limitations),
        )

    def provenance_for(self, *results: ProviderResult[object]) -> tuple[ProvenanceEntry, ...]:
        return tuple(
            ProvenanceEntry(
                provider=result.provider,
                capability=result.capability,
                timestamp=result.timestamp,
                freshness=result.freshness,
                cached=result.cached,
                fallback_chain=result.fallback_chain,
                confidence_impact=result.confidence_impact,
            )
            for result in results
        )


    @staticmethod
    def _first_available(
        symbol: str,
        capability: ProviderCapability,
        providers: Sequence[object],
    ) -> ProviderResult:
        fallback_chain: list[str] = []
        last_result: ProviderResult | None = None

        for provider in providers:
            name = getattr(provider, "name", provider.__class__.__name__)
            fallback_chain.append(name)
            if capability is ProviderCapability.QUOTE:
                result = provider.get_quote(symbol)
            elif capability is ProviderCapability.NEWS:
                result = provider.get_news(symbol)
            else:
                raise ValueError(f"Unsupported router capability: {capability}")

            last_result = result
            if result.available:
                return ProviderResult(
                    provider=result.provider,
                    capability=result.capability,
                    data=result.data,
                    timestamp=result.timestamp,
                    freshness=result.freshness,
                    latency_ms=result.latency_ms,
                    cost_tier=result.cost_tier,
                    cached=result.cached,
                    fallback_chain=tuple(fallback_chain),
                    confidence_impact=result.confidence_impact,
                    reliability_score=result.reliability_score,
                    errors=result.errors,
                    is_fallback=result.is_fallback or len(fallback_chain) > 1,
                )

        if last_result is None:
            raise ValueError(f"No providers configured for {capability.value}")
        return ProviderResult(
            provider=last_result.provider,
            capability=last_result.capability,
            data=None,
            timestamp=last_result.timestamp,
            freshness=last_result.freshness,
            latency_ms=last_result.latency_ms,
            cost_tier=last_result.cost_tier,
            cached=last_result.cached,
            fallback_chain=tuple(fallback_chain),
            confidence_impact=-20,
            reliability_score=last_result.reliability_score,
            errors=last_result.errors,
            is_fallback=True,
        )


def active_candle_staleness_warning(candles: Sequence[Candle] | None, *, now: datetime | None = None) -> str | None:
    if not candles:
        return None

    current = to_eastern(now or datetime.now(UTC))
    session = classify_et_time(current)
    if session is MarketSession.CLOSED:
        return None

    parsed_times = [parsed for candle in candles if (parsed := parse_timestamp_to_eastern(candle.timestamp))]
    if not parsed_times:
        return "Latest candle timestamp could not be parsed; active-session data freshness is uncertain."

    latest = max(parsed_times)
    age = current - latest
    if age < timedelta(0):
        age = timedelta(0)
    if age <= ACTIVE_CANDLE_STALE_AFTER:
        return None

    minutes = int(age.total_seconds() // 60)
    return f"Latest candle is {minutes} minutes old during {session.value}; active-session data may be stale."
