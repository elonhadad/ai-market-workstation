"""Finnhub provider for company news only."""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

from ai_market_workstation.config import FinnhubConfig
from ai_market_workstation.models import CostTier, Freshness, NewsItem, ProviderCapability, ProviderResult
from ai_market_workstation.providers.http import fetch_json


class FinnhubNewsProvider:
    name = "finnhub"

    def __init__(
        self,
        config: FinnhubConfig,
        fetcher: Callable[[str, float], Any] = fetch_json,
    ) -> None:
        self.config = config
        self._fetcher = fetcher

    def get_news(self, symbol: str) -> ProviderResult[list[NewsItem]]:
        started = time.monotonic()
        api_key = self.config.resolved_api_key
        if not api_key:
            return self._unavailable("FINNHUB_API_KEY is not configured.", started)

        today = date.today()
        params = urlencode(
            {
                "symbol": symbol.upper(),
                "from": (today - timedelta(days=7)).isoformat(),
                "to": today.isoformat(),
                "token": api_key,
            }
        )
        url = f"{self.config.base_url.rstrip('/')}/company-news?{params}"

        try:
            payload = self._fetcher(url, self.config.timeout_seconds)
            items = [_to_news_item(symbol.upper(), row) for row in payload[:10]]
            timestamp = items[0].published_at if items else _now()
            return ProviderResult(
                provider=self.name,
                capability=ProviderCapability.NEWS,
                data=items,
                timestamp=timestamp,
                freshness=Freshness.DELAYED,
                latency_ms=_latency_ms(started),
                cost_tier=CostTier.METERED,
                cached=False,
                confidence_impact=0 if items else -4,
                reliability_score=80,
            )
        except Exception as exc:
            return self._unavailable(str(exc), started)

    def _unavailable(self, message: str, started: float) -> ProviderResult[list[NewsItem]]:
        return ProviderResult(
            provider=self.name,
            capability=ProviderCapability.NEWS,
            data=None,
            timestamp=_now(),
            freshness=Freshness.UNAVAILABLE,
            latency_ms=_latency_ms(started),
            cost_tier=CostTier.METERED,
            cached=False,
            confidence_impact=-10,
            reliability_score=0,
            errors=(message,),
        )


def _to_news_item(symbol: str, row: dict[str, Any]) -> NewsItem:
    published_at = row.get("datetime")
    if isinstance(published_at, (int, float)):
        published = datetime.fromtimestamp(published_at, UTC).replace(microsecond=0).isoformat()
    else:
        published = _now()
    return NewsItem(
        symbol=symbol,
        headline=str(row.get("headline") or "Untitled Finnhub item"),
        source=str(row.get("source") or "finnhub"),
        published_at=published,
        classification="company_specific",
        reliability="medium",
    )


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _latency_ms(started: float) -> int:
    return max(0, int((time.monotonic() - started) * 1000))
