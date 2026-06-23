"""Data router skeleton with mock-provider fallback support."""

from __future__ import annotations

from contextlib import contextmanager
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from time import perf_counter
from typing import Any, Iterator

from ai_market_workstation.models import (
    AccountSummary,
    Candle,
    DataStatus,
    Freshness,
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


@dataclass
class RouterCallRecord:
    """A single observed router call.

    Records are produced for measurement only; nothing about routing,
    caching, or call ordering changes when metrics are enabled.
    """

    capability: ProviderCapability
    symbol: str | None
    timeframe: str | None
    duration: str | None
    extended_hours: bool | None
    elapsed_ms: float
    provider_latency_ms: int
    cached: bool
    fallback: bool
    available: bool


@dataclass
class RouterMetrics:
    """Measurement collector for router calls.

    The router checks `enabled` before recording; while disabled (the
    default), instrumentation is a no-op and adds no behavior change.
    """

    enabled: bool = False
    records: list[RouterCallRecord] = field(default_factory=list)

    def reset(self) -> None:
        self.records.clear()

    def call_count(self) -> int:
        return len(self.records)

    def by_capability(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for record in self.records:
            counts[record.capability.value] = counts.get(record.capability.value, 0) + 1
        return counts

    def duplicate_keys(self) -> dict[tuple[Any, ...], int]:
        """Group calls by (capability, symbol, timeframe, duration, extended_hours)."""
        counts: dict[tuple[Any, ...], int] = {}
        for record in self.records:
            key = (
                record.capability.value,
                record.symbol,
                record.timeframe,
                record.duration,
                record.extended_hours,
            )
            counts[key] = counts.get(key, 0) + 1
        return counts

    def total_elapsed_ms(self) -> float:
        return sum(record.elapsed_ms for record in self.records)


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
        metrics: RouterMetrics | None = None,
    ) -> None:
        self.quote_providers = list(quote_providers)
        self.news_providers = list(news_providers)
        self.portfolio_provider = portfolio_provider
        self.candle_providers = list(candle_providers or [])
        self.account_provider = account_provider
        self.health_provider = health_provider
        self.metrics = metrics or RouterMetrics()
        self._action_cache: dict[tuple[Any, ...], ProviderResult[Any]] | None = None
        self._action_cache_depth = 0

    @contextmanager
    def action_cache(self) -> Iterator["DataRouter"]:
        """Enable a short-lived request cache for one user-visible action.

        The cache is intentionally scoped to this context manager. Nested
        engine calls share the same cache, and the cache is discarded when the
        outermost action exits. Cache hits are not recorded as provider calls in
        RouterMetrics, so metrics continue to represent actual provider
        traffic rather than router lookups.
        """

        created = self._action_cache is None
        if created:
            self._action_cache = {}
        self._action_cache_depth += 1
        try:
            yield self
        finally:
            self._action_cache_depth -= 1
            if created:
                self._action_cache = None
                self._action_cache_depth = 0

    def _cache_get(self, key: tuple[Any, ...]) -> ProviderResult[Any] | None:
        if self._action_cache is None:
            return None
        return self._action_cache.get(key)

    def _cache_set(self, key: tuple[Any, ...], result: ProviderResult[Any]) -> ProviderResult[Any]:
        if self._action_cache is not None:
            self._action_cache[key] = result
        return result

    def _record(
        self,
        capability: ProviderCapability,
        result: ProviderResult,
        elapsed_ms: float,
        *,
        symbol: str | None = None,
        timeframe: str | None = None,
        duration: str | None = None,
        extended_hours: bool | None = None,
    ) -> None:
        if not self.metrics.enabled:
            return
        self.metrics.records.append(
            RouterCallRecord(
                capability=capability,
                symbol=symbol,
                timeframe=timeframe,
                duration=duration,
                extended_hours=extended_hours,
                elapsed_ms=elapsed_ms,
                provider_latency_ms=result.latency_ms,
                cached=result.cached,
                fallback=result.is_fallback,
                available=result.available,
            )
        )

    def get_quote(self, symbol: str) -> ProviderResult[Quote]:
        key = _cache_key(ProviderCapability.QUOTE, symbol)
        if cached := self._cache_get(key):
            return cached
        start = perf_counter()
        result = self._first_available(symbol, ProviderCapability.QUOTE, self.quote_providers)
        elapsed_ms = (perf_counter() - start) * 1000.0
        self._record(ProviderCapability.QUOTE, result, elapsed_ms, symbol=symbol)
        return self._cache_set(key, result)

    def get_news(self, symbol: str) -> ProviderResult[list[NewsItem]]:
        key = _cache_key(ProviderCapability.NEWS, symbol)
        if cached := self._cache_get(key):
            return cached
        start = perf_counter()
        result = self._first_available(symbol, ProviderCapability.NEWS, self.news_providers)
        elapsed_ms = (perf_counter() - start) * 1000.0
        self._record(ProviderCapability.NEWS, result, elapsed_ms, symbol=symbol)
        return self._cache_set(key, result)

    def get_candles(
        self, symbol: str, timeframe: str, extended_hours: bool = True, duration: str = "1 D"
    ) -> ProviderResult[list[Candle]]:
        key = _cache_key(
            ProviderCapability.CANDLES,
            symbol,
            timeframe=timeframe,
            duration=duration,
            extended_hours=extended_hours,
        )
        if cached := self._cache_get(key):
            return cached
        start = perf_counter()
        fallback_chain: list[str] = []
        last_result: ProviderResult[list[Candle]] | None = None
        for provider in self.candle_providers:
            fallback_chain.append(provider.name)
            result = provider.get_candles(symbol, timeframe, extended_hours=extended_hours, duration=duration)
            last_result = result
            if result.available:
                resolved = ProviderResult(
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
                elapsed_ms = (perf_counter() - start) * 1000.0
                self._record(
                    ProviderCapability.CANDLES,
                    resolved,
                    elapsed_ms,
                    symbol=symbol,
                    timeframe=timeframe,
                    duration=duration,
                    extended_hours=extended_hours,
                )
                return self._cache_set(key, resolved)
        if last_result is None:
            raise ValueError("No candle providers configured")
        elapsed_ms = (perf_counter() - start) * 1000.0
        self._record(
            ProviderCapability.CANDLES,
            last_result,
            elapsed_ms,
            symbol=symbol,
            timeframe=timeframe,
            duration=duration,
            extended_hours=extended_hours,
        )
        return self._cache_set(key, last_result)

    def get_account_summary(self) -> ProviderResult[AccountSummary]:
        if self.account_provider is None:
            raise ValueError("No account summary provider configured")
        start = perf_counter()
        result = self.account_provider.get_account_summary()
        elapsed_ms = (perf_counter() - start) * 1000.0
        self._record(ProviderCapability.ACCOUNT_SUMMARY, result, elapsed_ms)
        return result

    def check_health(self):
        if self.health_provider is None:
            raise ValueError("No health provider configured")
        return self.health_provider.check_health()

    def get_positions(self) -> ProviderResult[list[Position]]:
        key = (ProviderCapability.PORTFOLIO,)
        if cached := self._cache_get(key):
            return cached
        start = perf_counter()
        result = self.portfolio_provider.get_positions()
        elapsed_ms = (perf_counter() - start) * 1000.0
        self._record(ProviderCapability.PORTFOLIO, result, elapsed_ms)
        return self._cache_set(key, result)

    def get_position(self, symbol: str) -> ProviderResult[Position]:
        key = _cache_key(ProviderCapability.POSITION, symbol)
        if cached := self._cache_get(key):
            return cached
        positions = self._cache_get((ProviderCapability.PORTFOLIO,))
        if positions is not None:
            return self._cache_set(
                key,
                _position_result_from_positions(symbol, positions),
            )
        start = perf_counter()
        result = self.portfolio_provider.get_position(symbol)
        elapsed_ms = (perf_counter() - start) * 1000.0
        self._record(ProviderCapability.POSITION, result, elapsed_ms, symbol=symbol)
        return self._cache_set(key, result)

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
        volume_reliable = _candle_volume_reliable(candles)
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


def _cache_key(
    capability: ProviderCapability,
    symbol: str,
    *,
    timeframe: str | None = None,
    duration: str | None = None,
    extended_hours: bool | None = None,
) -> tuple[Any, ...]:
    return (
        capability,
        symbol.strip().upper(),
        timeframe,
        duration,
        extended_hours,
    )


def _position_result_from_positions(
    symbol: str,
    positions: ProviderResult[list[Position]],
) -> ProviderResult[Position]:
    normalized = symbol.strip().upper()
    position = None
    if positions.data is not None:
        position = next(
            (item for item in positions.data if item.symbol.strip().upper() == normalized),
            None,
        )
    return ProviderResult(
        provider=positions.provider,
        capability=ProviderCapability.POSITION,
        data=position,
        timestamp=positions.timestamp,
        freshness=positions.freshness,
        latency_ms=positions.latency_ms,
        cost_tier=positions.cost_tier,
        cached=positions.cached,
        fallback_chain=positions.fallback_chain,
        confidence_impact=positions.confidence_impact,
        reliability_score=positions.reliability_score,
        errors=positions.errors if not positions.available else (),
        is_fallback=positions.is_fallback,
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


def _candle_volume_reliable(
    candles: ProviderResult[list[Candle]] | None,
) -> bool:
    if (
        candles is None
        or not candles.available
        or candles.data is None
        or candles.freshness
        not in {
            Freshness.REALTIME,
            Freshness.DELAYED,
            Freshness.RECENT_CACHE,
        }
        or len(candles.data) < 2
    ):
        return False

    latest = candles.data[-1]
    if latest.volume <= 0:
        return False
    return any(candle.volume > 0 for candle in candles.data[:-1])
