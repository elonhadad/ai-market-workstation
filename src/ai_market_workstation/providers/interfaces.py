"""Read-only provider protocols."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from ai_market_workstation.models import (
    AccountSummary,
    Candle,
    NewsItem,
    Position,
    ProviderHealth,
    ProviderResult,
    Quote,
)


@runtime_checkable
class HealthProvider(Protocol):
    name: str

    def check_health(self) -> ProviderResult[ProviderHealth]:
        """Return provider health without throwing on provider unavailability."""


@runtime_checkable
class AccountSummaryProvider(Protocol):
    name: str

    def get_account_summary(self) -> ProviderResult[AccountSummary]:
        """Return read-only account summary data."""


@runtime_checkable
class QuoteProvider(Protocol):
    name: str

    def get_quote(self, symbol: str) -> ProviderResult[Quote]:
        """Return a read-only quote result."""


@runtime_checkable
class CandleProvider(Protocol):
    name: str

    def get_candles(
        self, symbol: str, timeframe: str, extended_hours: bool = True, duration: str = "1 D"
    ) -> ProviderResult[list[Candle]]:
        """Return read-only candles."""


@runtime_checkable
class NewsProvider(Protocol):
    name: str

    def get_news(self, symbol: str) -> ProviderResult[list[NewsItem]]:
        """Return read-only news."""


@runtime_checkable
class PortfolioProvider(Protocol):
    name: str

    def get_positions(self) -> ProviderResult[list[Position]]:
        """Return all held positions."""

    def get_position(self, symbol: str) -> ProviderResult[Position]:
        """Return a held position, or available no-data when not held."""
