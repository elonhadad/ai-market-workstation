"""Providers that explicitly represent unavailable configured data."""

from __future__ import annotations

from ai_market_workstation.models import (
    AccountSummary,
    CostTier,
    Freshness,
    Position,
    ProviderCapability,
    ProviderResult,
)


class UnavailablePortfolioProvider:
    name = "portfolio_unavailable"

    def __init__(self, reason: str = "Portfolio context is unavailable.") -> None:
        self.reason = reason

    def get_account_summary(self) -> ProviderResult[AccountSummary]:
        return self._result(ProviderCapability.ACCOUNT_SUMMARY)

    def get_positions(self) -> ProviderResult[list[Position]]:
        return self._result(ProviderCapability.PORTFOLIO)

    def get_position(self, symbol: str) -> ProviderResult[Position]:
        return self._result(ProviderCapability.POSITION)

    def _result(self, capability: ProviderCapability) -> ProviderResult:
        return ProviderResult(
            provider=self.name,
            capability=capability,
            data=None,
            timestamp=None,
            freshness=Freshness.UNAVAILABLE,
            latency_ms=0,
            cost_tier=CostTier.CACHE,
            cached=False,
            confidence_impact=-10,
            reliability_score=0,
            errors=(self.reason,),
        )
