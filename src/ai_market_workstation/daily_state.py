"""Daily State Engine Phase 1 data contracts.

These contracts intentionally define state only. They do not persist snapshots,
classify transitions, route questions, format output, call providers, or add a
new scoring system.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from ai_market_workstation.daily_attention import AttentionLane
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


__all__ = [
    "DAILY_STATE_TRANSITION_PRIORITY",
    "DailyStateResult",
    "DailyStateSnapshot",
    "DailyStateSymbolSnapshot",
    "DailyStateTransition",
    "DailyStateTransitionType",
]
