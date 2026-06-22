"""US equity market session and freshness helpers."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, datetime, time, timedelta
from enum import Enum
from typing import TypeVar
from zoneinfo import ZoneInfo

from ai_market_workstation.models import Freshness, ProviderCapability, ProviderResult

EASTERN = ZoneInfo("America/New_York")
ISRAEL = ZoneInfo("Asia/Jerusalem")
PREMARKET_OPEN = time(4, 0)
REGULAR_OPEN = time(9, 30)
REGULAR_CLOSE = time(16, 0)
AFTER_HOURS_CLOSE = time(20, 0)


class MarketSession(str, Enum):
    PREMARKET = "premarket"
    REGULAR = "regular"
    AFTER_HOURS = "after_hours"
    CLOSED = "closed"


@dataclass(frozen=True)
class MarketSessionStatus:
    current_time_et: datetime
    session: MarketSession

    @property
    def context_label(self) -> str:
        if self.session is MarketSession.CLOSED:
            return "closed-market"
        if self.session is MarketSession.AFTER_HOURS:
            return "after-hours"
        return self.session.value


T = TypeVar("T")


def current_market_session(now: datetime | None = None) -> MarketSessionStatus:
    current = to_eastern(now or datetime.now(UTC))
    return MarketSessionStatus(current, classify_et_time(current))


def classify_et_time(value: datetime) -> MarketSession:
    et_value = to_eastern(value)
    if et_value.weekday() >= 5:
        return MarketSession.CLOSED
    local_time = et_value.time()
    if PREMARKET_OPEN <= local_time < REGULAR_OPEN:
        return MarketSession.PREMARKET
    if REGULAR_OPEN <= local_time < REGULAR_CLOSE:
        return MarketSession.REGULAR
    if REGULAR_CLOSE <= local_time < AFTER_HOURS_CLOSE:
        return MarketSession.AFTER_HOURS
    return MarketSession.CLOSED


def session_for_timestamp(timestamp: str) -> MarketSession:
    parsed = parse_timestamp_to_eastern(timestamp)
    return classify_et_time(parsed) if parsed else MarketSession.CLOSED


def parse_timestamp_to_eastern(timestamp: str | None) -> datetime | None:
    if not timestamp:
        return None
    value = timestamp.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return to_eastern(parsed)


def to_eastern(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=EASTERN)
    return value.astimezone(EASTERN)


def to_israel(value: datetime) -> datetime:
    if value.tzinfo is None:
        value = value.replace(tzinfo=EASTERN)
    return value.astimezone(ISRAEL)


def format_datetime_israel(value: datetime) -> str:
    return to_israel(value).strftime("%Y-%m-%d %H:%M:%S %Z")


def format_israel_time(timestamp: str | None) -> str:
    parsed = parse_timestamp_to_eastern(timestamp)
    if parsed is None:
        return "unavailable"
    return format_datetime_israel(parsed)


def apply_age_aware_freshness(
    result: ProviderResult[T],
    now: datetime | None = None,
) -> ProviderResult[T]:
    timestamp = result.timestamp
    if result.capability is ProviderCapability.CANDLES:
        candle_timestamp = _latest_candle_timestamp(result.data)
        if result.data and candle_timestamp is None:
            return replace(result, freshness=Freshness.STALE_CACHE)
        timestamp = candle_timestamp or timestamp

    adjusted = age_aware_freshness(
        result.freshness,
        timestamp,
        result.capability,
        now=now,
    )
    if adjusted is result.freshness and timestamp == result.timestamp:
        return result
    return replace(result, freshness=adjusted, timestamp=timestamp)


def age_aware_freshness(
    freshness: Freshness,
    timestamp: str | None,
    capability: ProviderCapability,
    *,
    now: datetime | None = None,
) -> Freshness:
    if freshness is Freshness.UNAVAILABLE:
        return freshness

    parsed = parse_timestamp_to_eastern(timestamp)
    if parsed is None:
        return Freshness.STALE_CACHE

    current = to_eastern(now or datetime.now(UTC))
    age = current - parsed
    if age < timedelta(0):
        age = timedelta(0)

    if capability is ProviderCapability.CANDLES:
        return _candle_freshness(
            freshness,
            age,
            classify_et_time(current),
        )
    if freshness is Freshness.HISTORICAL_ONLY:
        return freshness
    if capability is ProviderCapability.NEWS:
        return _news_freshness(freshness, age)
    if capability is ProviderCapability.QUOTE:
        return _quote_freshness(freshness, age, classify_et_time(current))
    return _generic_freshness(freshness, age)


def _quote_freshness(freshness: Freshness, age: timedelta, session: MarketSession) -> Freshness:
    if freshness is Freshness.REALTIME and age <= timedelta(minutes=2):
        return Freshness.REALTIME
    if freshness is Freshness.REALTIME and age <= timedelta(minutes=20):
        return Freshness.DELAYED
    if freshness is Freshness.DELAYED and age <= timedelta(minutes=20):
        return Freshness.DELAYED
    if session is MarketSession.CLOSED and age <= timedelta(hours=4):
        return Freshness.RECENT_CACHE
    return Freshness.STALE_CACHE


def _candle_freshness(
    freshness: Freshness,
    age: timedelta,
    session: MarketSession,
) -> Freshness:
    if freshness is Freshness.STALE_CACHE:
        return Freshness.STALE_CACHE
    if freshness is Freshness.RECENT_CACHE:
        if session is MarketSession.CLOSED and age > timedelta(hours=4):
            return Freshness.HISTORICAL_ONLY
        return Freshness.RECENT_CACHE
    if session is MarketSession.CLOSED:
        if age <= timedelta(hours=4):
            return Freshness.RECENT_CACHE
        return Freshness.HISTORICAL_ONLY
    if freshness is Freshness.REALTIME and age <= timedelta(minutes=2):
        return Freshness.REALTIME
    if age <= timedelta(minutes=20):
        return Freshness.DELAYED
    if age <= timedelta(hours=4):
        return Freshness.STALE_CACHE
    return Freshness.HISTORICAL_ONLY


def _news_freshness(freshness: Freshness, age: timedelta) -> Freshness:
    if age <= timedelta(hours=24):
        return freshness
    if age <= timedelta(days=3):
        return Freshness.RECENT_CACHE
    return Freshness.STALE_CACHE


def _generic_freshness(freshness: Freshness, age: timedelta) -> Freshness:
    if age <= timedelta(minutes=30):
        return freshness
    if age <= timedelta(hours=4):
        return Freshness.RECENT_CACHE
    return Freshness.STALE_CACHE


def _latest_candle_timestamp(data: object) -> str | None:
    if not isinstance(data, list):
        return None

    parsed = [
        (timestamp, value)
        for item in data
        if isinstance((value := getattr(item, "timestamp", None)), str)
        and (timestamp := parse_timestamp_to_eastern(value)) is not None
    ]
    if not parsed:
        return None
    return max(parsed, key=lambda item: item[0])[1]
