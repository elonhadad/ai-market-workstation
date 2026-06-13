"""Typed contracts shared by the workstation skeleton."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Generic, TypeVar


class Freshness(str, Enum):
    REALTIME = "realtime"
    DELAYED = "delayed"
    RECENT_CACHE = "recent_cache"
    STALE_CACHE = "stale_cache"
    HISTORICAL_ONLY = "historical_only"
    UNAVAILABLE = "unavailable"


class AnalysisMode(str, Enum):
    FAST = "fast"
    DEEP = "deep"


class CostTier(str, Enum):
    FREE = "free"
    FREE_UNOFFICIAL = "free_unofficial"
    METERED = "metered"
    PREMIUM_LOCAL = "premium_local"
    CACHE = "cache"


class ProviderCapability(str, Enum):
    HEALTH = "health"
    ACCOUNT_SUMMARY = "account_summary"
    QUOTE = "quote"
    CANDLES = "candles"
    NEWS = "news"
    POSITION = "position"
    PORTFOLIO = "portfolio"


@dataclass(frozen=True)
class Quote:
    symbol: str
    last: float
    timestamp: str
    volume: int | None = None
    extended_hours_available: bool = False


@dataclass(frozen=True)
class Candle:
    symbol: str
    timeframe: str
    timestamp: str
    open: float
    high: float
    low: float
    close: float
    volume: int
    extended_hours: bool = False


@dataclass(frozen=True)
class NewsItem:
    symbol: str
    headline: str
    source: str
    published_at: str
    classification: str
    reliability: str
    relevance_score: int = 50
    impact_score: int = 0
    is_generic: bool = False
    quality_score: int = 50
    quality_flags: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class Position:
    symbol: str
    quantity: float
    average_cost: float
    market_value: float
    unrealized_pnl: float
    unrealized_pnl_pct: float
    snapshot_time: str
    concentration_pct: float
    correlation_cluster: str | None = None


@dataclass(frozen=True)
class AccountSummary:
    account: str | None
    values: dict[str, str]
    timestamp: str


@dataclass(frozen=True)
class ProviderHealth:
    provider: str
    ok: bool
    message: str
    timestamp: str


T = TypeVar("T")


@dataclass(frozen=True)
class ProviderResult(Generic[T]):
    provider: str
    capability: ProviderCapability
    data: T | None
    timestamp: str | None
    freshness: Freshness
    latency_ms: int
    cost_tier: CostTier
    cached: bool
    fallback_chain: tuple[str, ...] = ()
    confidence_impact: int = 0
    reliability_score: int = 100
    errors: tuple[str, ...] = ()
    is_fallback: bool = False

    @property
    def available(self) -> bool:
        return self.freshness is not Freshness.UNAVAILABLE and not self.errors


@dataclass(frozen=True)
class DataStatus:
    price: ProviderResult[Quote]
    news: ProviderResult[list[NewsItem]]
    volume_reliable: bool
    candles: ProviderResult[list[Candle]] | None = None
    quote_extended_hours_available: bool = False
    candle_extended_hours_available: bool = False
    limitations: tuple[str, ...] = ()

    @property
    def extended_hours_available(self) -> bool:
        return self.quote_extended_hours_available or self.candle_extended_hours_available


@dataclass(frozen=True)
class TechnicalSummary:
    trend: str
    latest_close: float | None
    support: float | None
    resistance: float | None
    volume_available: bool
    candle_count: int
    note: str


@dataclass(frozen=True)
class NewsSummary:
    items: tuple[NewsItem, ...]
    top_items: tuple[NewsItem, ...]
    strong_company_specific_count: int
    sector_specific_count: int
    generic_count: int
    low_quality_count: int
    average_relevance: int
    average_quality: int
    has_strong_company_catalyst: bool
    confidence_impact: int
    explanation: str


@dataclass(frozen=True)
class SectorContext:
    group: str | None
    peers: tuple[str, ...]
    sector_symbols: tuple[str, ...]
    average_peer_change_pct: float | None
    symbol_change_pct: float | None
    sector_trend: str
    divergence: str | None
    correlated_risk_cluster: str | None
    note: str


@dataclass(frozen=True)
class ExtendedHoursSummary:
    premarket_detected: bool
    after_hours_detected: bool
    regular_detected: bool
    overnight_gap_pct: float | None
    overnight_support: float | None
    overnight_resistance: float | None
    abnormal_move: bool
    note: str


@dataclass(frozen=True)
class Contradiction:
    kind: str
    description: str
    penalty: int


@dataclass(frozen=True)
class WatchlistItem:
    symbol: str
    change_pct: float | None
    volume: int | None
    trend: str
    cluster: str | None


@dataclass(frozen=True)
class WatchlistSummary:
    strongest: tuple[WatchlistItem, ...]
    weakest: tuple[WatchlistItem, ...]
    unusual_volume: tuple[WatchlistItem, ...]
    sector_divergence: tuple[str, ...]
    correlated_risk_clusters: tuple[str, ...]
    note: str


@dataclass(frozen=True)
class TaxonomyProfile:
    key: str
    label: str
    symbols: tuple[str, ...]
    peers: tuple[str, ...]
    sector_symbols: tuple[str, ...]
    cluster: str | None
    narrative_tags: tuple[str, ...]
    themes: tuple[str, ...] = ()


@dataclass(frozen=True)
class NarrativeSignal:
    tag: str
    label: str
    strength: int
    evidence_types: tuple[str, ...]
    status: str
    explanation: str


@dataclass(frozen=True)
class NarrativeSummary:
    primary: NarrativeSignal | None
    signals: tuple[NarrativeSignal, ...]
    confidence_impact: int
    explanation: str


@dataclass(frozen=True)
class MemoryObservation:
    symbol_or_group: str
    memory_type: str
    summary: str
    narrative_tags: tuple[str, ...]
    confidence_at_time: int | None
    outcome_status: str | None
    created_at: str


@dataclass(frozen=True)
class OutcomeObservation:
    symbol: str
    horizon: str
    observed_move: float | None
    outcome_label: str
    notes: str
    evaluated_at: str


@dataclass(frozen=True)
class MemorySummary:
    observations: tuple[MemoryObservation, ...]
    outcomes: tuple[OutcomeObservation, ...]
    recurring_patterns: tuple[str, ...]
    confidence_impact: int
    explanation: str


@dataclass(frozen=True)
class ExplainabilitySummary:
    primary_interpretation: str
    supporting_evidence: tuple[str, ...]
    why_it_may_be_wrong: tuple[str, ...]
    contradictions: tuple[str, ...]
    missing_data: tuple[str, ...]
    freshness_impact: str
    confidence_effects: tuple[str, ...]


@dataclass(frozen=True)
class ProvenanceEntry:
    provider: str
    capability: ProviderCapability
    timestamp: str | None
    freshness: Freshness
    cached: bool
    fallback_chain: tuple[str, ...]
    confidence_impact: int


@dataclass(frozen=True)
class ConfidenceBreakdown:
    final_score: int
    band: str
    technical: int
    news: int
    data: int
    sector: int
    narrative: int | None = None
    memory: int | None = None
    position: int | None = None
    news_relevance: int | None = None
    news_quality: int | None = None
    caps_applied: tuple[str, ...] = ()
    penalties_applied: tuple[str, ...] = ()
    reason: str = ""


@dataclass(frozen=True)
class AnalysisRequest:
    symbol: str
    mode: AnalysisMode = AnalysisMode.FAST
    degraded: bool = False


@dataclass(frozen=True)
class AnalysisResult:
    symbol: str
    mode: AnalysisMode
    is_held: bool
    position: Position | None
    data_status: DataStatus
    confidence: ConfidenceBreakdown
    sections: dict[str, str]
    technical: TechnicalSummary | None = None
    news_summary: NewsSummary | None = None
    sector_context: SectorContext | None = None
    extended_hours: ExtendedHoursSummary | None = None
    narrative_summary: NarrativeSummary | None = None
    memory_summary: MemorySummary | None = None
    explainability: ExplainabilitySummary | None = None
    contradictions: tuple[Contradiction, ...] = ()
    provenance: tuple[ProvenanceEntry, ...] = field(default_factory=tuple)
