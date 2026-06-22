"""Frozen data contracts for the minimum viable Trade Intelligence Core."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from ai_market_workstation.models import DataStatus


class SetupKind(str, Enum):
    NONE = "none"
    BREAKOUT = "breakout"
    BREAKDOWN = "breakdown"
    RECLAIM = "reclaim"
    PULLBACK = "pullback"
    RANGE = "range"


class SetupStatus(str, Enum):
    UNAVAILABLE = "unavailable"
    NO_CLEAR_SETUP = "no_clear_setup"
    DEVELOPING = "developing"
    PENDING_CONFIRMATION = "pending_confirmation"
    CONFIRMED = "confirmed"
    FAILED = "failed"


class SetupDirection(str, Enum):
    BULLISH = "bullish"
    BEARISH = "bearish"
    NEUTRAL = "neutral"
    UNAVAILABLE = "unavailable"


class LevelSide(str, Enum):
    SUPPORT = "support"
    RESISTANCE = "resistance"


class LevelQualityBand(str, Enum):
    UNAVAILABLE = "unavailable"
    WEAK = "weak"
    USABLE = "usable"
    STRONG = "strong"


class VolumeState(str, Enum):
    UNAVAILABLE = "unavailable"
    WEAK = "weak"
    NEUTRAL = "neutral"
    ALIGNED = "aligned"
    CONTRADICTORY = "contradictory"


class CatalystKind(str, Enum):
    UNAVAILABLE = "unavailable"
    COMPANY_SPECIFIC = "company_specific"
    SECTOR_DRIVEN = "sector_driven"
    GENERIC_OR_WEAK = "generic_or_weak"
    NONE_FOUND = "none_found"


class TradeIntelQuestionFocus(str, Enum):
    SETUP = "setup"
    INVALIDATION = "invalidation"
    CONFIRMATION = "confirmation"


@dataclass(frozen=True)
class TradeIntelRequest:
    symbol: str
    question: str = ""
    degraded: bool = False


@dataclass(frozen=True)
class SetupClassification:
    kind: SetupKind
    status: SetupStatus
    direction: SetupDirection
    evidence: tuple[str, ...] = field(default_factory=tuple)
    limitations: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if self.kind is SetupKind.NONE:
            valid_statuses = {
                SetupStatus.NO_CLEAR_SETUP,
                SetupStatus.UNAVAILABLE,
            }
        else:
            valid_statuses = {
                SetupStatus.DEVELOPING,
                SetupStatus.PENDING_CONFIRMATION,
                SetupStatus.CONFIRMED,
                SetupStatus.FAILED,
            }

        if self.status not in valid_statuses:
            raise ValueError(
                f"Invalid MV-TIC setup combination: {self.kind.value} cannot pair "
                f"with {self.status.value}."
            )


@dataclass(frozen=True)
class LevelAnchor:
    price: float
    side: LevelSide
    source: str
    touch_count: int
    source_strength: int
    quality_band: LevelQualityBand
    evidence: tuple[str, ...] = field(default_factory=tuple)
    limitations: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class BreakValidation:
    direction: SetupDirection
    anchor: LevelAnchor | None
    status: SetupStatus
    closed_through: bool | None
    held_through: bool | None
    failed_pattern: bool | None
    evidence: tuple[str, ...] = field(default_factory=tuple)
    limitations: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class VolumeConfirmation:
    state: VolumeState
    relative_volume: float | None
    relative_volume_required: float
    direction_aligned: bool | None
    reliable: bool
    evidence: tuple[str, ...] = field(default_factory=tuple)
    limitations: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class CatalystClassification:
    kind: CatalystKind
    latest_age_hours: float | None
    evidence: tuple[str, ...] = field(default_factory=tuple)
    limitations: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class SessionContext:
    current_session: str
    premarket_detected: bool | None
    after_hours_detected: bool | None
    premarket_change_pct: float | None
    abnormal_move: bool | None
    overnight_support: float | None
    overnight_resistance: float | None
    anchor_overlap: bool | None
    evidence: tuple[str, ...] = field(default_factory=tuple)
    limitations: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class InvalidationCondition:
    anchor_price: float | None
    condition: str
    timeframe: str
    derivation: str
    limitations: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class SetupStructure:
    setup: SetupClassification
    support_anchor: LevelAnchor | None
    resistance_anchor: LevelAnchor | None
    invalidation: InvalidationCondition
    confirmation_needed: tuple[str, ...]
    limitations: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class ConfidenceCap:
    maximum_score: int
    reason: str


@dataclass(frozen=True)
class TradeIntelConfidence:
    base_score: int
    final_score: int
    band: str
    caps_applied: tuple[ConfidenceCap, ...] = field(default_factory=tuple)
    reason: str = ""


@dataclass(frozen=True)
class TradeIntelContext:
    setup: SetupClassification
    structure: SetupStructure
    volume_confirmation: VolumeConfirmation
    catalyst: CatalystClassification
    session_context: SessionContext
    confidence: TradeIntelConfidence
    limitations: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if self.structure.setup != self.setup:
            raise ValueError(
                "TradeIntelContext setup must match SetupStructure.setup."
            )


@dataclass(frozen=True)
class TradeIntelResult:
    request: TradeIntelRequest
    symbol: str
    setup: SetupClassification
    support_anchor: LevelAnchor | None
    resistance_anchor: LevelAnchor | None
    volume_confirmation: VolumeConfirmation
    catalyst: CatalystClassification
    session_context: SessionContext
    confirmation_needed: tuple[str, ...]
    invalidation: InvalidationCondition
    confidence: TradeIntelConfidence
    analysis_confidence_caps: tuple[str, ...]
    data_status: DataStatus
    limitations: tuple[str, ...] = field(default_factory=tuple)
    advisory_note: str = "This is research context, not an instruction to trade."
