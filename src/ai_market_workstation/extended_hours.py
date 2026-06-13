"""Basic extended-hours analysis."""

from __future__ import annotations

from ai_market_workstation.models import Candle, ExtendedHoursSummary
from ai_market_workstation.market_session import MarketSession, session_for_timestamp


def analyze_extended_hours(candles: list[Candle] | None) -> ExtendedHoursSummary:
    if not candles:
        return ExtendedHoursSummary(False, False, False, None, None, None, False, "No candles available.")

    premarket = [candle for candle in candles if _session(candle.timestamp) == "premarket"]
    regular = [candle for candle in candles if _session(candle.timestamp) == "regular"]
    after_hours = [candle for candle in candles if _session(candle.timestamp) == "after_hours"]
    overnight = premarket + after_hours

    gap_pct = None
    if premarket and regular and regular[0].open:
        gap_pct = ((premarket[0].open - regular[0].open) / regular[0].open) * 100
    elif overnight and candles[0].open:
        gap_pct = ((overnight[0].open - candles[0].open) / candles[0].open) * 100

    support = min((candle.low for candle in overnight), default=None)
    resistance = max((candle.high for candle in overnight), default=None)
    abnormal = bool(gap_pct is not None and abs(gap_pct) >= 2.0)

    parts = []
    if premarket:
        parts.append("premarket activity detected")
    if after_hours:
        parts.append("after-hours activity detected")
    if regular:
        parts.append("regular-session candles detected")
    if gap_pct is not None:
        parts.append(f"overnight gap {gap_pct:+.2f}%")
    if abnormal:
        parts.append("overnight move is abnormal")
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
