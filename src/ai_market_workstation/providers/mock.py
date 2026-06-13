"""Mock providers for Phase 1 CLI and tests.

These classes intentionally do not connect to IBKR, Finnhub, Yahoo, SEC, or any
network service.
"""

from __future__ import annotations

from ai_market_workstation.models import (
    AccountSummary,
    Candle,
    CostTier,
    Freshness,
    NewsItem,
    Position,
    ProviderCapability,
    ProviderResult,
    Quote,
)

NOW = "2026-05-12T14:30:00Z"


MOCK_QUOTES: dict[str, Quote] = {
    "INTC": Quote("INTC", last=35.20, timestamp=NOW, volume=18_400_000, extended_hours_available=True),
    "MU": Quote("MU", last=101.40, timestamp=NOW, volume=9_800_000, extended_hours_available=False),
    "PYPL": Quote("PYPL", last=65.10, timestamp=NOW, volume=7_200_000, extended_hours_available=False),
    "AMD": Quote("AMD", last=164.20, timestamp=NOW, volume=38_000_000, extended_hours_available=False),
    "NVDA": Quote("NVDA", last=121.40, timestamp=NOW, volume=44_000_000, extended_hours_available=False),
    "SOXX": Quote("SOXX", last=238.10, timestamp=NOW, volume=3_200_000, extended_hours_available=False),
    "SMH": Quote("SMH", last=252.40, timestamp=NOW, volume=7_500_000, extended_hours_available=False),
    "DRAM": Quote("DRAM", last=47.60, timestamp=NOW, volume=2_200_000, extended_hours_available=False),
    "IREN": Quote("IREN", last=58.20, timestamp=NOW, volume=12_000_000, extended_hours_available=False),
    "SNDK": Quote("SNDK", last=71.80, timestamp=NOW, volume=4_300_000, extended_hours_available=False),
    "CLSK": Quote("CLSK", last=12.40, timestamp=NOW, volume=8_400_000, extended_hours_available=False),
    "MARA": Quote("MARA", last=18.60, timestamp=NOW, volume=24_000_000, extended_hours_available=False),
    "RIOT": Quote("RIOT", last=10.30, timestamp=NOW, volume=13_500_000, extended_hours_available=False),
    "CORZ": Quote("CORZ", last=15.50, timestamp=NOW, volume=5_500_000, extended_hours_available=False),
    "IBIT": Quote("IBIT", last=61.50, timestamp=NOW, volume=30_000_000, extended_hours_available=False),
    "WGMI": Quote("WGMI", last=31.20, timestamp=NOW, volume=1_300_000, extended_hours_available=False),
}

MOCK_POSITIONS: dict[str, Position] = {
    "INTC": Position(
        symbol="INTC",
        quantity=120,
        average_cost=28.40,
        market_value=4224.00,
        unrealized_pnl=816.00,
        unrealized_pnl_pct=23.9,
        snapshot_time=NOW,
        concentration_pct=8.5,
        correlation_cluster="semiconductors_and_ai",
    ),
    "MU": Position(
        symbol="MU",
        quantity=80,
        average_cost=92.10,
        market_value=8112.00,
        unrealized_pnl=744.00,
        unrealized_pnl_pct=10.1,
        snapshot_time="2026-05-12T12:30:00Z",
        concentration_pct=10.2,
        correlation_cluster="semiconductors_and_ai",
    ),
}

MOCK_NEWS: dict[str, list[NewsItem]] = {
    "INTC": [
        NewsItem("INTC", "These S&P 500 stocks are moving as broader market pressure builds", "mock_finnhub", NOW, "market", "medium")
    ],
    "MU": [
        NewsItem("MU", "Memory stocks slip with broader semiconductor weakness", "mock_finnhub", NOW, "sector", "medium")
    ],
    "PYPL": [
        NewsItem("PYPL", "PYPL raises guidance as checkout volume improves", "mock_finnhub", NOW, "company_specific", "high")
    ],
    "IREN": [
        NewsItem("IREN", "IREN expands bitcoin infrastructure and AI cloud GPU capacity for enterprise customers", "mock_finnhub", NOW, "company_specific", "high"),
        NewsItem("IREN", "10 Information Technology Stocks Whale Activity In Today's Session", "mock_finnhub", NOW, "company_specific", "medium"),
        NewsItem("IREN", "What's Going On With IREN Stock Tuesday?", "mock_finnhub", NOW, "company_specific", "medium"),
    ],
}


