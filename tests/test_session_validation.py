from __future__ import annotations

import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_market_workstation.market_session import EASTERN  # noqa: E402
from ai_market_workstation.models import (  # noqa: E402
    Candle,
    PortfolioQuestionKind,
)
from ai_market_workstation.session_validation import (  # noqa: E402
    latest_session_timestamp,
    validate_session_data,
)


class SessionValidationTests(unittest.TestCase):
    def test_current_date_premarket_is_usable(self) -> None:
        result = validate_session_data(
            "2026-06-22T12:00:00+00:00",
            PortfolioQuestionKind.PREMARKET,
            now=datetime(2026, 6, 22, 8, 30, tzinfo=EASTERN),
        )

        self.assertTrue(result.usable)
        self.assertTrue(result.date_matches)
        self.assertEqual(result.requested_market_date_et, "2026-06-22")
        self.assertEqual(result.observed_market_date_et, "2026-06-22")

    def test_old_premarket_fails_closed(self) -> None:
        result = validate_session_data(
            "2026-06-18T12:00:00+00:00",
            PortfolioQuestionKind.PREMARKET,
            now=datetime(2026, 6, 22, 8, 30, tzinfo=EASTERN),
        )

        self.assertFalse(result.usable)
        self.assertFalse(result.date_matches)
        self.assertIn("2026-06-18", result.reason)
        self.assertIn("not 2026-06-22", result.reason)

    def test_premarket_before_open_is_not_started(self) -> None:
        result = validate_session_data(
            "2026-06-18T12:00:00+00:00",
            PortfolioQuestionKind.PREMARKET,
            now=datetime(2026, 6, 22, 3, 30, tzinfo=EASTERN),
        )

        self.assertFalse(result.usable)
        self.assertFalse(result.session_started)
        self.assertIn("has not begun", result.reason)

    def test_missing_and_malformed_timestamps_fail_closed(self) -> None:
        now = datetime(2026, 6, 22, 8, 30, tzinfo=EASTERN)

        missing = validate_session_data(
            None,
            PortfolioQuestionKind.PREMARKET,
            now=now,
        )
        malformed = validate_session_data(
            "not-a-timestamp",
            PortfolioQuestionKind.PREMARKET,
            now=now,
        )

        self.assertFalse(missing.usable)
        self.assertFalse(malformed.usable)
        self.assertIn("unavailable", missing.reason)
        self.assertIn("could not be parsed", malformed.reason)

    def test_weekend_fails_closed(self) -> None:
        result = validate_session_data(
            "2026-06-21T12:00:00+00:00",
            PortfolioQuestionKind.PREMARKET,
            now=datetime(2026, 6, 21, 8, 30, tzinfo=EASTERN),
        )

        self.assertFalse(result.usable)
        self.assertFalse(result.session_started)
        self.assertIn("weekend", result.reason)

    def test_wrong_session_timestamp_fails_closed(self) -> None:
        result = validate_session_data(
            "2026-06-22T14:00:00+00:00",
            PortfolioQuestionKind.PREMARKET,
            now=datetime(2026, 6, 22, 10, 30, tzinfo=EASTERN),
        )

        self.assertFalse(result.usable)
        self.assertIn("not premarket", result.reason)

    def test_latest_session_timestamp_selects_requested_session(self) -> None:
        candles = [
            Candle(
                "TEST",
                "5 mins",
                "2026-06-22T12:00:00+00:00",
                100.0,
                101.0,
                99.0,
                100.5,
                1000,
                True,
            ),
            Candle(
                "TEST",
                "5 mins",
                "2026-06-22T20:30:00+00:00",
                100.5,
                102.0,
                100.0,
                101.5,
                1200,
                True,
            ),
        ]

        self.assertEqual(
            latest_session_timestamp(candles, PortfolioQuestionKind.PREMARKET),
            "2026-06-22T12:00:00+00:00",
        )
        self.assertEqual(
            latest_session_timestamp(candles, PortfolioQuestionKind.AFTER_HOURS),
            "2026-06-22T20:30:00+00:00",
        )


if __name__ == "__main__":
    unittest.main()
