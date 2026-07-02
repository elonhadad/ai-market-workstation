"""Daily State Engine data contracts, projections, transitions, and orchestration.

This module does not route questions, call providers directly, or add a new
scoring system.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from enum import Enum
from typing import Literal, Protocol

from ai_market_workstation.confidence_wording import (
    compress_trader_limitations,
    format_read_quality,
    trader_confidence_limit,
    trader_limitations,
    trader_text,
)
from ai_market_workstation.daily_attention import (
    AttentionLane,
    DailyAttentionResult,
    DailyAttentionScopeSymbol,
    DailyAttentionSymbolState,
    PortfolioHistoryReader,
    analyze_daily_attention,
)
from ai_market_workstation.safety import (
    assert_safe_response,
    validate_trade_intel_text,
)
from ai_market_workstation.trade_intel import (
    CatalystKind,
    SetupKind,
    SetupStatus,
    VolumeState,
)


DailyStateBaseline = Literal["previous", "yesterday", "last_review"]


class DailyStateRepository(Protocol):
    """Small repository surface needed by the Daily State engine."""

    def insert_snapshot(self, snapshot: "DailyStateSnapshot") -> int:
        ...

    def get_latest_snapshot(
        self,
        scope_id: str | None = None,
    ) -> "DailyStateSnapshot | None":
        ...

    def get_previous_snapshot(
        self,
        before_snapshot_id: int | None = None,
    ) -> "DailyStateSnapshot | None":
        ...

    def get_latest_snapshot_for_market_date(
        self,
        market_date_et: str,
        before_snapshot_id: int | None = None,
    ) -> "DailyStateSnapshot | None":
        ...


class DailyStateTransitionType(str, Enum):
    NEWLY_DATA_LIMITED = "newly_data_limited"
    FAILED = "failed"
    NO_LONGER_DATA_LIMITED = "no_longer_data_limited"
    REVIVED = "revived"
    NEAR_CONFIRMATION = "near_confirmation"
    WEAKER = "weaker"
    STRONGER = "stronger"
    UNCHANGED = "unchanged"


DAILY_STATE_TRANSITION_PRIORITY: tuple[DailyStateTransitionType, ...] = (
    DailyStateTransitionType.NEWLY_DATA_LIMITED,
    DailyStateTransitionType.FAILED,
    DailyStateTransitionType.NO_LONGER_DATA_LIMITED,
    DailyStateTransitionType.REVIVED,
    DailyStateTransitionType.NEAR_CONFIRMATION,
    DailyStateTransitionType.WEAKER,
    DailyStateTransitionType.STRONGER,
    DailyStateTransitionType.UNCHANGED,
)


@dataclass(frozen=True)
class DailyStateSymbolSnapshot:
    symbol: str
    sources: tuple[str, ...]
    attention_lane: AttentionLane
    setup_kind: SetupKind
    setup_status: SetupStatus
    confidence_score: int | None
    confidence_band: str
    confidence_caps: tuple[str, ...]
    support_anchor_price: float | None
    support_anchor_quality: str | None
    resistance_anchor_price: float | None
    resistance_anchor_quality: str | None
    invalidation_available: bool
    volume_state: VolumeState
    catalyst_kind: CatalystKind
    session_state: str
    limitations: tuple[str, ...]
    provider_provenance: tuple[str, ...]
    captured_at_utc: str
    captured_at_israel: str
    market_date_et: str
    market_session: str


@dataclass(frozen=True)
class DailyStateSnapshot:
    snapshot_id: int | None
    question: str
    scope_symbols: tuple[str, ...]
    enabled_watchlists: tuple[str, ...]
    captured_at_utc: str
    captured_at_israel: str
    market_date_et: str
    market_session: str
    available: bool
    symbols: tuple[DailyStateSymbolSnapshot, ...]
    limitations: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class DailyStateTransition:
    symbol: str
    transition_type: DailyStateTransitionType
    previous_lane: AttentionLane | None
    current_lane: AttentionLane
    previous_setup_status: SetupStatus | None
    current_setup_status: SetupStatus
    previous_confidence_score: int | None
    current_confidence_score: int | None
    evidence: tuple[str, ...]
    confidence: int
    confidence_caps: tuple[str, ...] = field(default_factory=tuple)
    limitations: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class DailyStateResult:
    question: str
    available: bool
    current_snapshot: DailyStateSnapshot | None
    baseline_snapshot: DailyStateSnapshot | None
    transitions: tuple[DailyStateTransition, ...]
    answer: str
    confidence: int
    confidence_caps: tuple[str, ...] = field(default_factory=tuple)
    limitations: tuple[str, ...] = field(default_factory=tuple)
    advisory_note: str = "Research context, not an instruction to trade."
    attention_result: DailyAttentionResult | None = None


def analyze_daily_state(
    question: str,
    router,
    *,
    repository: DailyStateRepository | None = None,
    portfolio_history_store: PortfolioHistoryReader | None = None,
    symbols_config_path: str = "config/symbols.yaml",
    baseline: DailyStateBaseline = "previous",
    persist_current: bool = False,
) -> DailyStateResult:
    """Run Daily Attention, project state, load a baseline, and compare.

    This is orchestration only. It does not add routing, formatting, storage
    schema changes, new provider calls beyond Daily Attention, or new
    transition rules.
    """

    clean_question = _clean_text(question)
    attention_result = analyze_daily_attention(
        clean_question,
        router,
        symbols_config_path=symbols_config_path,
        portfolio_history_store=portfolio_history_store,
    )
    current_snapshot = build_daily_state_snapshot_from_attention(
        attention_result,
        question=clean_question,
    )
    if not attention_result.available or not current_snapshot.available:
        return _unavailable_daily_state_result(
            question=clean_question,
            current_snapshot=current_snapshot,
            answer="Today change detection is unavailable because the current attention read is unavailable.",
            confidence_caps=("current_daily_attention_unavailable",),
            limitations=(
                "Current attention is unavailable; no Today baseline comparison was attempted.",
            ),
            attention_result=attention_result,
        )

    if repository is None:
        return _unavailable_daily_state_result(
            question=clean_question,
            current_snapshot=current_snapshot,
            answer="Today baseline is unavailable; no change read was inferred.",
            confidence_caps=("baseline_unavailable",),
            limitations=(
                "No local Today baseline store was provided for comparison.",
            ),
            attention_result=attention_result,
        )

    if persist_current:
        try:
            snapshot_id = repository.insert_snapshot(current_snapshot)
        except Exception as exc:  # pragma: no cover - exact storage errors vary.
            return _unavailable_daily_state_result(
                question=clean_question,
                current_snapshot=current_snapshot,
                answer="Today change detection is unavailable because the current snapshot could not be saved.",
                confidence_caps=("snapshot_persistence_failed",),
                limitations=(
                    f"Today snapshot write failed: {exc}",
                    "No baseline comparison was attempted.",
                ),
                attention_result=attention_result,
            )
        current_snapshot = replace(current_snapshot, snapshot_id=snapshot_id)

    baseline_snapshot, baseline_limitations = _load_daily_state_baseline(
        repository,
        current_snapshot,
        baseline,
    )
    if baseline_snapshot is None:
        return _unavailable_daily_state_result(
            question=clean_question,
            current_snapshot=current_snapshot,
            answer="Today baseline is unavailable; no change read was inferred.",
            confidence_caps=("baseline_unavailable",),
            limitations=baseline_limitations,
            attention_result=attention_result,
        )

    scope_limitations = _scope_mismatch_limitations(
        current_snapshot,
        baseline_snapshot,
    )
    if scope_limitations:
        return _unavailable_daily_state_result(
            question=clean_question,
            current_snapshot=current_snapshot,
            baseline_snapshot=baseline_snapshot,
            answer="Today baseline scope differs from the current scope; no change read was inferred.",
            confidence_caps=("baseline_scope_mismatch",),
            limitations=scope_limitations,
            attention_result=attention_result,
        )

    transitions = compare_daily_state_snapshots(current_snapshot, baseline_snapshot)
    return DailyStateResult(
        question=clean_question,
        available=True,
        current_snapshot=current_snapshot,
        baseline_snapshot=baseline_snapshot,
        transitions=transitions,
        answer=_daily_state_answer(transitions, baseline),
        confidence=_result_confidence(current_snapshot),
        confidence_caps=_result_confidence_caps(current_snapshot),
        limitations=_result_limitations(current_snapshot),
        attention_result=attention_result,
    )


def build_daily_state_snapshot_from_attention(
    result: DailyAttentionResult,
    *,
    question: str,
) -> DailyStateSnapshot:
    """Project existing Daily Attention state into a Daily State snapshot.

    This is a pure projection. It does not fetch data, write storage, classify
    transitions, route questions, or re-run analysis.
    """

    symbol_states = _symbol_states_preserving_scope(result)
    return DailyStateSnapshot(
        snapshot_id=None,
        question=" ".join(question.split()),
        scope_symbols=_scope_symbols(result, symbol_states),
        enabled_watchlists=(
            result.scope.enabled_watchlists
            if result.scope is not None
            else ()
        ),
        captured_at_utc=result.captured_at_utc,
        captured_at_israel=result.captured_at_israel,
        market_date_et=result.market_date_et,
        market_session=result.market_session,
        available=result.available,
        symbols=tuple(_project_symbol_state(state) for state in symbol_states),
        limitations=result.limitations,
    )


def compare_daily_state_snapshots(
    current: DailyStateSnapshot,
    baseline: DailyStateSnapshot,
) -> tuple[DailyStateTransition, ...]:
    """Compare two Daily State snapshots using the approved transition order.

    This is a pure classifier. It does not read storage, write storage, fetch
    data, route questions, render output, or produce a ranking/score.
    """

    baseline_by_symbol = _first_symbol_by_name(baseline.symbols)
    transitions: list[DailyStateTransition] = []
    seen: set[str] = set()
    for current_symbol in current.symbols:
        symbol = current_symbol.symbol
        if symbol in seen:
            continue
        seen.add(symbol)
        baseline_symbol = baseline_by_symbol.get(symbol)
        if baseline_symbol is None:
            continue
        transitions.append(_classify_transition(current_symbol, baseline_symbol))
    return tuple(transitions)


def format_daily_state(result: DailyStateResult) -> str:
    """Render one compact Daily State report from an existing engine result."""

    sections = {
        "Answer": _format_daily_state_answer(result),
        "Changed": _format_changed_section(result),
        "Got Stronger": _format_transition_section(
            result,
            (DailyStateTransitionType.STRONGER,),
        ),
        "Got Weaker": _format_transition_section(
            result,
            (DailyStateTransitionType.WEAKER,),
        ),
        "Failed": _format_transition_section(
            result,
            (DailyStateTransitionType.FAILED,),
        ),
        "Revived": _format_transition_section(
            result,
            (DailyStateTransitionType.REVIVED,),
        ),
        "Near Confirmation": _format_transition_section(
            result,
            (DailyStateTransitionType.NEAR_CONFIRMATION,),
        ),
        "Data Limited": _format_transition_section(
            result,
            (
                DailyStateTransitionType.NEWLY_DATA_LIMITED,
                DailyStateTransitionType.NO_LONGER_DATA_LIMITED,
            ),
        ),
        "Recheck": _format_recheck_section(result),
        "Confidence": _format_daily_state_confidence(result),
        "Limitations": _format_daily_state_limitations(result),
        "Advisory": result.advisory_note,
    }
    rendered = "\n\n".join(
        f"{title}\n{body}"
        for title, body in sections.items()
    )
    assert_safe_response(sections)
    validate_trade_intel_text(rendered)
    return rendered


def _format_daily_state_answer(result: DailyStateResult) -> str:
    if _missing_prior_snapshot(result):
        return (
            f"{trader_text(result.answer)} Change detection is unavailable because no prior "
            "Today snapshot exists."
        )
    focused_answer = _focused_daily_state_answer(result)
    if focused_answer is not None:
        return focused_answer
    if result.available:
        return _generic_daily_state_answer(result)
    return trader_text(result.answer)


def _missing_prior_snapshot(result: DailyStateResult) -> bool:
    if result.available:
        return False
    if result.baseline_snapshot is not None:
        return False
    return any(
        (
            limitation.startswith("No prior Daily State ")
            or limitation.startswith("No prior Today ")
        )
        and (
            "baseline snapshot is available" in limitation
            or "snapshot is available for the" in limitation
        )
        for limitation in result.limitations
    )


def _format_changed_section(result: DailyStateResult) -> str:
    material = _material_transitions(result)
    if not material:
        if result.available:
            return "No material change detected."
        return "Change detection unavailable."
    return "\n".join(_format_transition_line(transition) for transition in material)


def _generic_daily_state_answer(result: DailyStateResult) -> str:
    material = _material_transitions(result)
    baseline = "previous"
    if not result.transitions:
        return (
            f"Today compared the current read with the {baseline} baseline "
            "and found no comparable symbols."
        )
    if not material:
        return (
            f"Today compared the current read with the {baseline} baseline "
            "and found no material change."
        )
    summary = ", ".join(
        f"{transition.symbol}: {_transition_label(transition.transition_type)}"
        for transition in material
    )
    return (
        f"Today found {len(material)} material change(s) versus the {baseline} "
        f"baseline: {summary}."
    )


def _format_transition_section(
    result: DailyStateResult,
    transition_types: tuple[DailyStateTransitionType, ...],
) -> str:
    transitions = tuple(
        transition
        for transition in result.transitions
        if transition.transition_type in transition_types
    )
    if not transitions:
        return "None."
    return "\n".join(_format_transition_line(transition) for transition in transitions)


def _format_recheck_section(result: DailyStateResult) -> str:
    if not result.available:
        return "Recheck unavailable until Today has a comparable baseline."

    transitions = tuple(
        transition
        for transition_type in DAILY_STATE_TRANSITION_PRIORITY
        if transition_type is not DailyStateTransitionType.UNCHANGED
        for transition in result.transitions
        if transition.transition_type is transition_type
    )
    if not transitions:
        return "No material recheck candidates from the current change read."

    return "\n".join(
        f"- {transition.symbol}: {_transition_label(transition.transition_type)}."
        for transition in transitions
    )


def _focused_daily_state_answer(result: DailyStateResult) -> str | None:
    if not result.available:
        return None

    question = _clean_text(result.question).lower()
    focus = _daily_state_answer_focus(question)
    if focus is None:
        return None
    if focus == "recheck":
        return _focused_recheck_answer(result)

    transition_types, present, absent = _FOCUSED_ANSWER_RULES[focus]
    transitions = _transitions_of_types(result, transition_types)
    if not transitions:
        return absent
    return f"{present}: {_transition_symbols(transitions)}."


_FOCUSED_ANSWER_RULES: dict[
    str,
    tuple[tuple[DailyStateTransitionType, ...], str, str],
] = {
    "failed": (
        (DailyStateTransitionType.FAILED,),
        "Failed setups detected",
        "No failed setups detected.",
    ),
    "revived": (
        (DailyStateTransitionType.REVIVED,),
        "Revived setups detected",
        "No revived setups detected.",
    ),
    "stronger": (
        (DailyStateTransitionType.STRONGER,),
        "Stronger setups detected",
        "No stronger setups detected.",
    ),
    "weaker": (
        (DailyStateTransitionType.WEAKER,),
        "Weaker setups detected",
        "No weaker setups detected.",
    ),
    "newly_data_limited": (
        (DailyStateTransitionType.NEWLY_DATA_LIMITED,),
        "Newly data-limited symbols",
        "No newly data-limited symbols detected.",
    ),
    "no_longer_data_limited": (
        (DailyStateTransitionType.NO_LONGER_DATA_LIMITED,),
        "No longer data-limited symbols",
        "No symbols are newly less data-limited.",
    ),
}


def _daily_state_answer_focus(question: str) -> str | None:
    if "recheck" in question:
        return "recheck"
    if "failed" in question or "what failed" in question:
        return "failed"
    if "revived" in question or "what revived" in question:
        return "revived"
    if "stronger" in question or "got stronger" in question:
        return "stronger"
    if "weaker" in question or "got weaker" in question:
        return "weaker"
    if (
        "no longer data-limited" in question
        or "no longer data limited" in question
        or "less data-limited" in question
        or "less data limited" in question
    ):
        return "no_longer_data_limited"
    if "became data-limited" in question or "became data limited" in question:
        return "newly_data_limited"
    return None


def _focused_recheck_answer(result: DailyStateResult) -> str:
    transitions = _transitions_of_types(
        result,
        tuple(
            transition_type
            for transition_type in DAILY_STATE_TRANSITION_PRIORITY
            if transition_type is not DailyStateTransitionType.UNCHANGED
        ),
    )
    if not transitions:
        return "No recheck candidates detected."
    items = "; ".join(
        f"{transition.symbol} {_transition_label(transition.transition_type)}"
        for transition in transitions
    )
    return f"Recheck candidates: {items}."


def _transitions_of_types(
    result: DailyStateResult,
    transition_types: tuple[DailyStateTransitionType, ...],
) -> tuple[DailyStateTransition, ...]:
    return tuple(
        transition
        for transition in result.transitions
        if transition.transition_type in transition_types
    )


def _transition_symbols(
    transitions: tuple[DailyStateTransition, ...],
) -> str:
    return ", ".join(transition.symbol for transition in transitions)


def _format_daily_state_confidence(result: DailyStateResult) -> str:
    return format_read_quality(
        result.confidence,
        None,
        result.confidence_caps,
        context=(
            "Use this to decide what deserves recheck; treat low-quality reads as triage only."
        ),
    )


def _format_daily_state_limitations(result: DailyStateResult) -> str:
    if not result.limitations:
        return "None stated."
    return "\n".join(f"- {limitation}" for limitation in compress_trader_limitations(result.limitations))


def _material_transitions(
    result: DailyStateResult,
) -> tuple[DailyStateTransition, ...]:
    return tuple(
        transition
        for transition in result.transitions
        if transition.transition_type is not DailyStateTransitionType.UNCHANGED
    )


def _format_transition_line(transition: DailyStateTransition) -> str:
    parts = [
        f"- {transition.symbol}: {_transition_label(transition.transition_type)}",
        f"setup {transition.current_setup_status.value.replace('_', ' ')}",
        f"confidence {transition.confidence}/100",
    ]
    if transition.confidence_caps:
        parts.append(
            "confidence blockers "
            + ", ".join(
                trader_confidence_limit(cap)
                for cap in transition.confidence_caps
            )
        )
    if transition.evidence:
        parts.append("evidence " + " ".join(trader_text(value) for value in transition.evidence))
    if transition.limitations:
        parts.append("limitations " + " ".join(trader_limitations(transition.limitations)))
    return "; ".join(parts) + "."


def _transition_label(transition_type: DailyStateTransitionType) -> str:
    labels = {
        DailyStateTransitionType.NEWLY_DATA_LIMITED: "newly data-limited",
        DailyStateTransitionType.FAILED: "failed",
        DailyStateTransitionType.NO_LONGER_DATA_LIMITED: "no longer data-limited",
        DailyStateTransitionType.REVIVED: "revived",
        DailyStateTransitionType.NEAR_CONFIRMATION: "near confirmation",
        DailyStateTransitionType.WEAKER: "weaker",
        DailyStateTransitionType.STRONGER: "stronger",
        DailyStateTransitionType.UNCHANGED: "unchanged",
    }
    return labels[transition_type]


def _load_daily_state_baseline(
    repository: DailyStateRepository,
    current_snapshot: DailyStateSnapshot,
    baseline: DailyStateBaseline,
) -> tuple[DailyStateSnapshot | None, tuple[str, ...]]:
    try:
        if baseline == "previous":
            if current_snapshot.snapshot_id is not None:
                snapshot = repository.get_previous_snapshot(
                    before_snapshot_id=current_snapshot.snapshot_id,
                )
            else:
                snapshot = repository.get_latest_snapshot()
            return snapshot, _missing_baseline_limitations("previous")

        if baseline == "yesterday":
            market_date = _previous_market_date_et(current_snapshot.market_date_et)
            if market_date is None:
                return None, (
                    "Yesterday's comparison is unavailable because the current market date is unavailable.",
                )
            snapshot = repository.get_latest_snapshot_for_market_date(
                market_date,
                before_snapshot_id=current_snapshot.snapshot_id,
            )
            return snapshot, _missing_baseline_limitations(
                f"yesterday ({market_date})"
            )

        if baseline == "last_review":
            return None, (
                "Last-review comparison is unavailable because reviewed snapshots are not marked yet.",
            )
    except Exception as exc:  # pragma: no cover - exact storage errors vary.
        return None, (
            f"Today baseline lookup failed: {exc}",
            "No change read was inferred.",
        )

    return None, (
        f"Unsupported Today baseline '{baseline}'.",
        "No change read was inferred.",
    )


def _missing_baseline_limitations(baseline_label: str) -> tuple[str, ...]:
    return (
        f"No prior Today snapshot is available for the {baseline_label} baseline.",
    )


def _previous_market_date_et(market_date_et: str) -> str | None:
    try:
        current = date.fromisoformat(market_date_et)
    except ValueError:
        return None

    candidate = current - timedelta(days=1)
    while candidate.weekday() >= 5:
        candidate -= timedelta(days=1)
    return candidate.isoformat()


def _scope_mismatch_limitations(
    current_snapshot: DailyStateSnapshot,
    baseline_snapshot: DailyStateSnapshot,
) -> tuple[str, ...]:
    limitations: list[str] = []
    if current_snapshot.scope_symbols != baseline_snapshot.scope_symbols:
        limitations.append(
            "The previous Today scope used different symbols, so the change read is not comparable."
        )
    if current_snapshot.enabled_watchlists != baseline_snapshot.enabled_watchlists:
        limitations.append(
            "The previous Today scope used different watchlists, so the change read is not comparable."
        )
    return tuple(limitations)


def _unavailable_daily_state_result(
    *,
    question: str,
    current_snapshot: DailyStateSnapshot | None,
    answer: str,
    confidence_caps: tuple[str, ...],
    limitations: tuple[str, ...],
    baseline_snapshot: DailyStateSnapshot | None = None,
    attention_result: DailyAttentionResult | None = None,
) -> DailyStateResult:
    return DailyStateResult(
        question=question,
        available=False,
        current_snapshot=current_snapshot,
        baseline_snapshot=baseline_snapshot,
        transitions=(),
        answer=answer,
        confidence=0,
        confidence_caps=_dedupe(
            _result_confidence_caps(current_snapshot)
            + confidence_caps
        ),
        limitations=_dedupe(
            _result_limitations(current_snapshot)
            + limitations
        ),
        attention_result=attention_result,
    )


def _daily_state_answer(
    transitions: tuple[DailyStateTransition, ...],
    baseline: DailyStateBaseline,
) -> str:
    if not transitions:
        return (
            f"Today compared the current watchlist and portfolio read with the {baseline} "
            "baseline and found no comparable symbols."
        )

    material = tuple(
        transition
        for transition in transitions
        if transition.transition_type is not DailyStateTransitionType.UNCHANGED
    )
    if not material:
        return (
            f"Today compared the current read with the {baseline} baseline "
            "and found no material change."
        )

    summary = ", ".join(
        f"{transition.symbol}: {_transition_label(transition.transition_type)}"
        for transition in material
    )
    return (
        f"Today found {len(material)} material change(s) versus the {baseline} "
        f"baseline: {summary}."
    )


def _result_confidence(snapshot: DailyStateSnapshot | None) -> int:
    if snapshot is None:
        return 0
    scores = tuple(
        symbol.confidence_score
        for symbol in snapshot.symbols
        if symbol.confidence_score is not None
    )
    if not scores:
        return 0
    return min(scores)


def _result_confidence_caps(snapshot: DailyStateSnapshot | None) -> tuple[str, ...]:
    if snapshot is None:
        return ()
    return _dedupe(
        tuple(
            cap
            for symbol in snapshot.symbols
            for cap in symbol.confidence_caps
        )
    )


def _result_limitations(snapshot: DailyStateSnapshot | None) -> tuple[str, ...]:
    if snapshot is None:
        return ()
    return _dedupe(
        snapshot.limitations
        + tuple(
            limitation
            for symbol in snapshot.symbols
            for limitation in symbol.limitations
        )
    )


def _clean_text(value: str) -> str:
    return " ".join(value.split())


def _classify_transition(
    current: DailyStateSymbolSnapshot,
    baseline: DailyStateSymbolSnapshot,
) -> DailyStateTransition:
    transition_type, evidence = _transition_type_and_evidence(current, baseline)
    return DailyStateTransition(
        symbol=current.symbol,
        transition_type=transition_type,
        previous_lane=baseline.attention_lane,
        current_lane=current.attention_lane,
        previous_setup_status=baseline.setup_status,
        current_setup_status=current.setup_status,
        previous_confidence_score=baseline.confidence_score,
        current_confidence_score=current.confidence_score,
        evidence=evidence,
        confidence=current.confidence_score if current.confidence_score is not None else 0,
        confidence_caps=current.confidence_caps,
        limitations=current.limitations,
    )


def _transition_type_and_evidence(
    current: DailyStateSymbolSnapshot,
    baseline: DailyStateSymbolSnapshot,
) -> tuple[DailyStateTransitionType, tuple[str, ...]]:
    current_data_limited = _is_data_limited(current)
    baseline_data_limited = _is_data_limited(baseline)

    if current_data_limited and not baseline_data_limited:
        return (
            DailyStateTransitionType.NEWLY_DATA_LIMITED,
            ("Current read is data-limited; setup interpretation is not reliable.",),
        )

    if (
        not current_data_limited
        and current.setup_status is SetupStatus.FAILED
        and baseline.setup_status is not SetupStatus.FAILED
    ):
        return (
            DailyStateTransitionType.FAILED,
            ("Current setup status is failed; prior setup was not failed.",),
        )

    if baseline_data_limited and not current_data_limited:
        return (
            DailyStateTransitionType.NO_LONGER_DATA_LIMITED,
            ("Current read is no longer data-limited; the symbol is analyzable again.",),
        )

    if current_data_limited or baseline_data_limited:
        return (
            DailyStateTransitionType.UNCHANGED,
            ("The read remained data-limited; no reliable change interpretation is supported.",),
        )

    if (
        not baseline_data_limited
        and not current_data_limited
        and baseline.setup_status in {SetupStatus.FAILED, SetupStatus.NO_CLEAR_SETUP}
        and _is_active_setup(current.setup_status)
    ):
        return (
            DailyStateTransitionType.REVIVED,
            ("Setup came back to life from failed/no-clear state.",),
        )

    if (
        not baseline_data_limited
        and not current_data_limited
        and baseline.setup_status is SetupStatus.DEVELOPING
        and current.setup_status is SetupStatus.PENDING_CONFIRMATION
    ):
        return (
            DailyStateTransitionType.NEAR_CONFIRMATION,
            ("Setup moved from developing to pending confirmation.",),
        )

    weaker_evidence = _weaker_evidence(current, baseline)
    if weaker_evidence:
        return DailyStateTransitionType.WEAKER, weaker_evidence

    stronger_evidence = _stronger_evidence(current, baseline)
    if stronger_evidence:
        return DailyStateTransitionType.STRONGER, stronger_evidence

    return (
        DailyStateTransitionType.UNCHANGED,
        ("No material change was detected.",),
    )


def _symbol_states_preserving_scope(
    result: DailyAttentionResult,
) -> tuple[DailyAttentionSymbolState, ...]:
    if result.scope is None:
        return result.symbol_states

    states_by_symbol = {
        state.symbol: state
        for state in result.symbol_states
    }
    return tuple(
        states_by_symbol.get(scoped.symbol)
        or _unavailable_symbol_state(result, scoped)
        for scoped in result.scope.symbols
    )


def _unavailable_symbol_state(
    result: DailyAttentionResult,
    scoped: DailyAttentionScopeSymbol,
) -> DailyAttentionSymbolState:
    lane, limitations = _fallback_lane_and_limitations(result, scoped.symbol)
    return DailyAttentionSymbolState(
        symbol=scoped.symbol,
        sources=scoped.sources,
        attention_lane=lane,
        setup_kind=SetupKind.NONE,
        setup_status=SetupStatus.UNAVAILABLE,
        confidence_score=None,
        confidence_band="unavailable",
        confidence_caps=(),
        support_anchor_price=None,
        support_anchor_quality=None,
        resistance_anchor_price=None,
        resistance_anchor_quality=None,
        invalidation_available=False,
        volume_state=VolumeState.UNAVAILABLE,
        catalyst_kind=CatalystKind.UNAVAILABLE,
        session_state="unavailable",
        limitations=_dedupe(
            limitations
            + (
                "Current attention did not expose structured symbol state; Today projection is unavailable for this symbol.",
            )
        ),
        provider_provenance=(),
        captured_at_utc=result.captured_at_utc,
        captured_at_israel=result.captured_at_israel,
        market_date_et=result.market_date_et,
        market_session=result.market_session,
    )


def _fallback_lane_and_limitations(
    result: DailyAttentionResult,
    symbol: str,
) -> tuple[AttentionLane, tuple[str, ...]]:
    items = tuple(item for item in result.items if item.symbol == symbol)
    for lane in (
        AttentionLane.DATA_LIMITED,
        AttentionLane.PORTFOLIO_ATTENTION,
        AttentionLane.FAILED_SETUP,
        AttentionLane.NEAR_CONFIRMATION,
        AttentionLane.DEVELOPING_SETUP,
    ):
        if any(item.attention_lane is lane for item in items):
            return lane, _dedupe(
                tuple(
                    limitation
                    for item in items
                    for limitation in item.limitations
                )
            )
    return AttentionLane.DATA_LIMITED, ()


def _project_symbol_state(
    state: DailyAttentionSymbolState,
) -> DailyStateSymbolSnapshot:
    return DailyStateSymbolSnapshot(
        symbol=state.symbol,
        sources=state.sources,
        attention_lane=state.attention_lane,
        setup_kind=state.setup_kind,
        setup_status=state.setup_status,
        confidence_score=state.confidence_score,
        confidence_band=state.confidence_band,
        confidence_caps=state.confidence_caps,
        support_anchor_price=state.support_anchor_price,
        support_anchor_quality=state.support_anchor_quality,
        resistance_anchor_price=state.resistance_anchor_price,
        resistance_anchor_quality=state.resistance_anchor_quality,
        invalidation_available=state.invalidation_available,
        volume_state=state.volume_state,
        catalyst_kind=state.catalyst_kind,
        session_state=state.session_state,
        limitations=state.limitations,
        provider_provenance=state.provider_provenance,
        captured_at_utc=state.captured_at_utc,
        captured_at_israel=state.captured_at_israel,
        market_date_et=state.market_date_et,
        market_session=state.market_session,
    )


def _scope_symbols(
    result: DailyAttentionResult,
    symbol_states: tuple[DailyAttentionSymbolState, ...],
) -> tuple[str, ...]:
    if result.scope is not None:
        return tuple(scoped.symbol for scoped in result.scope.symbols)
    return tuple(state.symbol for state in symbol_states)


def _first_symbol_by_name(
    symbols: tuple[DailyStateSymbolSnapshot, ...],
) -> dict[str, DailyStateSymbolSnapshot]:
    by_symbol: dict[str, DailyStateSymbolSnapshot] = {}
    for symbol in symbols:
        by_symbol.setdefault(symbol.symbol, symbol)
    return by_symbol


def _is_data_limited(symbol: DailyStateSymbolSnapshot) -> bool:
    return (
        symbol.attention_lane is AttentionLane.DATA_LIMITED
        or symbol.setup_status is SetupStatus.UNAVAILABLE
    )


def _is_active_setup(status: SetupStatus) -> bool:
    return status in {
        SetupStatus.DEVELOPING,
        SetupStatus.PENDING_CONFIRMATION,
        SetupStatus.CONFIRMED,
    }


def _weaker_evidence(
    current: DailyStateSymbolSnapshot,
    baseline: DailyStateSymbolSnapshot,
) -> tuple[str, ...]:
    evidence: list[str] = []

    direction_flip = _direction_flip_evidence(current, baseline)
    if direction_flip is not None:
        evidence.append(direction_flip)

    current_rank = _setup_status_rank(current.setup_status)
    baseline_rank = _setup_status_rank(baseline.setup_status)
    if current_rank is not None and baseline_rank is not None and current_rank < baseline_rank:
        evidence.append(
            f"Setup status weakened from {baseline.setup_status.value} to {current.setup_status.value}."
        )
    if _is_active_setup(baseline.setup_status) and current.setup_status is SetupStatus.NO_CLEAR_SETUP:
        evidence.append("Previously active setup no longer has a clear setup.")

    band_delta = _confidence_band_delta(current.confidence_band, baseline.confidence_band)
    if band_delta is not None and band_delta < 0:
        evidence.append(
            f"Confidence band weakened from {baseline.confidence_band} to {current.confidence_band}."
        )

    score_delta = _confidence_score_delta(current, baseline)
    if score_delta is not None and score_delta <= -10:
        evidence.append(
            f"Confidence score fell by {abs(score_delta)} points."
        )

    new_caps = tuple(
        cap for cap in current.confidence_caps if cap not in baseline.confidence_caps
    )
    if new_caps:
        evidence.append("New confidence cap(s) appeared: " + ", ".join(new_caps) + ".")

    anchor_weaker = _anchor_quality_change(current, baseline, stronger=False)
    evidence.extend(anchor_weaker)

    if baseline.invalidation_available and not current.invalidation_available:
        evidence.append("Invalidation became unavailable.")

    if (
        current.volume_state is VolumeState.CONTRADICTORY
        and baseline.volume_state is not VolumeState.CONTRADICTORY
    ):
        evidence.append("Volume became contradictory.")
    elif (
        baseline.volume_state is VolumeState.ALIGNED
        and current.volume_state is not VolumeState.ALIGNED
    ):
        evidence.append("Previously aligned volume is no longer aligned.")

    return tuple(evidence)


def _stronger_evidence(
    current: DailyStateSymbolSnapshot,
    baseline: DailyStateSymbolSnapshot,
) -> tuple[str, ...]:
    evidence: list[str] = []

    current_rank = _setup_status_rank(current.setup_status)
    baseline_rank = _setup_status_rank(baseline.setup_status)
    if current_rank is not None and baseline_rank is not None and current_rank > baseline_rank:
        evidence.append(
            f"Setup status strengthened from {baseline.setup_status.value} to {current.setup_status.value}."
        )

    band_delta = _confidence_band_delta(current.confidence_band, baseline.confidence_band)
    if band_delta is not None and band_delta > 0:
        evidence.append(
            f"Confidence band improved from {baseline.confidence_band} to {current.confidence_band}."
        )

    score_delta = _confidence_score_delta(current, baseline)
    if score_delta is not None and score_delta >= 10:
        evidence.append(f"Confidence score rose by {score_delta} points.")

    removed_caps = tuple(
        cap for cap in baseline.confidence_caps if cap not in current.confidence_caps
    )
    if removed_caps:
        evidence.append("Confidence cap(s) were removed: " + ", ".join(removed_caps) + ".")

    anchor_stronger = _anchor_quality_change(current, baseline, stronger=True)
    evidence.extend(anchor_stronger)

    if not baseline.invalidation_available and current.invalidation_available:
        evidence.append("Invalidation became available.")

    if (
        _is_active_setup(current.setup_status)
        and current.volume_state is VolumeState.ALIGNED
        and baseline.volume_state is not VolumeState.ALIGNED
    ):
        evidence.append("Volume became aligned with an active setup.")

    return tuple(evidence)


def _direction_flip_evidence(
    current: DailyStateSymbolSnapshot,
    baseline: DailyStateSymbolSnapshot,
) -> str | None:
    if not (_is_active_setup(current.setup_status) and _is_active_setup(baseline.setup_status)):
        return None
    current_polarity = _setup_kind_polarity(current.setup_kind)
    baseline_polarity = _setup_kind_polarity(baseline.setup_kind)
    if current_polarity in {"neutral", "unavailable"}:
        return None
    if baseline_polarity in {"neutral", "unavailable"}:
        return None
    if current_polarity == baseline_polarity:
        return None
    return (
        "Setup polarity changed from "
        f"{baseline_polarity} {baseline.setup_kind.value} to "
        f"{current_polarity} {current.setup_kind.value}; prior setup thesis is no longer comparable."
    )


def _setup_kind_polarity(kind: SetupKind) -> str:
    if kind in {SetupKind.BREAKOUT, SetupKind.RECLAIM, SetupKind.PULLBACK}:
        return "bullish"
    if kind is SetupKind.BREAKDOWN:
        return "bearish"
    if kind is SetupKind.RANGE:
        return "neutral"
    return "unavailable"


def _setup_status_rank(status: SetupStatus) -> int | None:
    ranks = {
        SetupStatus.NO_CLEAR_SETUP: 0,
        SetupStatus.DEVELOPING: 1,
        SetupStatus.PENDING_CONFIRMATION: 2,
        SetupStatus.CONFIRMED: 3,
    }
    return ranks.get(status)


def _confidence_band_delta(
    current_band: str,
    baseline_band: str,
) -> int | None:
    current_rank = _confidence_band_rank(current_band)
    baseline_rank = _confidence_band_rank(baseline_band)
    if current_rank is None or baseline_rank is None:
        return None
    return current_rank - baseline_rank


def _confidence_band_rank(band: str) -> int | None:
    normalized = band.strip().lower()
    if "unavailable" in normalized:
        return 0
    if "low" in normalized:
        return 1
    if "medium" in normalized:
        return 2
    if "high" in normalized:
        return 3
    return None


def _confidence_score_delta(
    current: DailyStateSymbolSnapshot,
    baseline: DailyStateSymbolSnapshot,
) -> int | None:
    if current.confidence_score is None or baseline.confidence_score is None:
        return None
    return current.confidence_score - baseline.confidence_score


def _anchor_quality_change(
    current: DailyStateSymbolSnapshot,
    baseline: DailyStateSymbolSnapshot,
    *,
    stronger: bool,
) -> tuple[str, ...]:
    changes: list[str] = []
    for label, current_quality, baseline_quality in (
        ("Support anchor", current.support_anchor_quality, baseline.support_anchor_quality),
        ("Resistance anchor", current.resistance_anchor_quality, baseline.resistance_anchor_quality),
    ):
        current_rank = _anchor_quality_rank(current_quality)
        baseline_rank = _anchor_quality_rank(baseline_quality)
        if stronger and current_rank > baseline_rank:
            changes.append(
                f"{label} quality improved from {_quality_label(baseline_quality)} to {_quality_label(current_quality)}."
            )
        elif not stronger and current_rank < baseline_rank:
            changes.append(
                f"{label} quality weakened from {_quality_label(baseline_quality)} to {_quality_label(current_quality)}."
            )
    return tuple(changes)


def _anchor_quality_rank(quality: str | None) -> int:
    if quality is None:
        return 0
    normalized = quality.strip().lower()
    ranks = {
        "unavailable": 0,
        "weak": 1,
        "usable": 2,
        "strong": 3,
    }
    return ranks.get(normalized, 0)


def _quality_label(quality: str | None) -> str:
    return quality if quality is not None else "unavailable"


def _dedupe(values: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(value for value in values if value))


__all__ = [
    "DAILY_STATE_TRANSITION_PRIORITY",
    "DailyStateBaseline",
    "DailyStateRepository",
    "DailyStateResult",
    "DailyStateSnapshot",
    "DailyStateSymbolSnapshot",
    "DailyStateTransition",
    "DailyStateTransitionType",
    "analyze_daily_state",
    "build_daily_state_snapshot_from_attention",
    "compare_daily_state_snapshots",
    "format_daily_state",
]
