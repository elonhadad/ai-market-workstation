"""Daily State Engine data contracts and pure projections.

This module does not persist snapshots, classify transitions, route questions,
format output, call providers, or add a new scoring system.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from ai_market_workstation.daily_attention import (
    AttentionLane,
    DailyAttentionResult,
    DailyAttentionScopeSymbol,
    DailyAttentionSymbolState,
)
from ai_market_workstation.trade_intel import (
    CatalystKind,
    SetupKind,
    SetupStatus,
    VolumeState,
)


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
            ("Current Daily State is data-limited; setup interpretation is not reliable.",),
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
            ("Current Daily State is no longer data-limited; the symbol is analyzable again.",),
        )

    if current_data_limited or baseline_data_limited:
        return (
            DailyStateTransitionType.UNCHANGED,
            ("Daily State remained data-limited; no reliable transition interpretation is supported.",),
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
        ("No material Daily State transition was detected.",),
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
                "Daily Attention did not expose structured symbol state; Daily State projection is unavailable for this symbol.",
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
    "DailyStateResult",
    "DailyStateSnapshot",
    "DailyStateSymbolSnapshot",
    "DailyStateTransition",
    "DailyStateTransitionType",
    "build_daily_state_snapshot_from_attention",
    "compare_daily_state_snapshots",
]
