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
]
