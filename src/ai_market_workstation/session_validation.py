"""Fail-closed current-date validation for portfolio session reporting."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Iterable

from ai_market_workstation.market_session import (
    PREMARKET_OPEN,
    REGULAR_CLOSE,
    MarketSession,
    classify_et_time,
    parse_timestamp_to_eastern,
    to_eastern,
)
from ai_market_workstation.models import Candle, PortfolioQuestionKind


@dataclass(frozen=True)
class SessionDataValidation:
    requested_market_date_et: str
    observed_market_date_et: str | None
    date_matches: bool
    session_started: bool | None
    usable: bool
    reason: str


def validate_session_data(
    timestamp: str | None,
    requested_session: PortfolioQuestionKind,
    *,
    now: datetime | None = None,
) -> SessionDataValidation:
    """Validate that one observed session timestamp belongs to the current ET date."""

    current = to_eastern(now or datetime.now(UTC))
    requested_date = current.date().isoformat()
    session_started = _session_started(requested_session, current)
    parsed = parse_timestamp_to_eastern(timestamp)
    observed_date = parsed.date().isoformat() if parsed is not None else None

    if current.weekday() >= 5:
        return SessionDataValidation(
            requested_market_date_et=requested_date,
            observed_market_date_et=observed_date,
            date_matches=observed_date == requested_date,
            session_started=False,
            usable=False,
            reason=(
                f"{_session_label(requested_session).capitalize()} current-date "
                f"validation is unavailable because {requested_date} is a weekend."
            ),
        )

    if session_started is False:
        return SessionDataValidation(
            requested_market_date_et=requested_date,
            observed_market_date_et=observed_date,
            date_matches=observed_date == requested_date,
            session_started=False,
            usable=False,
            reason=(
                f"{_session_label(requested_session).capitalize()} has not begun "
                f"for {requested_date}."
            ),
        )

    if timestamp is None:
        return SessionDataValidation(
            requested_market_date_et=requested_date,
            observed_market_date_et=None,
            date_matches=False,
            session_started=session_started,
            usable=False,
            reason=(
                f"{_session_label(requested_session).capitalize()} timestamp is "
                "unavailable; current-date context cannot be verified."
            ),
        )

    if parsed is None:
        return SessionDataValidation(
            requested_market_date_et=requested_date,
            observed_market_date_et=None,
            date_matches=False,
            session_started=session_started,
            usable=False,
            reason=(
                f"{_session_label(requested_session).capitalize()} timestamp could "
                "not be parsed; current-date context cannot be verified."
            ),
        )

    expected_sessions = _expected_sessions(requested_session)
    observed_session = classify_et_time(parsed)
    if observed_session not in expected_sessions:
        return SessionDataValidation(
            requested_market_date_et=requested_date,
            observed_market_date_et=observed_date,
            date_matches=observed_date == requested_date,
            session_started=session_started,
            usable=False,
            reason=(
                f"Observed timestamp is {observed_session.value.replace('_', ' ')}, "
                f"not {_session_label(requested_session)}."
            ),
        )

    if observed_date != requested_date:
        return SessionDataValidation(
            requested_market_date_et=requested_date,
            observed_market_date_et=observed_date,
            date_matches=False,
            session_started=session_started,
            usable=False,
            reason=(
                f"Newest observed {_session_label(requested_session)} data is from "
                f"{observed_date}, not {requested_date}."
            ),
        )

    return SessionDataValidation(
        requested_market_date_et=requested_date,
        observed_market_date_et=observed_date,
        date_matches=True,
        session_started=session_started,
        usable=True,
        reason=(
            f"Observed {_session_label(requested_session)} data matches "
            f"{requested_date}."
        ),
    )


def latest_session_timestamp(
    candles: Iterable[Candle] | None,
    requested_session: PortfolioQuestionKind,
) -> str | None:
    """Return the latest parseable candle timestamp for the requested session."""

    expected_sessions = _expected_sessions(requested_session)
    candidates = [
        (parsed, candle.timestamp)
        for candle in candles or ()
        if (parsed := parse_timestamp_to_eastern(candle.timestamp)) is not None
        and classify_et_time(parsed) in expected_sessions
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda item: item[0])[1]


def _session_started(
    requested_session: PortfolioQuestionKind,
    current: datetime,
) -> bool | None:
    local_time = current.time()
    if requested_session is PortfolioQuestionKind.PREMARKET:
        return local_time >= PREMARKET_OPEN
    if requested_session is PortfolioQuestionKind.AFTER_HOURS:
        return local_time >= REGULAR_CLOSE
    if requested_session is PortfolioQuestionKind.EXTENDED_HOURS:
        return local_time >= PREMARKET_OPEN
    return None


def _expected_sessions(
    requested_session: PortfolioQuestionKind,
) -> frozenset[MarketSession]:
    if requested_session is PortfolioQuestionKind.PREMARKET:
        return frozenset({MarketSession.PREMARKET})
    if requested_session is PortfolioQuestionKind.AFTER_HOURS:
        return frozenset({MarketSession.AFTER_HOURS})
    return frozenset({MarketSession.PREMARKET, MarketSession.AFTER_HOURS})


def _session_label(requested_session: PortfolioQuestionKind) -> str:
    return requested_session.value.replace("_", "-")