class MockQuoteProvider:
    def __init__(
        self,
        name: str = "mock_ibkr",
        available: bool = True,
        freshness: Freshness = Freshness.DELAYED,
        cost_tier: CostTier = CostTier.PREMIUM_LOCAL,
        is_fallback: bool = False,
    ) -> None:
        self.name = name
        self.available = available
        self.freshness = freshness
        self.cost_tier = cost_tier
        self.is_fallback = is_fallback

    def get_quote(self, symbol: str) -> ProviderResult[Quote]:
        if not self.available:
            return ProviderResult(
                provider=self.name,
                capability=ProviderCapability.QUOTE,
                data=None,
                timestamp=None,
                freshness=Freshness.UNAVAILABLE,
                latency_ms=4,
                cost_tier=self.cost_tier,
                cached=False,
                errors=(f"{self.name} unavailable",),
                reliability_score=0,
                is_fallback=self.is_fallback,
            )

        quote = MOCK_QUOTES.get(symbol.upper())
        return ProviderResult(
            provider=self.name,
            capability=ProviderCapability.QUOTE,
            data=quote,
            timestamp=quote.timestamp if quote else None,
            freshness=self.freshness if quote else Freshness.UNAVAILABLE,
            latency_ms=7,
            cost_tier=self.cost_tier,
            cached=False,
            confidence_impact=0 if quote else -20,
            reliability_score=90 if quote else 0,
            errors=() if quote else (f"No mock quote for {symbol.upper()}",),
            is_fallback=self.is_fallback,
        )


class MockCandleProvider:
    name = "mock_cache_candles"

    def get_candles(
        self, symbol: str, timeframe: str, extended_hours: bool = True, duration: str = "1 D"
    ) -> ProviderResult[list[Candle]]:
        upper = symbol.upper()
        base = {
            "INTC": (38.00, 38.20, 34.50, 35.20),
            "MU": (105.50, 106.20, 99.80, 101.40),
            "PYPL": (62.40, 65.80, 61.90, 65.10),
            "AMD": (170.00, 171.00, 163.80, 164.20),
            "NVDA": (124.50, 125.20, 120.90, 121.40),
            "SOXX": (244.00, 244.60, 237.80, 238.10),
            "SMH": (258.00, 258.90, 252.00, 252.40),
            "DRAM": (50.00, 50.30, 47.30, 47.60),
            "IREN": (55.00, 58.80, 54.40, 58.20),
            "SNDK": (74.00, 74.50, 71.50, 71.80),
            "CLSK": (12.00, 12.55, 11.90, 12.40),
            "MARA": (18.00, 18.90, 17.80, 18.60),
            "RIOT": (10.00, 10.42, 9.90, 10.30),
            "CORZ": (15.00, 15.70, 14.90, 15.50),
            "IBIT": (60.00, 62.00, 59.80, 61.50),
            "WGMI": (30.00, 31.40, 29.90, 31.20),
        }.get(upper, (99.0, 101.0, 98.0, 100.0))
        open_, high, low, close = base

        # Generate timeframe-appropriate candle counts
        tf_lower = timeframe.lower().replace(" ", "")
        if "day" in tf_lower or "daily" in tf_lower or tf_lower == "1d":
            count = 5
        elif "hour" in tf_lower or tf_lower in ("1h", "60m", "60min", "60mins"):
            count = 10
        elif "15" in tf_lower:
            count = 20
        else:
            count = 30  # 5m default

        candles = []
        step = (high - low) / max(count, 1)
        for i in range(count):
            frac = i / max(count - 1, 1)
            # Create a gentle uptrend from open_ to close
            c_open = open_ + (close - open_) * (frac - 0.03)
            c_close = open_ + (close - open_) * frac
            c_high = max(c_open, c_close) + step * 0.3
            c_low = min(c_open, c_close) - step * 0.2
            vol = 1_000_000 + i * 50_000
            candles.append(
                Candle(upper, timeframe, f"2026-05-12T{9 + i // 6:02d}:{(i % 6) * 10:02d}:00-04:00",
                       round(c_open, 2), round(c_high, 2), round(c_low, 2), round(c_close, 2),
                       vol, extended_hours)
            )

        return ProviderResult(
            provider=self.name,
            capability=ProviderCapability.CANDLES,
            data=candles,
            timestamp=candles[-1].timestamp,
            freshness=Freshness.RECENT_CACHE,
            latency_ms=2,
            cost_tier=CostTier.CACHE,
            cached=True,
            confidence_impact=-3,
            reliability_score=75,
        )


