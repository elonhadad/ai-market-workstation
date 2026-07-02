"""Today Cockpit MVP orchestration over existing workstation engines.

This module intentionally does not add a new analysis engine, provider calls,
or scoring model. It projects the existing Daily State result into one compact
morning briefing surface.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Callable

from ai_market_workstation.analysis_session import (
    AnalysisSession,
    build_analysis_session_from_attention,
)
from ai_market_workstation.confidence_wording import (
    compress_trader_limitations,
    format_read_quality,
    trader_limitation,
)
from ai_market_workstation.confidence import confidence_band
from ai_market_workstation.daily_attention import AttentionLane, PortfolioHistoryReader
from ai_market_workstation.daily_state import (
    DAILY_STATE_TRANSITION_PRIORITY,
    DailyStateRepository,
    DailyStateResult,
    DailyStateSymbolSnapshot,
    DailyStateTransition,
    DailyStateTransitionType,
    analyze_daily_state,
)
from ai_market_workstation.market_session import (
    MarketSession,
    current_market_session,
)
from ai_market_workstation.safety import (
    assert_safe_response,
    validate_trade_intel_text,
)
from ai_market_workstation.trade_intel import SetupStatus


@dataclass(frozen=True)
class TodayResult:
    top_summary: tuple[str, ...]
    top_priorities: tuple[str, ...]
    changed_since_last_review: tuple[str, ...]
    confidence: str
    limitations: tuple[str, ...]
    advisory: str
    analysis_session: AnalysisSession | None = None


@dataclass(frozen=True)
class TodaySessionEntry:
    result: TodayResult
    generated_at: datetime
    market_session: MarketSession


@dataclass(frozen=True)
class TodaySessionLookup:
    state: str
    entry: TodaySessionEntry | None
    age_seconds: int
    stale_reason: str = ""

    @property
    def result(self) -> TodayResult | None:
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


class TodaySessionCache:
    """Short-lived local in-process cache for one Today assistant session."""

    def __init__(
        self,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))
        self._entries: dict[tuple[str, ...], TodaySessionEntry] = {}

    def get(self, key: tuple[str, ...]) -> TodaySessionLookup:
        entry = self._entries.get(key)
        if entry is None:
            return TodaySessionLookup(state="missing", entry=None, age_seconds=0)

        now = _aware_utc(self._clock())
        generated_at = _aware_utc(entry.generated_at)
        age = now - generated_at
        if age < timedelta(0):
            age = timedelta(0)
        age_seconds = int(age.total_seconds())
        current = current_market_session(now)
        if current.session is not entry.market_session:
            return TodaySessionLookup(
                state="stale",
                entry=entry,
                age_seconds=age_seconds,
                stale_reason="market session changed",
            )
        ttl = today_session_ttl(now)
        if age > ttl:
            return TodaySessionLookup(
                state="stale",
                entry=entry,
                age_seconds=age_seconds,
                stale_reason=f"older than the {int(ttl.total_seconds() // 60)} minute Today warm window",
            )
        return TodaySessionLookup(state="warm", entry=entry, age_seconds=age_seconds)

    def store(self, key: tuple[str, ...], result: TodayResult) -> TodaySessionEntry:
        now = _aware_utc(self._clock())
        session = current_market_session(now).session
        entry = TodaySessionEntry(
            result=result,
            generated_at=now,
            market_session=session,
        )
        self._entries[key] = entry
        return entry

    def clear(self) -> None:
        self._entries.clear()


@dataclass(frozen=True)
class _PriorityCandidate:
    symbol: str
    label: str
    evidence: str
    confidence_score: int | None
    confidence_band: str


_MAX_SUMMARY_LINES = 5
_MAX_PRIORITIES = 3
_MAX_CHANGED_LINES = 5
_MAX_LIMITATIONS = 3

_LANE_PRIORITY = {
    AttentionLane.FAILED_SETUP: 0,
    AttentionLane.PORTFOLIO_ATTENTION: 1,
    AttentionLane.NEAR_CONFIRMATION: 2,
    AttentionLane.DEVELOPING_SETUP: 3,
    AttentionLane.DATA_LIMITED: 4,
}

_TRANSITION_LABELS = {
    DailyStateTransitionType.NEWLY_DATA_LIMITED: "Newly data-limited",
    DailyStateTransitionType.FAILED: "Failed setup",
    DailyStateTransitionType.NO_LONGER_DATA_LIMITED: "Data recovered",
    DailyStateTransitionType.REVIVED: "Revived",
    DailyStateTransitionType.NEAR_CONFIRMATION: "Near confirmation",
    DailyStateTransitionType.WEAKER: "Weaker",
    DailyStateTransitionType.STRONGER: "Stronger",
    DailyStateTransitionType.UNCHANGED: "Unchanged",
}

_CAP_LABELS = {
    "baseline_unavailable": "no prior Today baseline",
    "baseline_scope_mismatch": "prior Today baseline scope mismatch",
    "current_daily_attention_unavailable": "current attention scan unavailable",
    "snapshot_persistence_failed": "Today snapshot persistence failed",
}


def today_session_ttl(now: datetime | None = None) -> timedelta:
    status = current_market_session(now)
    if status.session is MarketSession.PREMARKET:
        return timedelta(minutes=10)
    if status.session is MarketSession.AFTER_HOURS:
        return timedelta(minutes=10)
    if status.session is MarketSession.CLOSED:
        return timedelta(minutes=30)
    if status.session is MarketSession.REGULAR and status.current_time_et.time() >= time(15, 0):
        return timedelta(minutes=3)
    return timedelta(minutes=5)


def analyze_today(
    question: str,
    router,
    *,
    repository: DailyStateRepository | None = None,
    portfolio_history_store: PortfolioHistoryReader | None = None,
    symbols_config_path: str = "config/symbols.yaml",
    persist_current: bool = False,
) -> TodayResult:
    """Build the Today Cockpit MVP from the existing Daily State loop."""

    daily_state = analyze_daily_state(
        question,
        router,
        repository=repository,
        portfolio_history_store=portfolio_history_store,
        symbols_config_path=symbols_config_path,
        baseline="previous",
        persist_current=persist_current,
    )
    priorities = _top_priorities(daily_state)
    changed = _changed_since_last_review(daily_state)
    limitations = _limitations(daily_state)
    return TodayResult(
        top_summary=_top_summary(daily_state, priorities, changed),
        top_priorities=priorities,
        changed_since_last_review=changed,
        confidence=_confidence(daily_state),
        limitations=limitations,
        advisory=daily_state.advisory_note,
        analysis_session=(
            build_analysis_session_from_attention(daily_state.attention_result)
            if daily_state.attention_result is not None
            else None
        ),
    )


def format_today(result: TodayResult) -> str:
    """Render the one-screen Today Cockpit MVP."""

    sections = {
        "Answer": _format_lines(result.top_summary, bullet=False),
        "Top priorities": _format_lines(result.top_priorities, empty="None."),
        "Changed since last review": _format_lines(
            result.changed_since_last_review,
            empty="No change information is available.",
        ),
        "Confidence": result.confidence,
        "Limitations": _format_lines(
            result.limitations,
            empty="No limitations were reported.",
        ),
        "Advisory": result.advisory,
    }
    rendered = "\n\n".join(
        _render_section(title, body)
        for title, body in sections.items()
    )
    assert_safe_response(sections)
    validate_trade_intel_text(rendered)
    return rendered


def format_today_with_disclosure(result: TodayResult, disclosure: str) -> str:
    rendered = format_today(result)
    output = rendered.replace("Answer: ", f"Answer: {_sentence(disclosure)}\n", 1)
    validate_trade_intel_text(output)
    return output


def format_today_follow_up(
    result: TodayResult,
    query: str,
    disclosure: str,
) -> str:
    """Render a focused answer from cached Today state without recomputing it."""

    lowered = query.lower()
    if priority_rank := _priority_reference_rank(query):
        sections = _priority_reference_sections(result, priority_rank)
    elif symbol := _why_first_symbol(query):
        sections = _why_first_sections(result, symbol)
    elif _looks_like_confidence_follow_up(lowered):
        sections = _confidence_caps_sections(result)
    elif _looks_like_limitations_follow_up(lowered):
        sections = _limitations_sections(result)
    elif _looks_like_priority_list_follow_up(lowered):
        sections = _top_priority_sections(result)
    elif "what should i recheck" in lowered:
        sections = _recheck_sections(result)
    elif "what changed" in lowered:
        sections = _changed_sections(result)
    elif topic := _transition_topic(lowered):
        sections = _transition_topic_sections(result, topic)
    elif _looks_like_data_limited_follow_up(lowered):
        sections = _data_limited_sections(result)
    else:
        sections = _top_priority_sections(result)

    rendered_sections = {
        **sections,
        "Advisory": result.advisory,
    }
    answer = rendered_sections["Answer"]
    rendered_sections = {
        **rendered_sections,
        "Answer": f"{_sentence(disclosure)}\n{answer}",
    }
    rendered = "\n\n".join(
        _render_section(title, body)
        for title, body in rendered_sections.items()
    )
    assert_safe_response(rendered_sections)
    validate_trade_intel_text(rendered)
    return rendered


def format_stale_today_session(age_minutes: int) -> str:
    sections = {
        "Answer": (
            f"Today state is stale ({age_minutes} minutes old). "
            "Refresh Today for the latest state."
        ),
        "Top priorities": "Unavailable until Today is refreshed.",
        "Changed since last review": "Unavailable until Today is refreshed.",
        "Confidence": "Cached Today confidence is stale.",
        "Limitations": "Refresh Today for the latest state.",
        "Advisory": "Research context, not an instruction to trade.",
    }
    rendered = "\n\n".join(
        _render_section(title, body)
        for title, body in sections.items()
    )
    assert_safe_response(sections)
    validate_trade_intel_text(rendered)
    return rendered


def _top_summary(
    result: DailyStateResult,
    priorities: tuple[str, ...],
    changed: tuple[str, ...],
) -> tuple[str, ...]:
    snapshot = result.current_snapshot
    if snapshot is None or not snapshot.available:
        return (
            "Today is unavailable because the current portfolio/watchlist state could not be assembled.",
            "Change detection is unavailable.",
            "No review priority is reliable from the available data.",
        )

    material = _material_transitions(result)
    all_data_limited = _all_symbols_data_limited(snapshot.symbols)
    summary: list[str] = []
    if all_data_limited:
        summary.append(
            "No high-confidence attention candidate is available today."
        )
    elif material:
        summary.append(
            f"Today has {len(material)} material change(s) from the last comparable review."
        )
    elif priorities:
        summary.append("Today has current review priorities, but no material change was detected yet.")
    else:
        summary.append("Today looks quiet from the existing evidence.")

    first_priority = _first_priority_symbol(priorities)
    if first_priority:
        summary.append(f"Look first: {first_priority}.")
    else:
        summary.append("No first-look symbol is reliable from the current evidence.")

    if result.baseline_snapshot is None:
        summary.append("Changed: unavailable until a prior Today snapshot exists.")
    elif material:
        summary.append("Changed: " + _transition_summary(material) + ".")
    else:
        summary.append("Changed: no material change since the last comparable review.")

    if all_data_limited:
        summary.append("Report is data-limited across all scoped symbols.")
    elif result.confidence_caps:
        summary.append("Report is usable with caution; the main confidence blockers are listed below.")

    return tuple(summary[:_MAX_SUMMARY_LINES])


def _top_priorities(result: DailyStateResult) -> tuple[str, ...]:
    snapshot = result.current_snapshot
    if snapshot is None or not snapshot.available:
        return ("No current priority is available.",)

    candidates: list[_PriorityCandidate] = []
    seen: set[str] = set()
    for transition in _ordered_material_transitions(result):
        if transition.symbol in seen:
            continue
        symbol = _symbol_snapshot(snapshot, transition.symbol)
        candidates.append(_candidate_from_transition(transition, symbol))
        seen.add(transition.symbol)

    for symbol in _symbols_by_lane(snapshot.symbols):
        if symbol.symbol in seen:
            continue
        candidates.append(_candidate_from_symbol(symbol))
        seen.add(symbol.symbol)

    return tuple(_format_priority(candidate) for candidate in candidates[:_MAX_PRIORITIES])


def _changed_since_last_review(result: DailyStateResult) -> tuple[str, ...]:
    if result.current_snapshot is None or not result.current_snapshot.available:
        return ("Unavailable: current Today state could not be assembled.",)
    if result.baseline_snapshot is None:
        return ("Unavailable: no prior Today snapshot exists yet.",)
    if not result.available:
        limitation = result.limitations[0] if result.limitations else (
            "prior Today snapshot is not comparable."
        )
        return ("Unavailable: " + _today_text(limitation),)

    material = _ordered_material_transitions(result)
    if not material:
        return ("No material change detected since the last comparable review.",)

    lines = tuple(_format_changed_line(transition) for transition in material)
    if len(lines) <= _MAX_CHANGED_LINES:
        return lines
    remaining = len(lines) - (_MAX_CHANGED_LINES - 1)
    return (
        *lines[: _MAX_CHANGED_LINES - 1],
        f"+ {remaining} other material change(s).",
    )


def _confidence(result: DailyStateResult) -> str:
    current_scores = tuple(
        symbol.confidence_score
        for symbol in (result.current_snapshot.symbols if result.current_snapshot else ())
        if symbol.confidence_score is not None
    )
    parts: list[str] = []
    if current_scores:
        current_score = min(current_scores)
        parts.append(f"Current read: {current_score}% - {confidence_band(current_score)}.")
    else:
        parts.append("Current read confidence is unavailable.")

    if result.available:
        parts.append(
            f"Change read: {result.confidence}% - {confidence_band(result.confidence)}."
        )
    else:
        parts.append("Change read: unavailable until a comparable Today baseline exists.")

    if result.confidence_caps:
        score = min(current_scores) if current_scores else None
        parts.append(
            format_read_quality(
                score,
                confidence_band(score) if score is not None else None,
                result.confidence_caps,
                context=(
                    "Use Today for triage and review order; verify fresh price, "
                    "volume, and catalyst context before leaning on the read."
                ),
            )
        )
    return " ".join(parts)


def _limitations(result: DailyStateResult) -> tuple[str, ...]:
    translated = tuple(_today_text(value) for value in compress_trader_limitations(result.limitations))
    deduped = tuple(dict.fromkeys(value for value in translated if value))
    if len(deduped) <= _MAX_LIMITATIONS:
        return deduped
    return (
        *deduped[:_MAX_LIMITATIONS],
        "Other limitations are present, but the items above are the main blockers.",
    )


def _ordered_material_transitions(
    result: DailyStateResult,
) -> tuple[DailyStateTransition, ...]:
    transitions = _material_transitions(result)
    return tuple(
        transition
        for transition_type in DAILY_STATE_TRANSITION_PRIORITY
        if transition_type is not DailyStateTransitionType.UNCHANGED
        for transition in transitions
        if transition.transition_type is transition_type
    )


def _material_transitions(result: DailyStateResult) -> tuple[DailyStateTransition, ...]:
    return tuple(
        transition
        for transition in result.transitions
        if transition.transition_type is not DailyStateTransitionType.UNCHANGED
    )


def _candidate_from_transition(
    transition: DailyStateTransition,
    symbol: DailyStateSymbolSnapshot | None,
) -> _PriorityCandidate:
    evidence = transition.evidence[0] if transition.evidence else (
        "Material change detected by the existing state comparison."
    )
    return _PriorityCandidate(
        symbol=transition.symbol,
        label=_TRANSITION_LABELS[transition.transition_type],
        evidence=_today_text(evidence),
        confidence_score=transition.current_confidence_score,
        confidence_band=(
            symbol.confidence_band
            if symbol is not None
            else confidence_band(transition.confidence)
        ),
    )


def _candidate_from_symbol(symbol: DailyStateSymbolSnapshot) -> _PriorityCandidate:
    label = _lane_label(symbol.attention_lane)
    evidence = _symbol_evidence(symbol)
    return _PriorityCandidate(
        symbol=symbol.symbol,
        label=label,
        evidence=evidence,
        confidence_score=symbol.confidence_score,
        confidence_band=symbol.confidence_band,
    )


def _symbols_by_lane(
    symbols: tuple[DailyStateSymbolSnapshot, ...],
) -> tuple[DailyStateSymbolSnapshot, ...]:
    return tuple(
        sorted(
            symbols,
            key=lambda symbol: (
                _LANE_PRIORITY.get(symbol.attention_lane, 99),
                symbol.symbol,
            ),
        )
    )


def _symbol_snapshot(
    snapshot,
    symbol: str,
) -> DailyStateSymbolSnapshot | None:
    return next((item for item in snapshot.symbols if item.symbol == symbol), None)


def _format_priority(candidate: _PriorityCandidate) -> str:
    confidence = (
        "confidence unavailable"
        if candidate.confidence_score is None
        else f"{candidate.confidence_score}% - {candidate.confidence_band}"
    )
    return (
        f"{candidate.symbol} — {candidate.label}. "
        f"{_sentence(candidate.evidence)} Confidence: {confidence}."
    )


def _format_changed_line(transition: DailyStateTransition) -> str:
    evidence = transition.evidence[0] if transition.evidence else (
        "Material change detected."
    )
    return (
        f"{transition.symbol}: {_TRANSITION_LABELS[transition.transition_type]}. "
        f"{_sentence(_today_text(evidence))}"
    )


def _why_first_sections(result: TodayResult, symbol: str) -> dict[str, str]:
    ranked_priority = _ranked_priority_for_symbol(result, symbol)
    if ranked_priority is None:
        top = _symbol_list_from_priorities(result.top_priorities)
        evidence = (
            "Current top Today priorities: " + top + "."
            if top
            else "No current top Today priorities are available from cached state."
        )
        return {
            "Answer": f"{symbol} is not currently in the top Today priorities.",
            "Evidence": evidence,
            "Confidence": _today_text(result.confidence),
            "Limitations": _formatted_limitations(result),
        }

    rank, priority = ranked_priority
    reason = _priority_reason(symbol, priority)
    if rank == 1:
        answer = f"{symbol} is #1 because {reason}"
    else:
        first_symbol = _priority_symbol(result.top_priorities[0])
        answer = (
            f"{symbol} is not first right now; {first_symbol} is #1. "
            f"{symbol} is currently #{rank} because {reason}"
        )

    return {
        "Answer": answer,
        "Evidence": _today_text(priority),
        "Confidence": _today_text(result.confidence),
        "Limitations": _formatted_limitations(result),
    }


def _priority_reference_sections(result: TodayResult, rank: int) -> dict[str, str]:
    if rank < 1 or rank > len(result.top_priorities):
        top = _symbol_list_from_priorities(result.top_priorities)
        evidence = (
            "Current top Today priorities: " + top + "."
            if top
            else "No current top Today priorities are available from cached state."
        )
        return {
            "Answer": "There is no current Today priority matching that reference.",
            "Evidence": evidence,
            "Confidence": _today_text(result.confidence),
            "Limitations": _formatted_limitations(result),
        }

    priority = result.top_priorities[rank - 1]
    symbol = _priority_symbol(priority)
    reason = _priority_reason(symbol, priority)
    return {
        "Answer": f"{symbol} is #{rank} because {reason}",
        "Evidence": _today_text(priority),
        "Confidence": _today_text(result.confidence),
        "Limitations": _formatted_limitations(result),
    }


def _recheck_sections(result: TodayResult) -> dict[str, str]:
    return {
        "Answer": "Recheck the current top Today priorities first.",
        "Recheck": _format_lines(
            tuple(_today_text(priority) for priority in result.top_priorities),
            empty="No current top Today priorities are available.",
        ),
        "Confidence": _today_text(result.confidence),
        "Limitations": _formatted_limitations(result),
    }


def _confidence_caps_sections(result: TodayResult) -> dict[str, str]:
    return {
        "Answer": "Here is the current read quality from the cached Today briefing.",
        "Confidence": _today_text(result.confidence),
    }


def _limitations_sections(result: TodayResult) -> dict[str, str]:
    return {
        "Answer": "Here are the main blockers in the cached Today briefing.",
        "Limitations": _formatted_limitations(result),
    }


def _changed_sections(result: TodayResult) -> dict[str, str]:
    return {
        "Answer": _changed_answer(result.changed_since_last_review),
        "Changed since last review": _format_lines(
            tuple(_today_text(line) for line in result.changed_since_last_review),
            empty="No change information is available.",
        ),
        "Confidence": _today_text(result.confidence),
        "Limitations": _formatted_limitations(result),
    }


def _top_priority_sections(result: TodayResult) -> dict[str, str]:
    return {
        "Answer": "Here are the cached Today top priorities.",
        "Top priorities": _format_lines(
            tuple(_today_text(priority) for priority in result.top_priorities),
            empty="No current top Today priorities are available.",
        ),
        "Confidence": _today_text(result.confidence),
        "Limitations": _formatted_limitations(result),
    }


def _data_limited_sections(result: TodayResult) -> dict[str, str]:
    data_limited_priorities = tuple(
        _today_text(priority)
        for priority in result.top_priorities
        if "data-limited" in priority.lower() or "data limited" in priority.lower()
    )
    data_limitations = tuple(
        _today_text(limitation)
        for limitation in result.limitations
        if _is_data_quality_limitation(limitation)
    )
    if data_limited_priorities or data_limitations:
        details = (*data_limited_priorities, *data_limitations)
    else:
        details = (
            "Data-limited details are summarized in limitations; no dedicated per-symbol data-limited detail is available in cached Today state.",
        )
    return {
        "Answer": "Here is the cached Today data-limited view.",
        "Data limited": _format_lines(details),
        "Confidence": _today_text(result.confidence),
        "Limitations": _formatted_limitations(result),
    }


def _transition_topic_sections(
    result: TodayResult,
    topic: tuple[str, str],
) -> dict[str, str]:
    label, empty_answer = topic
    matches = tuple(
        _today_text(line)
        for line in (*result.changed_since_last_review, *result.top_priorities)
        if label.lower() in line.lower()
    )
    return {
        "Answer": (
            f"{label} items in cached Today state."
            if matches
            else empty_answer
        ),
        "Evidence": _format_lines(matches, empty="No matching cached Today item was found."),
        "Confidence": _today_text(result.confidence),
        "Limitations": _formatted_limitations(result),
    }


def _lane_label(lane: AttentionLane) -> str:
    labels = {
        AttentionLane.PORTFOLIO_ATTENTION: "Portfolio attention",
        AttentionLane.NEAR_CONFIRMATION: "Near confirmation",
        AttentionLane.FAILED_SETUP: "Failed setup",
        AttentionLane.DEVELOPING_SETUP: "Developing setup",
        AttentionLane.DATA_LIMITED: "Data-limited",
    }
    return labels[lean] if (lean := lane) in labels else lane.value


def _symbol_evidence(symbol: DailyStateSymbolSnapshot) -> str:
    if symbol.attention_lane is AttentionLane.DATA_LIMITED:
        return "Current setup interpretation is data-limited."
    if symbol.setup_status is SetupStatus.PENDING_CONFIRMATION:
        return "Setup is near confirmation from existing setup evidence."
    if symbol.setup_status is SetupStatus.FAILED:
        return "Setup is classified as failed from existing setup evidence."
    if symbol.setup_status is SetupStatus.DEVELOPING:
        return "Setup is developing but confirmation is incomplete."
    if symbol.attention_lane is AttentionLane.PORTFOLIO_ATTENTION:
        return "Existing portfolio context marks this as attention-worthy."
    return "Existing current-state evidence marks this symbol for review."


def _transition_summary(transitions: tuple[DailyStateTransition, ...]) -> str:
    labels = tuple(
        f"{transition.symbol} {_TRANSITION_LABELS[transition.transition_type].lower()}"
        for transition in transitions[:3]
    )
    suffix = "" if len(transitions) <= 3 else f"; + {len(transitions) - 3} more"
    return "; ".join(labels) + suffix


def _first_priority_symbol(priorities: tuple[str, ...]) -> str:
    if not priorities:
        return ""
    first = priorities[0]
    symbol, separator, remainder = first.partition(" — ")
    if not separator:
        return first
    label = remainder.split(".", 1)[0]
    return f"{symbol} — {label}"


def _all_symbols_data_limited(
    symbols: tuple[DailyStateSymbolSnapshot, ...],
) -> bool:
    return bool(symbols) and all(
        symbol.attention_lane is AttentionLane.DATA_LIMITED
        for symbol in symbols
    )


def _format_lines(
    values: tuple[str, ...],
    *,
    empty: str = "",
    bullet: bool = True,
) -> str:
    if not values:
        return empty
    if not bullet:
        return "\n".join(values)
    if len(values) == 1:
        return values[0]
    return "\n".join(f"- {value}" for value in values)


def _render_section(title: str, body: str) -> str:
    if title == "Answer":
        return f"{title}: {body}"
    if "\n" in body or body.startswith("- "):
        return f"{title}:\n{body}"
    return f"{title}: {body}"


def _formatted_limitations(result: TodayResult) -> str:
    return _format_lines(
        tuple(_today_text(value) for value in compress_trader_limitations(result.limitations)),
        empty="No limitations were reported in cached Today state.",
    )


def _why_first_symbol(query: str) -> str:
    match = re.search(r"\bwhy\s+([A-Za-z][A-Za-z0-9.]{0,5})\s+first\b", query, re.IGNORECASE)
    if not match:
        match = re.fullmatch(r"\s*why\s+([A-Za-z][A-Za-z0-9.]{0,5})\??\s*", query, re.IGNORECASE)
    if not match:
        return ""
    symbol = match.group(1).upper()
    return "" if symbol in _POSITION_REFERENCE_WORDS else symbol


def _looks_like_confidence_follow_up(lowered: str) -> bool:
    normalized = lowered.strip(" ?.!")
    return normalized in {"show confidence", "show confidence caps", "explain confidence", "confidence"}


def _looks_like_limitations_follow_up(lowered: str) -> bool:
    normalized = lowered.strip(" ?.!")
    return normalized in {"explain limitations", "explain the limitations", "show limitations", "limitations"}


def _looks_like_priority_list_follow_up(lowered: str) -> bool:
    normalized = lowered.strip(" ?.!")
    return normalized in {
        "show priorities",
        "show top priorities",
        "show top priorities again",
        "which one should i look at first",
    }


_POSITION_REFERENCE_WORDS = {
    "THE",
    "FIRST",
    "SECOND",
    "THIRD",
    "FOURTH",
    "FIFTH",
    "TOP",
    "ONE",
    "TWO",
    "THREE",
    "THAT",
    "THIS",
    "IT",
}

_PRIORITY_REFERENCE_RANKS = {
    "top": 1,
    "first": 1,
    "one": 1,
    "1": 1,
    "#1": 1,
    "second": 2,
    "two": 2,
    "2": 2,
    "#2": 2,
    "third": 3,
    "three": 3,
    "3": 3,
    "#3": 3,
    "fourth": 4,
    "four": 4,
    "4": 4,
    "#4": 4,
    "fifth": 5,
    "five": 5,
    "5": 5,
    "#5": 5,
}


def _priority_reference_rank(query: str) -> int | None:
    normalized = " ".join(query.lower().strip(" ?.!\t\n").split())
    if normalized in {
        "why first",
        "why the first symbol",
        "why the first one",
        "why the top one",
        "why is it first",
        "why should i look there first",
        "why is that first",
        "why this one",
        "explain the first priority",
        "tell me more about the first one",
        "tell me more about the top one",
    }:
        return 1

    for pattern in (
        r"^why\s+the\s+(?P<rank>first|second|third|fourth|fifth|top)\s+(?:symbol|one|priority)$",
        r"^why\s+the\s+(?P<rank>first|second|third|fourth|fifth|top)$",
        r"^explain\s+(?:the\s+)?(?P<rank>first|second|third|fourth|fifth|top)\s+(?:symbol|one|priority)$",
        r"^tell\s+me\s+more\s+about\s+(?:the\s+)?(?P<rank>first|second|third|fourth|fifth|top)\s+(?:symbol|one|priority)$",
        r"^why\s+the\s+(?P<rank>one|two|three|four|five)$",
        r"^explain\s+number\s+(?P<rank>one|two|three|four|five)$",
        r"^tell\s+me\s+more\s+about\s+(?P<rank>#?[1-5])$",
        r"^explain\s+(?P<rank>#?[1-5])$",
    ):
        match = re.match(pattern, normalized)
        if match:
            return _PRIORITY_REFERENCE_RANKS[match.group("rank")]
    return None


def _ranked_priority_for_symbol(
    result: TodayResult,
    symbol: str,
) -> tuple[int, str] | None:
    target = symbol.upper()
    for index, priority in enumerate(result.top_priorities, start=1):
        if _priority_symbol(priority) == target:
            return index, priority
    return None


def _priority_symbol(priority: str) -> str:
    symbol, separator, _ = priority.partition(" — ")
    if separator:
        return symbol.strip().upper()
    return priority.split(" ", 1)[0].strip("—:,. ").upper()


def _priority_reason(symbol: str, priority: str) -> str:
    clean = _today_text(priority)
    prefix = f"{symbol.upper()} — "
    if clean.upper().startswith(prefix.upper()):
        clean = clean[len(prefix):]
    parts = tuple(
        part.strip()
        for part in clean.split(".")
        if part.strip() and not part.strip().lower().startswith("confidence:")
    )
    if not parts:
        return "the cached Today priority evidence points there."
    reason = "; ".join(_reason_part(part, index) for index, part in enumerate(parts))
    return _sentence(reason)


def _reason_part(value: str, index: int) -> str:
    lowered = _lower_initial(value)
    if index == 0 and not lowered.startswith(
        ("setup ", "current ", "existing ", "confidence ")
    ):
        return f"it is {lowered}"
    return lowered


def _lower_initial(value: str) -> str:
    if not value:
        return value
    return value[0].lower() + value[1:]


def _symbol_list_from_priorities(priorities: tuple[str, ...]) -> str:
    symbols = []
    for priority in priorities:
        symbol = priority.split(" ", 1)[0].strip("—:,. ")
        if symbol:
            symbols.append(symbol)
    return ", ".join(dict.fromkeys(symbols))


def _changed_answer(changed: tuple[str, ...]) -> str:
    if not changed:
        return "No cached change information is available."
    first = changed[0]
    if first.startswith("No material change"):
        return "No material change is present in cached Today state."
    if first.startswith("Unavailable"):
        return _today_text(first)
    return "Cached Today change information is below."


def _looks_like_data_limited_follow_up(lowered: str) -> bool:
    return (
        "data-limited" in lowered
        or "data limited" in lowered
        or "less data-limited" in lowered
        or "less data limited" in lowered
        or "no longer data-limited" in lowered
        or "no longer data limited" in lowered
    )


def _transition_topic(lowered: str) -> tuple[str, str] | None:
    if "got stronger" in lowered:
        return ("Stronger", "No stronger items are present in cached Today state.")
    if "got weaker" in lowered:
        return ("Weaker", "No weaker items are present in cached Today state.")
    if "failed" in lowered:
        return ("Failed setup", "No failed setups are present in cached Today state.")
    if "revived" in lowered:
        return ("Revived", "No revived setups are present in cached Today state.")
    if "near confirmation" in lowered:
        return ("Near confirmation", "No near-confirmation items are present in cached Today state.")
    if "became data-limited" in lowered or "became data limited" in lowered:
        return ("Newly data-limited", "No newly data-limited items are present in cached Today state.")
    if "no longer data-limited" in lowered or "no longer data limited" in lowered:
        return ("Data recovered", "No data-recovered items are present in cached Today state.")
    return None


def _is_data_quality_limitation(value: str) -> bool:
    lowered = value.lower()
    return any(
        marker in lowered
        for marker in (
            "data-limited",
            "data limited",
            "fallback",
            "stale",
            "delayed",
            "unavailable",
            "missing",
            "volume",
            "news",
            "catalyst",
            "confidence cap",
            "caps",
        )
    )


def _cap_label(cap: str) -> str:
    if cap in _CAP_LABELS:
        return _CAP_LABELS[cap]
    return _today_text(trader_limitation(cap).rstrip("."))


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


def _sentence(value: str) -> str:
    clean = " ".join(value.split())
    if not clean:
        return ""
    return clean if clean.endswith((".", "!", "?")) else clean + "."


def _aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
