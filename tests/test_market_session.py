from __future__ import annotations

import sys
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_market_workstation.market_session import (  # noqa: E402
    EASTERN,
    MarketSession,
    age_aware_freshness,
    apply_age_aware_freshness,
    classify_et_time,
    format_israel_time,
    session_for_timestamp,
)
from ai_market_workstation.models import (  # noqa: E402
    Candle,
    CostTier,
    Freshness,
    ProviderCapability,
    ProviderResult,
)


class MarketSessionTests(unittest.TestCase):
    def test_session_boundaries_use_equity_hours(self) -> None:
        cases = (
            (datetime(2026, 5, 13, 3, 59, tzinfo=EASTERN), MarketSession.CLOSED),
            (datetime(2026, 5, 13, 4, 0, tzinfo=EASTERN), MarketSession.PREMARKET),
            (datetime(2026, 5, 13, 9, 29, tzinfo=EASTERN), MarketSession.PREMARKET),
            (datetime(2026, 5, 13, 9, 30, tzinfo=EASTERN), MarketSession.REGULAR),
            (datetime(2026, 5, 13, 15, 59, tzinfo=EASTERN), MarketSession.REGULAR),
            (datetime(2026, 5, 13, 16, 0, tzinfo=EASTERN), MarketSession.AFTER_HOURS),
            (datetime(2026, 5, 13, 19, 59, tzinfo=EASTERN), MarketSession.AFTER_HOURS),
            (datetime(2026, 5, 13, 20, 0, tzinfo=EASTERN), MarketSession.CLOSED),
        )

        for value, expected in cases:
            with self.subTest(value=value):
                self.assertIs(classify_et_time(value), expected)

    def test_weekends_are_closed(self) -> None:
        cases = (
            (datetime(2026, 6, 13, 10, 0, tzinfo=EASTERN), MarketSession.CLOSED),
            (datetime(2026, 6, 13, 13, 15, tzinfo=EASTERN), MarketSession.CLOSED),
            (datetime(2026, 6, 14, 10, 0, tzinfo=EASTERN), MarketSession.CLOSED),
        )

        for value, expected in cases:
            with self.subTest(value=value):
                self.assertIs(classify_et_time(value), expected)

    def test_friday_regular_hours_still_classify_regular(self) -> None:
        self.assertIs(classify_et_time(datetime(2026, 6, 12, 10, 0, tzinfo=EASTERN)), MarketSession.REGULAR)

    def test_yahoo_utc_timestamps_are_normalized_to_eastern(self) -> None:
        self.assertIs(session_for_timestamp("2026-05-12T13:30:00+00:00"), MarketSession.REGULAR)
        self.assertIs(session_for_timestamp("2026-05-12T17:00:00+00:00"), MarketSession.REGULAR)
        self.assertIs(session_for_timestamp("2026-05-12T20:00:00+00:00"), MarketSession.AFTER_HOURS)
        self.assertIs(session_for_timestamp("2026-05-12T23:59:00+00:00"), MarketSession.AFTER_HOURS)

    def test_invalid_timestamp_fails_closed(self) -> None:
        self.assertIs(session_for_timestamp("not-a-timestamp"), MarketSession.CLOSED)

    def test_age_aware_freshness_marks_old_quote_stale(self) -> None:
        now = datetime(2026, 5, 13, 10, 0, tzinfo=EASTERN)
        stale = age_aware_freshness(
            Freshness.DELAYED,
            "2026-05-12T20:00:00+00:00",
            ProviderCapability.QUOTE,
            now=now,
        )
        recent = age_aware_freshness(
            Freshness.DELAYED,
            "2026-05-13T13:45:00+00:00",
            ProviderCapability.QUOTE,
            now=now,
        )
        current_candles = age_aware_freshness(
            Freshness.HISTORICAL_ONLY,
            "2026-05-13T13:55:00+00:00",
            ProviderCapability.CANDLES,
            now=now,
        )
        stale_candles = age_aware_freshness(
            Freshness.HISTORICAL_ONLY,
            "2026-05-13T13:30:00+00:00",
            ProviderCapability.CANDLES,
            now=now,
        )
        historical_candles = age_aware_freshness(
            Freshness.HISTORICAL_ONLY,
            "2026-05-12T20:00:00+00:00",
            ProviderCapability.CANDLES,
            now=now,
        )

        self.assertIs(stale, Freshness.STALE_CACHE)
        self.assertIs(recent, Freshness.DELAYED)
        self.assertIs(current_candles, Freshness.DELAYED)
        self.assertIs(stale_candles, Freshness.STALE_CACHE)
        self.assertIs(historical_candles, Freshness.HISTORICAL_ONLY)

    def test_candle_freshness_uses_latest_bar_not_retrieval_timestamp(self) -> None:
        result = ProviderResult(
            provider="fixture",
            capability=ProviderCapability.CANDLES,
            data=[
                Candle(
                    "INTC",
                    "5 mins",
                    "2026-05-13T13:30:00+00:00",
                    100.0,
                    101.0,
                    99.0,
                    100.5,
                    1000,
                    True,
                )
            ],
            timestamp="2026-05-13T14:00:00+00:00",
            freshness=Freshness.HISTORICAL_ONLY,
            latency_ms=1,
            cost_tier=CostTier.PREMIUM_LOCAL,
            cached=False,
        )

        adjusted = apply_age_aware_freshness(
            result,
            now=datetime(2026, 5, 13, 10, 0, tzinfo=EASTERN),
        )

        self.assertEqual(adjusted.timestamp, "2026-05-13T13:30:00+00:00")
        self.assertIs(adjusted.freshness, Freshness.STALE_CACHE)

    def test_unparseable_candle_timestamps_fail_closed(self) -> None:
        result = ProviderResult(
            provider="fixture",
            capability=ProviderCapability.CANDLES,
            data=[
                Candle(
                    "INTC",
                    "5 mins",
                    "not-a-timestamp",
                    100.0,
                    101.0,
                    99.0,
                    100.5,
                    1000,
                    True,
                )
            ],
            timestamp="2026-05-13T14:00:00+00:00",
            freshness=Freshness.HISTORICAL_ONLY,
            latency_ms=1,
            cost_tier=CostTier.PREMIUM_LOCAL,
            cached=False,
        )

        adjusted = apply_age_aware_freshness(
            result,
            now=datetime(2026, 5, 13, 10, 0, tzinfo=EASTERN),
        )

        self.assertIs(adjusted.freshness, Freshness.STALE_CACHE)

    def test_formats_provider_timestamp_as_israel_time(self) -> None:
        formatted = format_israel_time("2026-06-12T12:15:00+00:00")

        self.assertEqual(formatted, "2026-06-12 15:15:00 IDT")


if __name__ == "__main__":
    unittest.main()
