"""Basic extended-hours analysis."""

from __future__ import annotations

import math

from ai_market_workstation.models import Candle, ExtendedHoursSummary
from ai_market_workstation.market_session import MarketSession, parse_timestamp_to_eastern, session_for_timestamp


def analyze_extended_hours(
    candles: list[Candle] | None,
    *,
    prior_session_comparison_close: float | None = None,
) -> ExtendedHoursSummary:
    if not candles:
        return ExtendedHoursSummary(
            premarket_detected=False,
            after_hours_detected=False,
            regular_detected=False,
            overnight_gap_pct=None,
            overnight_support=None,
            overnight_resistance=None,
            abnormal_move=False,
            note="No candles available.",
            prior_session_comparison_close=_positive_number(prior_session_comparison_close),
        )

    premarket_entries = sorted(
        (
            (parsed, candle)
            for candle in candles
            if _session(candle.timestamp) == "premarket"
            if (parsed := parse_timestamp_to_eastern(candle.timestamp)) is not None
        ),
        key=lambda item: item[0],
    )
    target_premarket_date = premarket_entries[-1][0].date() if premarket_entries else None
    premarket = [
        candle
        for parsed, candle in premarket_entries
        if target_premarket_date is not None and parsed.date() == target_premarket_date
    ]
    regular = [candle for candle in candles if _session(candle.timestamp) == "regular"]
    after_hours = [candle for candle in candles if _session(candle.timestamp) == "after_hours"]
    overnight = premarket + after_hours

    comparison_close = _positive_number(prior_session_comparison_close)
    premarket_price = _positive_number(premarket[-1].close) if premarket else None
    premarket_price_timestamp = premarket[-1].timestamp if premarket_price is not None else None
    premarket_change_pct = _change_pct(premarket_price, comparison_close)
    gap_pct = _change_pct(_positive_number(premarket[0].open) if premarket else None, comparison_close)

    support = min((candle.low for candle in overnight), default=None)
    resistance = max((candle.high for candle in overnight), default=None)
    abnormal = bool(premarket_change_pct is not None and abs(premarket_change_pct) >= 2.0)

    parts = []
    if premarket:
        parts.append("premarket activity detected")
    if after_hours:
        parts.append("after-hours activity detected")
    if regular:
        parts.append("regular-session candles detected")
    if premarket_change_pct is not None:
        parts.append(
            "premarket change vs prior-session comparison close "
            f"{premarket_change_pct:+.2f}%"
        )
    elif premarket:
        parts.append("premarket change vs prior-session comparison close unavailable")
    if gap_pct is not None:
        parts.append(f"overnight gap {gap_pct:+.2f}%")
    if abnormal:
        parts.append("premarket move is abnormal")
    note = "; ".join(parts) if parts else "No clear extended-hours activity detected."

    return ExtendedHoursSummary(
        premarket_detected=bool(premarket),
        after_hours_detected=bool(after_hours),
        regular_detected=bool(regular),
        overnight_gap_pct=gap_pct,
        overnight_support=support,
        overnight_resistance=resistance,
        abnormal_move=abnormal,
        note=note,
        prior_session_comparison_close=comparison_close,
        premarket_price=premarket_price,
        premarket_price_timestamp=premarket_price_timestamp,
        premarket_change_pct=premarket_change_pct,
    )


def _session(timestamp: str) -> str:
    session = session_for_timestamp(timestamp)
    if session is MarketSession.PREMARKET:
        return "premarket"
    if session is MarketSession.AFTER_HOURS:
        return "after_hours"
    if session is MarketSession.CLOSED:
        return "closed"
    return "regular"


def _positive_number(value: float | None) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and number > 0 else None


def _change_pct(price: float | None, comparison_close: float | None) -> float | None:
    if price is None or comparison_close is None:
        return None
    return ((price - comparison_close) / comparison_close) * 100
