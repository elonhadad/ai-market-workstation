"""Yahoo fallback provider for quotes and candles."""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

from ai_market_workstation.config import YahooConfig
from ai_market_workstation.models import (
    Candle,
    CostTier,
    Freshness,
    PriorSessionComparisonCloseSource,
    ProviderCapability,
    ProviderResult,
    Quote,
)
from ai_market_workstation.providers.http import fetch_json


class YahooFallbackProvider:
    name = "yahoo_fallback"

    def __init__(
        self,
        config: YahooConfig,
        fetcher: Callable[[str, float], Any] = fetch_json,
    ) -> None:
        self.config = config
        self._fetcher = fetcher

    def get_quote(self, symbol: str) -> ProviderResult[Quote]:
        started = time.monotonic()
        try:
            payload = self._fetch_chart(symbol.upper(), "1d", "1m", include_prepost=True)
            result = _chart_result(payload)
            meta = result.get("meta", {})
            last = _first_positive_number(meta.get("regularMarketPrice"), meta.get("previousClose"))
            if last is None:
                raise ValueError(f"No Yahoo quote returned for {symbol.upper()}.")
            comparison_close, comparison_source = _yahoo_comparison_close(meta)
            quote = Quote(
                symbol=symbol.upper(),
                last=last,
                timestamp=_timestamp(meta.get("regularMarketTime")),
                volume=_latest_volume(result),
                extended_hours_available=False,
                prior_session_comparison_close=comparison_close,
                prior_session_comparison_close_source=comparison_source,
                prior_session_comparison_close_semantics=(
                    "provider_previous_close_adjustment_semantics_unspecified"
                    if comparison_close is not None
                    else None
                ),
            )
            return self._result(ProviderCapability.QUOTE, quote, started, Freshness.DELAYED)
        except Exception as exc:
            return self._unavailable(ProviderCapability.QUOTE, str(exc), started)

    def get_candles(
        self, symbol: str, timeframe: str, extended_hours: bool = True, duration: str = "1 D"
    ) -> ProviderResult[list[Candle]]:
        started = time.monotonic()
        try:
            interval = _to_yahoo_interval(timeframe)
            payload = self._fetch_chart(symbol.upper(), _to_yahoo_range(duration), interval, include_prepost=extended_hours)
            result = _chart_result(payload)
            candles = _candles_from_chart(symbol.upper(), timeframe, result, extended_hours)
            if not candles:
                raise ValueError(f"No Yahoo candles returned for {symbol.upper()}.")
            return self._result(ProviderCapability.CANDLES, candles, started, Freshness.HISTORICAL_ONLY)
        except Exception as exc:
            return self._unavailable(ProviderCapability.CANDLES, str(exc), started)

    def _fetch_chart(self, symbol: str, range_value: str, interval: str, include_prepost: bool) -> dict[str, Any]:
        encoded = quote(symbol)
        prepost = "true" if include_prepost else "false"
        url = (
            f"{self.config.base_url.rstrip('/')}/v8/finance/chart/{encoded}"
            f"?range={range_value}&interval={interval}&includePrePost={prepost}"
        )
        return self._fetcher(url, self.config.timeout_seconds)

    def _result(
        self,
        capability: ProviderCapability,
        data: Quote | list[Candle],
        started: float,
        freshness: Freshness,
    ) -> ProviderResult:
        timestamp = data.timestamp if isinstance(data, Quote) else data[-1].timestamp
        return ProviderResult(
            provider=self.name,
            capability=capability,
            data=data,
            timestamp=timestamp,
            freshness=freshness,
            latency_ms=_latency_ms(started),
            cost_tier=CostTier.FREE_UNOFFICIAL,
            cached=False,
            confidence_impact=-8,
            reliability_score=65,
            is_fallback=True,
        )

    def _unavailable(self, capability: ProviderCapability, message: str, started: float) -> ProviderResult:
        return ProviderResult(
            provider=self.name,
            capability=capability,
            data=None,
            timestamp=_now(),
            freshness=Freshness.UNAVAILABLE,
            latency_ms=_latency_ms(started),
            cost_tier=CostTier.FREE_UNOFFICIAL,
            cached=False,
            confidence_impact=-20,
            reliability_score=0,
            errors=(message,),
            is_fallback=True,
        )


