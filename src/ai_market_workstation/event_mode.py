"""Event Mode MVP: single-symbol incident briefing over existing engines.

This module intentionally does not add providers, scoring, scanning, alerts, or
new market intelligence. It formats already-available Today, analysis, and
MV-TIC state into a compact incident view.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Callable

from ai_market_workstation.confidence_wording import (
    compress_trader_limitations,
    format_read_quality,
    format_trader_confidence_limits,
    trader_limitations,
    trader_provider_label,
)
from ai_market_workstation.market_session import (
    MarketSession,
    current_market_session,
)
from ai_market_workstation.models import AnalysisResult, Freshness
from ai_market_workstation.response import freshness_label
from ai_market_workstation.safety import (
    assert_safe_response,
    validate_trade_intel_text,
)
from ai_market_workstation.today import TodayResult, today_session_ttl
from ai_market_workstation.trade_intel import (
    CatalystKind,
    SetupStatus,
    TradeIntelResult,
    VolumeState,
)


@dataclass(frozen=True)
class EventModeResult:
    symbol: str
    answer: str
    what_happened: tuple[str, ...]
    why_it_matters: tuple[str, ...]
    setup_read: tuple[str, ...]
    confidence: str
    limitations: tuple[str, ...]
    recheck: tuple[str, ...]
    advisory: str = "Research context, not an instruction to trade."


@dataclass(frozen=True)
class EventSessionEntry:
    result: EventModeResult
    generated_at: datetime
    market_session: MarketSession


@dataclass(frozen=True)
class EventSessionLookup:
    state: str
    entry: EventSessionEntry | None
    age_seconds: int
    stale_reason: str = ""

    @property
    def result(self) -> EventModeResult | None:
        return None if self.entry is None else self.entry.result

    @property
    def age_minutes(self) -> int:
        return max(0, self.age_seconds // 60)

    @property
    def warm(self) -> bool:
        return self.state == "warm"

    @property
    def stale(self) -> bool:
        return self.state == "stale"


class EventSessionCache:
    """Short-lived local in-process cache for Event Mode follow-ups."""

    def __init__(
        self,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))
        self._entries: dict[tuple[str, ...], EventSessionEntry] = {}
        self._latest_key: tuple[str, ...] | None = None

    def get(self, key: tuple[str, ...]) -> EventSessionLookup:
        entry = self._entries.get(key)
        if entry is None:
            return EventSessionLookup(state="missing", entry=None, age_seconds=0)
        return self._lookup(entry)

    def latest(self) -> EventSessionLookup:
        if self._latest_key is None:
            return EventSessionLookup(state="missing", entry=None, age_seconds=0)
        return self.get(self._latest_key)

    def store(
        self,
        key: tuple[str, ...],
        result: EventModeResult,
    ) -> EventSessionEntry:
        now = _aware_utc(self._clock())
        entry = EventSessionEntry(
            result=result,
            generated_at=now,
            market_session=current_market_session(now).session,
        )
        self._entries[key] = entry
        self._latest_key = key
        return entry

    def clear(self) -> None:
        self._entries.clear()
        self._latest_key = None

    def _lookup(self, entry: EventSessionEntry) -> EventSessionLookup:
        now = _aware_utc(self._clock())
        generated_at = _aware_utc(entry.generated_at)
        age = now - generated_at
        if age < timedelta(0):
            age = timedelta(0)
        age_seconds = int(age.total_seconds())
        current = current_market_session(now)
        if current.session is not entry.market_session:
            return EventSessionLookup(
                state="stale",
                entry=entry,
                age_seconds=age_seconds,
                stale_reason="market session changed",
            )
        ttl = today_session_ttl(now)
        if age > ttl:
            return EventSessionLookup(
                state="stale",
                entry=entry,
                age_seconds=age_seconds,
                stale_reason=f"older than the {int(ttl.total_seconds() // 60)} minute event warm window",
            )
        return EventSessionLookup(state="warm", entry=entry, age_seconds=age_seconds)


def build_event_from_today(
    result: TodayResult,
    question: str,
    symbol: str,
) -> EventModeResult | None:
    """Build an event briefing from cached Today priority state if sufficient."""

    priority = _today_priority_for_symbol(result, symbol)
    if priority is None:
        return None
    clean_symbol = symbol.upper()
    setup_failed = _contains_setup_failure(priority)
    setup_revived = "revived" in priority.lower()
    return EventModeResult(
        symbol=clean_symbol,
        answer=_today_answer(question, clean_symbol, priority, setup_failed, setup_revived),
        what_happened=(
            _today_text(priority),
            "This came from the warm Today briefing; no live refresh was run.",
        ),
        why_it_matters=(
            f"{clean_symbol} is currently in the cached Today top priorities.",
        ),
        setup_read=_today_setup_read(question, clean_symbol, priority, setup_failed, setup_revived),
        confidence=_today_text(result.confidence),
        limitations=tuple(_today_text(item) for item in result.limitations),
        recheck=(
            f"Recheck {clean_symbol} against the cached Today priority evidence.",
            "Refresh Today or run a direct symbol event if the market state may have changed.",
        ),
        advisory=result.advisory,
    )


def analyze_event_from_analysis(
    question: str,
    analysis: AnalysisResult,
    trade_intel: TradeIntelResult,
) -> EventModeResult:
    """Project existing analysis and MV-TIC output into an event briefing."""

    symbol = analysis.symbol.upper()
    return EventModeResult(
        symbol=symbol,
        answer=_fresh_answer(question, analysis, trade_intel),
        what_happened=_fresh_what_happened(analysis, trade_intel),
        why_it_matters=_fresh_why_it_matters(analysis, trade_intel),
        setup_read=_fresh_setup_read(question, trade_intel),
        confidence=_fresh_confidence(analysis, trade_intel),
        limitations=_fresh_limitations(analysis, trade_intel),
        recheck=_fresh_recheck(question, analysis, trade_intel),
        advisory="Research context, not an instruction to trade.",
    )


def unavailable_event_result(
    question: str,
    *,
    symbol: str | None = None,
    reason: str = "A single event symbol could not be identified.",
) -> EventModeResult:
    clean_symbol = (symbol or "UNKNOWN").upper()
    return EventModeResult(
        symbol=clean_symbol,
        answer=f"Event briefing is unavailable for {clean_symbol}: {_sentence(reason)}",
        what_happened=(
            "No reliable single-symbol event context is available.",
        ),
        why_it_matters=(
            "Event Mode requires a clear symbol or a warm prior event context.",
        ),
        setup_read=(
            "Setup read is unavailable.",
        ),
        confidence="Event confidence is unavailable.",
        limitations=(
            reason,
        ),
        recheck=(
            "Ask with a specific symbol, for example: What happened to DRAM?",
        ),
    )


def format_event_mode(result: EventModeResult) -> str:
    sections = {
        "Answer": result.answer,
        "What happened": _format_lines(result.what_happened),
        "Why it matters": _format_lines(result.why_it_matters),
        "Setup read": _format_lines(result.setup_read),
        "Confidence": result.confidence,
        "Limitations": _format_lines(
            compress_trader_limitations(result.limitations),
            empty="No major limitations were reported.",
        ),
        "Recheck": _format_lines(result.recheck),
        "Advisory": result.advisory,
    }
    rendered = "\n\n".join(_render_section(title, body) for title, body in sections.items())
    assert_safe_response(sections)
    validate_trade_intel_text(rendered)
    return rendered


def format_event_mode_with_disclosure(
    result: EventModeResult,
    disclosure: str,
) -> str:
    rendered = format_event_mode(result)
    output = rendered.replace("Answer: ", f"Answer: {_sentence(disclosure)}\n", 1)
    validate_trade_intel_text(output)
    return output


def format_event_mode_follow_up(
    result: EventModeResult,
    question: str,
    disclosure: str,
) -> str:
    """Render a focused Event answer from cached state without recomputing it."""

    focus = _event_follow_up_focus(question.lower())
    if focus is None:
        return format_event_mode_with_disclosure(result, disclosure)

    sections = _focused_event_sections(result, focus)
    rendered_sections = {
        **sections,
        "Advisory": result.advisory,
    }
    rendered_sections = {
        **rendered_sections,
        "Answer": f"{_sentence(disclosure)}\n{rendered_sections['Answer']}",
    }
    rendered = "\n\n".join(
        _render_section(title, body)
        for title, body in rendered_sections.items()
    )
    assert_safe_response(rendered_sections)
    validate_trade_intel_text(rendered)
    return rendered


def format_stale_event_session(age_minutes: int) -> str:
    result = unavailable_event_result(
        "event follow-up",
        reason=(
            f"Warm Event Mode state is stale ({age_minutes} minutes old). "
            "Ask the event question again for the latest state."
        ),
    )
    return format_event_mode(result)


def _today_priority_for_symbol(result: TodayResult, symbol: str) -> str | None:
    target = symbol.upper()
    return next(
        (
            priority
            for priority in result.top_priorities
            if _priority_symbol(priority) == target
        ),
        None,
    )


def _today_answer(
    question: str,
    symbol: str,
    priority: str,
    setup_failed: bool,
    setup_revived: bool,
) -> str:
    lowered = question.lower()
    if _asks_setup_break(lowered):
        if setup_failed:
            return f"{symbol}'s setup is flagged as failed in cached Today state."
        return f"No setup failure is confirmed for {symbol} in cached Today state."
    if _asks_revive(lowered):
        if setup_revived:
            return f"{symbol} is flagged as revived in cached Today state."
        return f"No setup revival is confirmed for {symbol} in cached Today state."
    return f"{symbol} is in the cached Today priorities: {_strip_symbol_prefix(symbol, priority)}"


def _today_setup_read(
    question: str,
    symbol: str,
    priority: str,
    setup_failed: bool,
    setup_revived: bool,
) -> tuple[str, ...]:
    lowered = question.lower()
    if _asks_setup_break(lowered):
        if setup_failed:
            return (f"{symbol}: setup failure is present in cached Today evidence.",)
        return (f"{symbol}: no cached setup failure is confirmed.", _today_text(priority))
    if _asks_revive(lowered):
        if setup_revived:
            return (f"{symbol}: setup revival is present in cached Today evidence.",)
        return (f"{symbol}: no cached setup revival is confirmed.", _today_text(priority))
    return (_today_text(priority),)


def _fresh_answer(
    question: str,
    analysis: AnalysisResult,
    trade_intel: TradeIntelResult,
) -> str:
    symbol = analysis.symbol.upper()
    lowered = question.lower()
    setup = trade_intel.setup
    if _asks_setup_break(lowered):
        if setup.status is SetupStatus.FAILED:
            return f"{symbol}'s setup is classified as failed under the current observed structure."
        if setup.status is SetupStatus.UNAVAILABLE:
            return f"{symbol} setup failure cannot be assessed because setup data is unavailable."
        return f"No setup failure is confirmed for {symbol}; current setup status is {setup.status.value.replace('_', ' ')}."
    if _asks_revive(lowered):
        return (
            f"{symbol} revival cannot be confirmed without a comparable prior Today state; "
            f"current setup status is {setup.status.value.replace('_', ' ')}."
        )
    if _asks_serious(lowered):
        if _is_data_limited(analysis, trade_intel):
            return f"{symbol} is worth rechecking, but the move is data-limited."
        if analysis.is_held or trade_intel.session_context.abnormal_move:
            return f"{symbol} is worth rechecking based on current event evidence."
        return f"{symbol} does not show enough supported event evidence to call the move serious."
    return f"{symbol} event read is available from current price, session, catalyst, and setup context."


def _fresh_what_happened(
    analysis: AnalysisResult,
    trade_intel: TradeIntelResult,
) -> tuple[str, ...]:
    lines: list[str] = []
    quote = analysis.data_status.price
    if quote.available and quote.data is not None:
        lines.append(
            "Price snapshot is available from "
            f"{trader_provider_label(quote.provider)}; freshness is {freshness_label(quote.freshness)}."
        )
    else:
        lines.append("Current price move cannot be validated because price data is unavailable.")

    session = trade_intel.session_context
    if session.abnormal_move is True:
        lines.append("Session context flags an abnormal move.")
    elif session.abnormal_move is False:
        lines.append("Session context does not flag an abnormal move.")
    else:
        lines.append("Session abnormal-move context is unavailable.")
    if session.premarket_change_pct is not None:
        lines.append(f"Premarket move: {session.premarket_change_pct:+.1f}%.")

    catalyst = trade_intel.catalyst
    if catalyst.kind is CatalystKind.COMPANY_SPECIFIC:
        lines.append("Company-specific catalyst evidence is present.")
    elif catalyst.kind is CatalystKind.SECTOR_DRIVEN:
        lines.append("Available catalyst context appears sector-driven.")
    elif catalyst.kind in {CatalystKind.NONE_FOUND, CatalystKind.UNAVAILABLE}:
        lines.append("No reliable company-specific catalyst explanation is available.")
    else:
        lines.append("Only generic or weak catalyst context is available.")
    return tuple(lines)


def _fresh_why_it_matters(
    analysis: AnalysisResult,
    trade_intel: TradeIntelResult,
) -> tuple[str, ...]:
    lines: list[str] = []
    if analysis.is_held:
        if analysis.position is not None:
            exposure = (
                f"{analysis.position.concentration_pct:.1f}%"
                if analysis.position.concentration_pct > 0
                else "unavailable"
            )
            lines.append(
                f"{analysis.symbol} is held; portfolio exposure is {exposure}."
            )
        else:
            lines.append(f"{analysis.symbol} is marked as held, but position details are unavailable.")
    else:
        lines.append(f"{analysis.symbol} is not marked as a held position in current context.")

    setup = trade_intel.setup
    if setup.status is SetupStatus.FAILED:
        lines.append("The setup read is failed, so structure deserves recheck.")
    elif setup.status is SetupStatus.PENDING_CONFIRMATION:
        lines.append("The setup read is pending confirmation.")
    elif setup.status is SetupStatus.DEVELOPING:
        lines.append("The setup read is developing but not confirmed.")
    elif setup.status is SetupStatus.NO_CLEAR_SETUP:
        lines.append("No clear supported setup currently qualifies.")
    elif setup.status is SetupStatus.UNAVAILABLE:
        lines.append("Setup context is unavailable.")
    else:
        lines.append(f"Setup status is {setup.status.value.replace('_', ' ')}.")

    if _is_data_limited(analysis, trade_intel):
        lines.append("Data quality limits how strongly the event can be interpreted.")
    return tuple(lines)


def _fresh_setup_read(
    question: str,
    trade_intel: TradeIntelResult,
) -> tuple[str, ...]:
    setup = trade_intel.setup
    lines = [
        (
            f"Setup: {setup.kind.value}; status {setup.status.value.replace('_', ' ')}; "
            f"direction {setup.direction.value}."
        )
    ]
    if _asks_setup_break(question.lower()) and setup.status is not SetupStatus.FAILED:
        lines.append("No setup failure is confirmed by the current setup read.")
    if trade_intel.invalidation.derivation != "unavailable":
        lines.append(f"Invalidation context: {_sentence(trade_intel.invalidation.condition)}")
    else:
        lines.append("Invalidation context is unavailable.")
    if trade_intel.confirmation_needed:
        lines.append("Confirmation still needed: " + "; ".join(trade_intel.confirmation_needed) + ".")
    return tuple(lines)


def _fresh_confidence(
    analysis: AnalysisResult,
    trade_intel: TradeIntelResult,
) -> str:
    parts = [
        format_read_quality(
            trade_intel.confidence.final_score,
            trade_intel.confidence.band,
            (
                *analysis.confidence.caps_applied,
                *(
                    f"{cap.maximum_score}% maximum because {cap.reason}"
                    for cap in trade_intel.confidence.caps_applied
                ),
            ),
            context=(
                "Use this as an incident triage read; verify fresh price, "
                "volume, and catalyst evidence before treating the move as explained."
            ),
        ),
        f"Base analysis confidence: {analysis.confidence.final_score}% — {analysis.confidence.band}.",
    ]
    return " ".join(parts)


def _fresh_limitations(
    analysis: AnalysisResult,
    trade_intel: TradeIntelResult,
) -> tuple[str, ...]:
    limitations: list[str] = []
    limitations.extend(analysis.data_status.limitations)
    limitations.extend(analysis.confidence.caps_applied)
    limitations.extend(trade_intel.limitations)
    if not analysis.data_status.volume_reliable:
        limitations.append("Volume confirmation is incomplete or unreliable.")
    if analysis.data_status.price.freshness in {
        Freshness.STALE_CACHE,
        Freshness.HISTORICAL_ONLY,
        Freshness.UNAVAILABLE,
        Freshness.DELAYED,
    }:
        limitations.append(f"Price freshness is {analysis.data_status.price.freshness.value}.")
    if trade_intel.catalyst.kind is CatalystKind.UNAVAILABLE:
        limitations.append("Catalyst context is unavailable.")
    if not limitations:
        return ()
    return tuple(
        dict.fromkeys(_today_text(item) for item in compress_trader_limitations(limitations) if item)
    )


def _fresh_recheck(
    question: str,
    analysis: AnalysisResult,
    trade_intel: TradeIntelResult,
) -> tuple[str, ...]:
    symbol = analysis.symbol.upper()
    lines = [f"Recheck {symbol} chart against the setup read and session context."]
    if trade_intel.invalidation.derivation != "unavailable":
        lines.append(f"Review invalidation context: {_sentence(trade_intel.invalidation.condition)}")
    if trade_intel.volume_confirmation.state in {
        VolumeState.UNAVAILABLE,
        VolumeState.WEAK,
        VolumeState.CONTRADICTORY,
    }:
        lines.append("Verify volume quality before treating the move as confirmed.")
    if trade_intel.catalyst.kind in {CatalystKind.NONE_FOUND, CatalystKind.UNAVAILABLE}:
        lines.append("Check whether a fresh catalyst appears outside the current retrieved data.")
    return tuple(dict.fromkeys(lines))


def _event_follow_up_focus(lowered: str) -> str | None:
    if _asks_why_moving(lowered):
        return "why_moving"
    if _asks_serious(lowered):
        return "serious"
    if _asks_setup_break(lowered):
        return "setup_break"
    if _asks_revive(lowered):
        return "revived"
    return None


def _focused_event_sections(
    result: EventModeResult,
    focus: str,
) -> dict[str, str]:
    if focus == "why_moving":
        answer, evidence = _why_moving_answer_and_evidence(result)
    elif focus == "serious":
        answer, evidence = _serious_answer_and_evidence(result)
    elif focus == "setup_break":
        answer, evidence = _setup_break_answer_and_evidence(result)
    elif focus == "revived":
        answer, evidence = _revived_answer_and_evidence(result)
    else:  # pragma: no cover - guarded by _event_follow_up_focus.
        answer, evidence = result.answer, result.what_happened

    return {
        "Answer": answer,
        "Evidence": _format_lines(evidence, empty="No focused cached event evidence is available."),
        "Confidence": _today_text(result.confidence),
        "Limitations": _format_lines(
            tuple(_today_text(value) for value in compress_trader_limitations(result.limitations)),
            empty="No major limitations were reported.",
        ),
        "Recheck": _format_lines(result.recheck),
    }


def _why_moving_answer_and_evidence(
    result: EventModeResult,
) -> tuple[str, tuple[str, ...]]:
    evidence = _dedupe(
        _lines_matching(
            result.what_happened,
            (
                "abnormal move",
                "premarket move",
                "after-hours move",
                "session context",
                "catalyst",
                "price snapshot",
                "warm Today",
                "live refresh",
            ),
        )
        + _lines_matching(
            result.setup_read + result.why_it_matters,
            (
                "setup",
                "confirmation",
                "top priorities",
                "priority",
                "failed",
                "revived",
            ),
        )
    )
    has_catalyst = _contains_any(
        evidence,
        ("catalyst evidence is present", "appears sector-driven"),
    )
    has_move = _contains_any(evidence, ("flags an abnormal move",)) or (
        (move := _largest_percent_move(evidence)) is not None
        and abs(move) >= 3.0
    )
    has_setup = _has_positive_setup_evidence(evidence)
    if has_catalyst:
        answer = (
            f"{result.symbol} has catalyst evidence plus session/setup context, "
            "but confidence and limitations still matter."
        )
    elif has_move or has_setup:
        answer = (
            f"{result.symbol}'s move is supported by cached session/setup evidence, "
            "but no reliable catalyst explanation is confirmed."
        )
    else:
        answer = f"No supported explanation is currently available for {result.symbol}'s move."
    return answer, evidence


def _serious_answer_and_evidence(
    result: EventModeResult,
) -> tuple[str, tuple[str, ...]]:
    evidence = _dedupe(
        _lines_matching(
            result.what_happened + result.why_it_matters + result.setup_read,
            (
                "abnormal move",
                "premarket move",
                "after-hours move",
                "held",
                "top priorities",
                "priority",
                "failed",
                "pending confirmation",
                "near confirmation",
                "invalidation",
                "data quality",
            ),
        )
    )
    magnitude = _largest_percent_move(evidence)
    notable = (
        magnitude is not None
        and abs(magnitude) >= 3.0
        or _contains_any(evidence, ("abnormal move", "top priorities", "priority", "failed", "invalidation"))
    )
    data_limited = _contains_any(
        result.limitations + (result.confidence,),
        ("low confidence", "data quality", "fallback", "stale", "delayed", "unavailable", "incomplete"),
    )
    if notable and data_limited:
        answer = "The move appears notable, but there is not enough evidence to judge it confidently."
    elif notable:
        answer = "The move appears notable."
    elif evidence:
        answer = "The move currently appears limited."
    else:
        answer = "There is not enough evidence to judge the move confidently."
    return answer, evidence


def _setup_break_answer_and_evidence(
    result: EventModeResult,
) -> tuple[str, tuple[str, ...]]:
    evidence = _dedupe(
        _lines_matching(
            (result.answer,) + result.setup_read + result.what_happened,
            (
                "failed",
                "failure",
                "invalidated",
                "invalidation",
                "no setup failure",
                "no cached setup failure",
                "pending confirmation",
                "near confirmation",
                "developing",
                "unavailable",
            ),
        )
    )
    text = " ".join(evidence).lower()
    if any(term in text for term in ("classified as failed", "setup failure is present", "appears invalidated")):
        answer = "The setup appears invalidated."
    elif any(term in text for term in ("no setup failure", "no cached setup failure", "pending confirmation", "near confirmation", "developing")):
        answer = "No confirmed setup break is detected."
    else:
        answer = "There is insufficient evidence to determine whether the setup failed."
    return answer, evidence


def _revived_answer_and_evidence(
    result: EventModeResult,
) -> tuple[str, tuple[str, ...]]:
    evidence = _dedupe(
        _lines_matching(
            (result.answer,) + result.setup_read + result.what_happened + result.why_it_matters,
            (
                "revived",
                "revival",
                "recovering",
                "recovered",
                "near confirmation",
                "pending confirmation",
                "developing",
                "unavailable",
                "no cached setup revival",
                "no setup revival",
            ),
        )
    )
    text = " ".join(evidence).lower()
    if any(term in text for term in ("flagged as revived", "setup revival is present", "appears to be recovering")):
        answer = "The setup appears to be recovering."
    elif any(term in text for term in ("unavailable", "data-limited", "data limited")):
        answer = "Recovery cannot be confirmed."
    else:
        answer = "No meaningful recovery is currently supported."
    return answer, evidence


def _lines_matching(
    values: tuple[str, ...],
    needles: tuple[str, ...],
) -> tuple[str, ...]:
    return tuple(
        _today_text(value)
        for value in values
        if any(needle in value.lower() for needle in needles)
    )


def _contains_any(values: tuple[str, ...], needles: tuple[str, ...]) -> bool:
    text = " ".join(values).lower()
    return any(needle in text for needle in needles)


def _has_positive_setup_evidence(values: tuple[str, ...]) -> bool:
    text = " ".join(values).lower()
    if any(
        negative in text
        for negative in (
            "setup context is unavailable",
            "setup: none",
            "no clear setup",
            "no supported breakout",
            "no setup-specific confirmation",
        )
    ):
        return False
    return any(
        positive in text
        for positive in (
            "pending confirmation",
            "near confirmation",
            "developing",
            "failed",
            "revived",
            "top priorities",
            "priority",
            "invalidation",
        )
    )


def _largest_percent_move(values: tuple[str, ...]) -> float | None:
    matches = re.findall(r"([+-]?\d+(?:\.\d+)?)%", " ".join(values))
    if not matches:
        return None
    moves = tuple(float(value) for value in matches)
    return max(moves, key=lambda value: abs(value))


def _dedupe(values: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(value for value in values if value))


def _is_data_limited(
    analysis: AnalysisResult,
    trade_intel: TradeIntelResult,
) -> bool:
    return (
        not analysis.data_status.price.available
        or not analysis.data_status.volume_reliable
        or analysis.data_status.price.freshness
        in {Freshness.STALE_CACHE, Freshness.HISTORICAL_ONLY, Freshness.UNAVAILABLE}
        or bool(analysis.confidence.caps_applied)
        or bool(trade_intel.confidence.caps_applied)
    )


def _asks_setup_break(lowered: str) -> bool:
    return any(
        phrase in lowered
        for phrase in (
            "setup break",
            "setup broke",
            "setup failed",
            "did it break",
            "did it fail",
            "did the setup break",
            "did the setup fail",
        )
    )


def _asks_revive(lowered: str) -> bool:
    return "revive" in lowered or "revived" in lowered or "came back" in lowered


def _asks_why_moving(lowered: str) -> bool:
    return (
        "why is" in lowered
        and "moving" in lowered
    ) or lowered.strip(" ?.!") in {
        "why moving",
        "why is this moving",
        "why is it moving",
        "why is that moving",
    }


def _asks_serious(lowered: str) -> bool:
    return "serious" in lowered or "dangerous" in lowered or "material" in lowered


def _contains_setup_failure(text: str) -> bool:
    lowered = text.lower()
    return "failed setup" in lowered or "setup failed" in lowered


def _priority_symbol(priority: str) -> str:
    symbol, separator, _ = priority.partition(" — ")
    if separator:
        return symbol.strip().upper()
    return priority.split(" ", 1)[0].strip("—:,. ").upper()


def _strip_symbol_prefix(symbol: str, value: str) -> str:
    prefix = f"{symbol.upper()} — "
    clean = _today_text(value)
    if clean.upper().startswith(prefix.upper()):
        return clean[len(prefix):]
    return clean


def _today_text(value: str) -> str:
    return (
        value.replace("MV-TIC setup read", "setup read")
        .replace("MV-TIC setup:", "Setup read:")
        .replace("MV-TIC caps:", "Setup confidence blockers:")
        .replace("Analysis caps:", "Analysis confidence blockers:")
        .replace("current Daily Attention", "current attention scan")
        .replace("Daily State", "Today")
        .replace("Daily Attention", "current attention scan")
        .replace("MV-TIC", "setup read")
        .replace("setup read caps:", "setup confidence blockers:")
        .replace("PI-1", "portfolio context")
        .replace("PI-2", "stored portfolio history")
        .replace("PI-3", "portfolio review")
        .replace("material transition(s)", "material change(s)")
        .replace("material transitions", "material changes")
        .replace("transitions were inferred", "changes were inferred")
        .replace("current current attention scan", "current attention scan")
    )


def _format_lines(
    values: tuple[str, ...],
    *,
    empty: str = "",
) -> str:
    if not values:
        return empty
    if len(values) == 1:
        return values[0]
    return "\n".join(f"- {value}" for value in values)


def _render_section(title: str, body: str) -> str:
    if title == "Answer":
        return f"{title}: {body}"
    if "\n" in body or body.startswith("- "):
        return f"{title}:\n{body}"
    return f"{title}: {body}"


def _sentence(value: str) -> str:
    clean = " ".join(value.split())
    if not clean:
        return ""
    return clean if clean.endswith((".", "!", "?")) else clean + "."


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