class MockNewsProvider:
    name = "mock_finnhub"

    def get_news(self, symbol: str) -> ProviderResult[list[NewsItem]]:
        news = MOCK_NEWS.get(symbol.upper(), [])
        return ProviderResult(
            provider=self.name,
            capability=ProviderCapability.NEWS,
            data=news,
            timestamp=news[0].published_at if news else NOW,
            freshness=Freshness.RECENT_CACHE if news else Freshness.UNAVAILABLE,
            latency_ms=9,
            cost_tier=CostTier.METERED,
            cached=False,
            confidence_impact=0 if news else -10,
            reliability_score=80 if news else 0,
            errors=() if news else (f"No mock news for {symbol.upper()}",),
        )


class MockPortfolioProvider:
    def __init__(self, available: bool = True) -> None:
        self.name = "mock_portfolio"
        self.available = available

    def get_account_summary(self) -> ProviderResult[AccountSummary]:
        return ProviderResult(
            provider=self.name,
            capability=ProviderCapability.ACCOUNT_SUMMARY,
            data=AccountSummary(
                account="MOCK",
                values={"NetLiquidation": "100000", "AvailableFunds": "25000"},
                timestamp=NOW,
            ),
            timestamp=NOW,
            freshness=Freshness.RECENT_CACHE,
            latency_ms=3,
            cost_tier=CostTier.CACHE,
            cached=True,
            reliability_score=85,
        )

    def get_positions(self) -> ProviderResult[list[Position]]:
        positions = list(MOCK_POSITIONS.values())
        return ProviderResult(
            provider=self.name,
            capability=ProviderCapability.PORTFOLIO,
            data=positions,
            timestamp=NOW,
            freshness=Freshness.RECENT_CACHE,
            latency_ms=3,
            cost_tier=CostTier.CACHE,
            cached=True,
            confidence_impact=0,
            reliability_score=85,
        )

    def get_position(self, symbol: str) -> ProviderResult[Position]:
        upper = symbol.upper()
        if not self.available:
            return ProviderResult(
                provider=self.name,
                capability=ProviderCapability.POSITION,
                data=None,
                timestamp=None,
                freshness=Freshness.UNAVAILABLE,
                latency_ms=3,
                cost_tier=CostTier.CACHE,
                cached=True,
                errors=("Portfolio provider unavailable",),
                reliability_score=0,
            )

        position = MOCK_POSITIONS.get(upper)
        return ProviderResult(
            provider=self.name,
            capability=ProviderCapability.POSITION,
            data=position,
            timestamp=position.snapshot_time if position else NOW,
            freshness=Freshness.RECENT_CACHE,
            latency_ms=3,
            cost_tier=CostTier.CACHE,
            cached=True,
            confidence_impact=0,
            reliability_score=85,
        )


def build_mock_quote_providers(degraded: bool = False) -> list[MockQuoteProvider]:
    primary = MockQuoteProvider(name="mock_ibkr", available=not degraded)
    fallback = MockQuoteProvider(
        name="mock_yahoo_fallback",
        available=True,
        freshness=Freshness.DELAYED,
        cost_tier=CostTier.FREE_UNOFFICIAL,
        is_fallback=True,
    )
    return [primary, fallback]