def _chart_result(payload: dict[str, Any]) -> dict[str, Any]:
    chart = payload.get("chart", {})
    error = chart.get("error")
    if error:
        raise ValueError(str(error))
    results = chart.get("result") or []
    if not results:
        raise ValueError("Yahoo chart result is empty.")
    return results[0]


def _latest_volume(result: dict[str, Any]) -> int | None:
    quote_rows = (result.get("indicators", {}).get("quote") or [{}])[0]
    volumes = quote_rows.get("volume") or []
    for value in reversed(volumes):
        if value is not None:
            return int(value)
    return None


def _yahoo_comparison_close(
    meta: dict[str, Any],
) -> tuple[float | None, PriorSessionComparisonCloseSource | None]:
    previous_close = _first_positive_number(meta.get("previousClose"))
    if previous_close is not None:
        return previous_close, PriorSessionComparisonCloseSource(source="yahoo_previous_close")

    chart_previous_close = _first_positive_number(meta.get("chartPreviousClose"))
    if chart_previous_close is not None:
        return chart_previous_close, PriorSessionComparisonCloseSource(source="yahoo_chart_previous_close")

    return None, None


def _first_positive_number(*values: Any) -> float | None:
    for value in values:
        if value is None:
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(number) and number > 0:
            return number
    return None


def _candles_from_chart(symbol: str, timeframe: str, result: dict[str, Any], extended_hours: bool) -> list[Candle]:
    timestamps = result.get("timestamp") or []
    quote_rows = (result.get("indicators", {}).get("quote") or [{}])[0]
    opens = quote_rows.get("open") or []
    highs = quote_rows.get("high") or []
    lows = quote_rows.get("low") or []
    closes = quote_rows.get("close") or []
    volumes = quote_rows.get("volume") or []
    candles: list[Candle] = []

    for index, timestamp in enumerate(timestamps):
        values = _row_values(opens, highs, lows, closes, volumes, index)
        if values is None:
            continue
        open_, high, low, close, volume = values
        candles.append(
            Candle(
                symbol=symbol,
                timeframe=timeframe,
                timestamp=_timestamp(timestamp),
                open=open_,
                high=high,
                low=low,
                close=close,
                volume=volume,
                extended_hours=extended_hours,
            )
        )
    return candles


def _row_values(
    opens: list[Any],
    highs: list[Any],
    lows: list[Any],
    closes: list[Any],
    volumes: list[Any],
    index: int,
) -> tuple[float, float, float, float, int] | None:
    try:
        raw_values = (opens[index], highs[index], lows[index], closes[index])
    except IndexError:
        return None
    if any(value is None for value in raw_values):
        return None
    volume = volumes[index] if index < len(volumes) and volumes[index] is not None else 0
    return (float(raw_values[0]), float(raw_values[1]), float(raw_values[2]), float(raw_values[3]), int(volume))


def _to_yahoo_interval(timeframe: str) -> str:
    mapping = {
        "1 min": "1m",
        "1 mins": "1m",
        "5 min": "5m",
        "5 mins": "5m",
        "15 min": "15m",
        "15 mins": "15m",
        "1 hour": "60m",
        "1 day": "1d",
        "1d": "1d",
    }
    return mapping.get(timeframe.lower(), timeframe)


def _to_yahoo_range(duration: str) -> str:
    mapping = {
        "1 d": "1d",
        "1d": "1d",
        "5 d": "5d",
        "5d": "5d",
        "1 m": "1mo",
        "1mo": "1mo",
    }
    return mapping.get(duration.lower(), "1d")


def _timestamp(value: Any) -> str:
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, UTC).replace(microsecond=0).isoformat()
    return _now()


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _latency_ms(started: float) -> int:
    return max(0, int((time.monotonic() - started) * 1000))
