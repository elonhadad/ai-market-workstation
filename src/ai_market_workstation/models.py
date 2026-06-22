"""Typed contracts shared by the workstation skeleton."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Generic, TypeVar

if TYPE_CHECKING:
    from ai_market_workstation.technical.models import TechnicalAnalysis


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
class PriorSessionComparisonCloseSource:
    source: str
    actual_market_data_type: int | None = None


@dataclass(frozen=True)
class Quote:
    symbol: str
    last: float
    timestamp: str
    volume: int | None = None
    extended_hours_available: bool = False
    prior_session_comparison_close: float | None = None
    prior_session_comparison_close_source: PriorSessionComparisonCloseSource | None = None
    prior_session_comparison_close_semantics: str | None = None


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
    prior_session_comparison_close: float | None = None
    premarket_price: float | None = None
    premarket_price_timestamp: str | None = None
    premarket_change_pct: float | None = None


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
    technical_analysis: TechnicalAnalysis | None = None


class PortfolioQuestionKind(str, Enum):
    BRIEFING = "briefing"
    BIGGEST_RISK = "biggest_risk"
    CHANGES = "changes"
    ATTENTION = "attention"
    STRONGEST = "strongest"
    CLOSEST_TO_SUPPORT = "closest_to_support"
    HURTING = "hurting"
    CARRYING = "carrying"
    RANK_RISK = "rank_risk"
    RANK_STRENGTH = "rank_strength"
    PREMARKET = "premarket"
    AFTER_HOURS = "after_hours"
    EXTENDED_HOURS = "extended_hours"


@dataclass(frozen=True)
class PortfolioAnalysisRequest:
    question: str = ""
    kind: PortfolioQuestionKind = PortfolioQuestionKind.BRIEFING
    mode: AnalysisMode = AnalysisMode.DEEP
    degraded: bool = False


@dataclass(frozen=True)
class PortfolioPositionAssessment:
    symbol: str
    quantity: float
    market_value: float | None
    pnl: float | None
    pnl_pct: float | None
    pnl_source: str
    concentration_pct: float | None
    correlation_cluster: str | None
    latest_price: float | None
    support: float | None
    resistance: float | None
    distance_to_support_pct: float | None
    technical_score: int | None
    technical_trend: str | None
    confidence_score: int
    confidence_band: str
    freshness: Freshness
    data_quality_flags: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()
    analysis: AnalysisResult | None = None
    prior_session_comparison_close: float | None = None
    prior_session_comparison_close_source: PriorSessionComparisonCloseSource | None = None
    prior_session_comparison_close_semantics: str | None = None
    premarket_price: float | None = None
    premarket_price_timestamp: str | None = None
    premarket_change_pct: float | None = None


@dataclass(frozen=True)
class PortfolioSessionItem:
    symbol: str
    premarket_detected: bool
    after_hours_detected: bool
    regular_detected: bool
    overnight_gap_pct: float | None
    overnight_support: float | None
    overnight_resistance: float | None
    abnormal_move: bool
    note: str
    prior_session_comparison_close: float | None = None
    prior_session_comparison_close_source: PriorSessionComparisonCloseSource | None = None
    prior_session_comparison_close_semantics: str | None = None
    premarket_price: float | None = None
    premarket_price_timestamp: str | None = None
    premarket_change_pct: float | None = None
    observed_market_date_et: str | None = None
    session_date_valid: bool | None = None
    session_validation_reason: str | None = None


@dataclass(frozen=True)
class PortfolioSessionSummary:
    requested_session: str
    holdings_total: int
    summaries_available: int
    activity_symbols: tuple[str, ...]
    abnormal_symbols: tuple[str, ...]
    items: tuple[PortfolioSessionItem, ...]
    limitations: tuple[str, ...] = ()
    biggest_premarket_gainer: PortfolioSessionItem | None = None
    biggest_premarket_loser: PortfolioSessionItem | None = None
    weighted_premarket_move_pct: float | None = None
    weighted_positions_count: int = 0
    weighted_market_value_coverage_pct: float | None = None
    requested_market_date_et: str | None = None
    latest_observed_market_date_et: str | None = None
    session_started: bool | None = None
    current_date_positions_count: int = 0


@dataclass(frozen=True)
class PortfolioRankingExplanation:
    ranking_name: str
    symbol: str
    rank: int
    score: float
    formula: str
    included_components: tuple[str, ...]
    omitted_components: tuple[str, ...]
    evidence: tuple[str, ...]
    limitations: tuple[str, ...]
    plain_english: str


@dataclass(frozen=True)
class PortfolioRankingItem:
    symbol: str
    score: float
    label: str
    explanation: str
    evidence: tuple[str, ...]
    method: str
    limitations: tuple[str, ...] = ()


@dataclass(frozen=True)
class PortfolioRankings:
    biggest_loss: tuple[PortfolioRankingItem, ...]
    largest_position: tuple[PortfolioRankingItem, ...]
    closest_to_support: tuple[PortfolioRankingItem, ...]
    weakest_technical: tuple[PortfolioRankingItem, ...]
    strongest_technical: tuple[PortfolioRankingItem, ...]
    biggest_positive_contributor: tuple[PortfolioRankingItem, ...]
    biggest_negative_contributor: tuple[PortfolioRankingItem, ...]
    highest_data_quality_risk: tuple[PortfolioRankingItem, ...]
    stale_data_risk: tuple[PortfolioRankingItem, ...]


@dataclass(frozen=True)
class PortfolioConfidenceBreakdown:
    final_score: int
    band: str
    data: int
    portfolio: int
    technical: int
    freshness: int
    coverage: int
    caps_applied: tuple[str, ...] = ()
    penalties_applied: tuple[str, ...] = ()
    reason: str = ""


@dataclass(frozen=True)
class PortfolioAnalysisResult:
    request: PortfolioAnalysisRequest
    positions_provider: str
    positions_freshness: Freshness
    positions_timestamp: str | None
    positions_available: bool
    assessments: tuple[PortfolioPositionAssessment, ...]
    rankings: PortfolioRankings | None
    confidence: PortfolioConfidenceBreakdown
    summary: str
    biggest_risk: PortfolioRankingItem | None
    strongest_current_read: PortfolioRankingItem | None
    attention_first: PortfolioRankingItem | None
    changed_latest_session: str
    limitations: tuple[str, ...]
    sections: dict[str, str]
    session_summary: PortfolioSessionSummary | None = None


class SnapshotKind(str, Enum):
    CAPTURE = "capture"
    REVIEW = "review"
    MANUAL_VALIDATION = "manual_validation"


class PortfolioSnapshotRankName(str, Enum):
    ATTENTION_FIRST = "attention_first"
    BIGGEST_DAMAGE = "biggest_damage"
    CLOSEST_TO_SUPPORT = "closest_to_support"
    WEAKEST_TECHNICAL = "weakest_technical"
    STRONGEST_TECHNICAL = "strongest_technical"
    LARGEST_EXPOSURE = "largest_exposure"
    CARRYING_POSITIVE_CONTRIBUTOR = "carrying_positive_contributor"


@dataclass(frozen=True)
class PortfolioScope:
    portfolio_scope_id: str
    account_alias_hash: str | None = None
    label: str | None = None


@dataclass(frozen=True)
class PortfolioSnapshotVersionMetadata:
    snapshot_schema_version: int
    engine_version: str
    confidence_model_version: str
    pi_version: str


@dataclass(frozen=True)
class PortfolioSnapshotPosition:
    canonical_symbol: str
    provider_symbol: str
    instrument_id: str | None
    currency: str
    security_type: str
    quantity: float
    market_value: float | None
    broker_pnl: float | None
    broker_pnl_pct: float | None
    pnl_source: str
    support_distance_pct: float | None
    support: float | None
    latest_price: float | None
    technical_score: int | None
    technical_trend: str | None
    attention_score: float | None
    data_quality_score: float | None
    health_score_inputs: dict[str, float | None] = field(default_factory=dict)
    confidence_score: int = 0
    confidence_band: str = "unavailable"
    freshness: Freshness = Freshness.UNAVAILABLE
    data_quality_flags: tuple[str, ...] = field(default_factory=tuple)
    limitations: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class PortfolioSnapshotRanking:
    ranking_name: PortfolioSnapshotRankName
    ranking_method: str
    ranking_version: str
    canonical_symbol: str
    rank: int
    score: float
    label: str
    evidence: tuple[str, ...] = field(default_factory=tuple)
    limitations: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class PortfolioSnapshot:
    snapshot_id: int | None
    scope: PortfolioScope
    snapshot_kind: SnapshotKind
    review_note: str | None
    captured_at_utc: str
    captured_at_israel: str
    market_date_et: str
    market_session: str
    source: str
    positions_provider: str
    positions_freshness: Freshness
    positions_timestamp: str | None
    position_count: int
    total_market_value: float | None
    total_broker_reported_pnl: float | None
    total_estimated_pnl: float | None
    portfolio_confidence: int
    confidence_band: str
    version: PortfolioSnapshotVersionMetadata
    limitations: tuple[str, ...] = field(default_factory=tuple)
    positions: tuple[PortfolioSnapshotPosition, ...] = field(default_factory=tuple)
    rankings: tuple[PortfolioSnapshotRanking, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class PortfolioSnapshotMetadata:
    snapshot_id: int
    scope: PortfolioScope
    snapshot_kind: SnapshotKind
    review_note: str | None
    captured_at_utc: str
    captured_at_israel: str
    market_date_et: str
    market_session: str
    position_count: int
    portfolio_confidence: int
    confidence_band: str
    version: PortfolioSnapshotVersionMetadata
    limitations: tuple[str, ...] = field(default_factory=tuple)


class PortfolioComparisonBaseline(str, Enum):
    PREVIOUS = "previous"
    YESTERDAY = "yesterday"
    LAST_REVIEW = "last_review"


class PortfolioPositionChangeStatus(str, Enum):
    UNCHANGED = "unchanged"
    ADDED = "added"
    REMOVED = "removed"


@dataclass(frozen=True)
class PortfolioComparisonRequest:
    portfolio_scope_id: str
    baseline: PortfolioComparisonBaseline = PortfolioComparisonBaseline.PREVIOUS
    current_snapshot_id: int | None = None


@dataclass(frozen=True)
class PositionChange:
    canonical_symbol: str
    status: PortfolioPositionChangeStatus
    baseline_quantity: float | None
    current_quantity: float | None
    quantity_change: float | None
    quantity_changed: bool
    broker_pnl_change: float | None
    broker_pnl_pct_change: float | None
    market_value_change: float | None
    support_distance_change_pct: float | None
    technical_score_change: int | None
    attention_score_change: float | None
    data_quality_score_change: float | None
    confidence_change: int | None
    broker_pnl_direction: str
    limitations: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class RankingChange:
    ranking_name: PortfolioSnapshotRankName
    baseline_symbol: str | None
    current_symbol: str | None
    baseline_rank: int | None
    current_rank: int | None
    changed_holder: bool
    movement_available: bool
    ranking_method: str | None
    ranking_version: str | None
    limitations: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class ComparisonConfidence:
    score: int
    band: str
    caps_applied: tuple[str, ...] = field(default_factory=tuple)
    limitations: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class PortfolioComparisonResult:
    request: PortfolioComparisonRequest
    comparable: bool
    portfolio_scope_id: str
    current_snapshot_id: int | None
    baseline_snapshot_id: int | None
    comparison_interval: str
    snapshot_count_used: int
    current_market_date_et: str | None
    baseline_market_date_et: str | None
    position_changes: tuple[PositionChange, ...] = field(default_factory=tuple)
    ranking_changes: tuple[RankingChange, ...] = field(default_factory=tuple)
    confidence: ComparisonConfidence | None = None
    limitations: tuple[str, ...] = field(default_factory=tuple)
    summary: str = ""


class PortfolioPI3QuestionKind(str, Enum):
    TREND = "trend"
    WEEKLY_SUMMARY = "weekly_summary"
    RECURRING_RISKS = "recurring_risks"
    HEALTH = "health"
    REVIEW = "review"


class PortfolioTrendWindowPolicy(str, Enum):
    LOOKBACK_DAYS = "lookback_days"
    WEEK_TO_DATE = "week_to_date"
    LAST_COMPLETED_WEEK = "last_completed_week"
    CUSTOM_MARKET_DATE_RANGE = "custom_market_date_range"
    ALL_AVAILABLE = "all_available"


@dataclass(frozen=True)
class PortfolioTrendWindowRequest:
    policy: PortfolioTrendWindowPolicy = PortfolioTrendWindowPolicy.LOOKBACK_DAYS
    lookback_days: int = 7
    anchor_market_date_et: str | None = None
    start_market_date_et: str | None = None
    end_market_date_et: str | None = None
    include_intraday_duplicates: bool = False


@dataclass(frozen=True)
class PortfolioPI3VersionMetadata:
    pi_version: str
    trend_window_policy_version: str
    compatibility_model_version: str
    materiality_model_version: str
    health_score_version: str | None = None


@dataclass(frozen=True)
class PortfolioPI3Request:
    portfolio_scope_id: str
    question: str = ""
    kind: PortfolioPI3QuestionKind = PortfolioPI3QuestionKind.TREND
    window: PortfolioTrendWindowRequest = field(default_factory=PortfolioTrendWindowRequest)
    current_snapshot_id: int | None = None


@dataclass(frozen=True)
class PortfolioTrendWindowSelection:
    request: PortfolioTrendWindowRequest
    portfolio_scope_id: str
    policy_version: str
    anchor_market_date_et: str | None
    start_market_date_et: str | None
    end_market_date_et: str | None
    snapshots: tuple[PortfolioSnapshot, ...] = field(default_factory=tuple)
    selected_snapshot_ids: tuple[int | None, ...] = field(default_factory=tuple)
    excluded_snapshot_ids: tuple[int | None, ...] = field(default_factory=tuple)
    limitations: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class PortfolioPI3CompatibilityValidation:
    model_version: str
    comparable: bool
    trend_available: bool
    rank_trend_available: bool
    health_movement_available: bool
    portfolio_scope_id: str | None
    snapshot_count: int
    schema_versions: tuple[int, ...] = field(default_factory=tuple)
    engine_versions: tuple[str, ...] = field(default_factory=tuple)
    confidence_model_versions: tuple[str, ...] = field(default_factory=tuple)
    pi_versions: tuple[str, ...] = field(default_factory=tuple)
    ranking_versions: tuple[str, ...] = field(default_factory=tuple)
    confidence_caps: tuple[str, ...] = field(default_factory=tuple)
    blocking_reasons: tuple[str, ...] = field(default_factory=tuple)
    limitations: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class PortfolioHealthComponent:
    name: str
    label: str
    score: float | None
    weight: float
    category: str
    available: bool
    coverage_driven: bool = False
    effective_score: float | None = None
    weighted_score: float | None = None
    evidence: tuple[str, ...] = field(default_factory=tuple)
    limitations: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class PortfolioHealthScore:
    snapshot_id: int | None
    score_version: str
    final_score: float
    band: str
    components: tuple[PortfolioHealthComponent, ...]
    coverage_pct: float
    available_field_count: int
    total_field_count: int
    confidence_caps: tuple[str, ...] = field(default_factory=tuple)
    limitations: tuple[str, ...] = field(default_factory=tuple)


class PortfolioHealthMovementDirection(str, Enum):
    STRONGER = "stronger"
    WEAKER = "weaker"
    MIXED = "mixed"
    UNCHANGED = "unchanged"
    COVERAGE_DRIVEN = "coverage_driven"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class PortfolioHealthComponentDelta:
    name: str
    category: str
    baseline_score: float | None
    current_score: float | None
    delta: float | None
    material: bool
    coverage_driven: bool = False
    baseline_weighted_score: float | None = None
    current_weighted_score: float | None = None
    weighted_delta: float | None = None


@dataclass(frozen=True)
class PortfolioHealthMovement:
    direction: PortfolioHealthMovementDirection
    movement_available: bool
    material: bool
    raw_delta: float | None
    baseline_band: str | None
    current_band: str | None
    band_changed: bool
    band_change_confirmed: bool
    coverage_driven: bool
    component_deltas: tuple[PortfolioHealthComponentDelta, ...] = field(default_factory=tuple)
    confidence_caps: tuple[str, ...] = field(default_factory=tuple)
    blocking_reasons: tuple[str, ...] = field(default_factory=tuple)
    limitations: tuple[str, ...] = field(default_factory=tuple)


class PortfolioTrendDirection(str, Enum):
    IMPROVING = "improving"
    DETERIORATING = "deteriorating"
    INCREASING = "increasing"
    DECREASING = "decreasing"
    MIXED = "mixed"
    FLAT = "flat"
    VOLATILE = "volatile"
    INSUFFICIENT_HISTORY = "insufficient_history"
    NOT_COMPARABLE = "not_comparable"
    DELTA_ONLY = "delta_only"
    RANK_CHURN = "rank_churn"
    CHANGED = "changed"
    COVERAGE_DRIVEN = "coverage_driven"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class PortfolioTrendPoint:
    snapshot_id: int | None
    captured_at_utc: str
    captured_at_israel: str
    market_date_et: str
    value: float | None


@dataclass(frozen=True)
class PortfolioMetricTrend:
    metric_name: str
    subject: str
    direction: PortfolioTrendDirection
    trend_available: bool
    delta_available: bool
    material: bool
    baseline_value: float | None
    current_value: float | None
    delta: float | None
    threshold: float | None
    interval_directions: tuple[int, ...] = field(default_factory=tuple)
    points: tuple[PortfolioTrendPoint, ...] = field(default_factory=tuple)
    coverage_driven: bool = False
    confidence_caps: tuple[str, ...] = field(default_factory=tuple)
    limitations: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class PortfolioRankTrendPoint:
    snapshot_id: int | None
    captured_at_utc: str
    captured_at_israel: str
    market_date_et: str
    symbol: str | None
    rank: int | None
    score: float | None


@dataclass(frozen=True)
class PortfolioRankTrend:
    ranking_name: PortfolioSnapshotRankName
    direction: PortfolioTrendDirection
    trend_available: bool
    delta_available: bool
    material: bool
    rank_churn: bool
    baseline_symbol: str | None
    current_symbol: str | None
    baseline_rank: int | None
    current_rank: int | None
    rank_delta: int | None
    score_delta: float | None
    points: tuple[PortfolioRankTrendPoint, ...] = field(default_factory=tuple)
    confidence_caps: tuple[str, ...] = field(default_factory=tuple)
    limitations: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class PortfolioTrendResult:
    window: PortfolioTrendWindowSelection
    compatibility: PortfolioPI3CompatibilityValidation
    result_available: bool
    trend_available: bool
    snapshot_ids: tuple[int | None, ...]
    independent_snapshot_ids: tuple[int | None, ...]
    independent_snapshot_count: int
    excluded_duplicate_snapshot_ids: tuple[int | None, ...] = field(default_factory=tuple)
    excluded_near_duplicate_snapshot_ids: tuple[int | None, ...] = field(default_factory=tuple)
    metric_trends: tuple[PortfolioMetricTrend, ...] = field(default_factory=tuple)
    rank_trends: tuple[PortfolioRankTrend, ...] = field(default_factory=tuple)
    health_trend: PortfolioMetricTrend | None = None
    confidence_caps: tuple[str, ...] = field(default_factory=tuple)
    limitations: tuple[str, ...] = field(default_factory=tuple)


class PortfolioRecurringRiskStatus(str, Enum):
    UNAVAILABLE = "unavailable"
    ABSENT = "absent"
    RECURRING = "recurring"
    PERSISTENT = "persistent"
    NEWLY_RECURRING = "newly_recurring"
    HISTORICAL_RESOLVED = "historical_resolved"
    RANK_CHURN = "rank_churn"


@dataclass(frozen=True)
class PortfolioRecurringRisk:
    lens: str
    symbol: str
    category: str
    status: PortfolioRecurringRiskStatus
    recurrence_available: bool
    active: bool
    persistent: bool
    occurrence_count: int
    independent_snapshot_count: int
    observed_snapshot_ids: tuple[int | None, ...] = field(default_factory=tuple)
    first_observed_snapshot_id: int | None = None
    latest_observed_snapshot_id: int | None = None
    latest_snapshot_id: int | None = None
    confidence: int = 0
    data_quality_driven: bool = False
    rank_churn: bool = False
    evidence: tuple[str, ...] = field(default_factory=tuple)
    confidence_caps: tuple[str, ...] = field(default_factory=tuple)
    limitations: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class PortfolioRecurringRiskResult:
    window: PortfolioTrendWindowSelection
    compatibility: PortfolioPI3CompatibilityValidation
    result_available: bool
    recurrence_available: bool
    snapshot_ids: tuple[int | None, ...]
    independent_snapshot_ids: tuple[int | None, ...]
    independent_snapshot_count: int
    excluded_duplicate_snapshot_ids: tuple[int | None, ...] = field(default_factory=tuple)
    excluded_near_duplicate_snapshot_ids: tuple[int | None, ...] = field(default_factory=tuple)
    risks: tuple[PortfolioRecurringRisk, ...] = field(default_factory=tuple)
    confidence: int = 0
    confidence_caps: tuple[str, ...] = field(default_factory=tuple)
    limitations: tuple[str, ...] = field(default_factory=tuple)


class PortfolioChangeExplanationDirection(str, Enum):
    UNAVAILABLE = "unavailable"
    NO_MATERIAL_CHANGE = "no_material_change"
    IMPROVEMENT = "improvement"
    DETERIORATION = "deterioration"
    MIXED = "mixed"
    COVERAGE_DRIVEN = "coverage_driven"


class PortfolioChangeExplanationScope(str, Enum):
    UNAVAILABLE = "unavailable"
    NO_MATERIAL_CHANGE = "no_material_change"
    METRIC_SPECIFIC = "metric_specific"
    BROAD_INTERPRETIVE = "broad_interpretive"
    MIXED = "mixed"
    COVERAGE_DRIVEN = "coverage_driven"


@dataclass(frozen=True)
class PortfolioChangeMetricEvidence:
    metric_name: str
    subject: str
    direction: PortfolioTrendDirection
    contribution: str
    material: bool
    coverage_driven: bool
    baseline_value: float | None
    current_value: float | None
    delta: float | None
    threshold: float | None
    limitations: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class PortfolioChangeExplanationResult:
    window: PortfolioTrendWindowSelection
    compatibility: PortfolioPI3CompatibilityValidation
    subject: str
    result_available: bool
    explanation_available: bool
    direction: PortfolioChangeExplanationDirection
    explanation_scope: PortfolioChangeExplanationScope
    snapshot_ids: tuple[int | None, ...]
    independent_snapshot_ids: tuple[int | None, ...]
    material_metrics: tuple[PortfolioChangeMetricEvidence, ...] = field(default_factory=tuple)
    all_metric_evidence: tuple[PortfolioChangeMetricEvidence, ...] = field(default_factory=tuple)
    rank_confirmations: tuple[str, ...] = field(default_factory=tuple)
    rank_conflicts: tuple[str, ...] = field(default_factory=tuple)
    recurring_risk_confirmations: tuple[str, ...] = field(default_factory=tuple)
    recurring_risk_conflicts: tuple[str, ...] = field(default_factory=tuple)
    broad_interpretive_movement: bool = False
    material_metric_count: int = 0
    strong_single_metric: bool = False
    coverage_driven: bool = False
    pnl_source_mismatch: bool = False
    confidence: int = 0
    confidence_caps: tuple[str, ...] = field(default_factory=tuple)
    limitations: tuple[str, ...] = field(default_factory=tuple)


class PortfolioWeeklySummaryMode(str, Enum):
    UNAVAILABLE = "unavailable"
    CURRENT_STATUS_ONLY = "current_status_only"
    START_TO_END = "start_to_end"
    TREND = "trend"


class PortfolioReviewWorkflow(str, Enum):
    WEEKLY_SUMMARY = "weekly_summary"
    LAST_REVIEW = "last_review"
    LATEST_STATUS = "latest_status"
    PREVIOUS = "previous"
    YESTERDAY = "yesterday"


class PortfolioReviewSignalKind(str, Enum):
    CURRENT_STATUS = "current_status"
    ONE_TIME = "one_time"
    RECURRING = "recurring"
    PERSISTENT = "persistent"
    MIXED = "mixed"
    DATA_QUALITY = "data_quality"


@dataclass(frozen=True)
class PortfolioReviewQueueItem:
    subject: str
    subject_type: str
    risk_review_priority: int
    review_reason: str
    signal_kind: PortfolioReviewSignalKind
    evidence_snapshot_ids: tuple[int | None, ...]
    current_rank_or_metric: str
    trend_direction: PortfolioTrendDirection
    confidence: int
    suggested_review_question: str
    recurring_signal: bool = False
    limitations: tuple[str, ...] = field(default_factory=tuple)
    confidence_caps: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class PortfolioWeeklySummaryResult:
    request: PortfolioPI3Request
    window: PortfolioTrendWindowSelection
    compatibility: PortfolioPI3CompatibilityValidation
    result_available: bool
    week_label: str
    week_start_market_date_et: str | None
    week_end_market_date_et: str | None
    week_to_date: bool
    completed_week: bool
    summary_mode: PortfolioWeeklySummaryMode
    snapshot_ids: tuple[int | None, ...]
    independent_snapshot_ids: tuple[int | None, ...]
    expected_market_dates_et: tuple[str, ...] = field(default_factory=tuple)
    captured_market_dates_et: tuple[str, ...] = field(default_factory=tuple)
    no_capture_market_dates_et: tuple[str, ...] = field(default_factory=tuple)
    current_health_score: PortfolioHealthScore | None = None
    health_direction: PortfolioTrendDirection = PortfolioTrendDirection.UNAVAILABLE
    trend_result: PortfolioTrendResult | None = None
    recurring_risk_result: PortfolioRecurringRiskResult | None = None
    change_explanations: tuple[PortfolioChangeExplanationResult, ...] = field(default_factory=tuple)
    top_recurring_risks: tuple[PortfolioRecurringRisk, ...] = field(default_factory=tuple)
    material_improvements: tuple[PortfolioChangeExplanationResult, ...] = field(default_factory=tuple)
    material_deteriorations: tuple[PortfolioChangeExplanationResult, ...] = field(default_factory=tuple)
    mixed_explanations: tuple[PortfolioChangeExplanationResult, ...] = field(default_factory=tuple)
    rank_movements: tuple[PortfolioRankTrend, ...] = field(default_factory=tuple)
    review_queue: tuple[PortfolioReviewQueueItem, ...] = field(default_factory=tuple)
    weekly_trend_available: bool = False
    low_confidence: bool = False
    no_material_movers: bool = False
    confidence: int = 0
    confidence_caps: tuple[str, ...] = field(default_factory=tuple)
    limitations: tuple[str, ...] = field(default_factory=tuple)
    advisory_note: str = "Risk-review context only; not an order or recommendation."


@dataclass(frozen=True)
class PortfolioReviewAssistantResult:
    request: PortfolioPI3Request
    workflow: PortfolioReviewWorkflow
    result_available: bool
    review_available: bool
    review_scope: str
    queue_priority_basis: str = "risk_review"
    review_queue: tuple[PortfolioReviewQueueItem, ...] = field(default_factory=tuple)
    weekly_summary: PortfolioWeeklySummaryResult | None = None
    window: PortfolioTrendWindowSelection | None = None
    trend_result: PortfolioTrendResult | None = None
    recurring_risk_result: PortfolioRecurringRiskResult | None = None
    change_explanations: tuple[PortfolioChangeExplanationResult, ...] = field(default_factory=tuple)
    baseline_review_snapshot_id: int | None = None
    current_snapshot_id: int | None = None
    requires_review_snapshot: bool = False
    fresh_snapshot_suggested: bool = False
    snapshot_capture_attempted: bool = False
    confidence: int = 0
    confidence_caps: tuple[str, ...] = field(default_factory=tuple)
    limitations: tuple[str, ...] = field(default_factory=tuple)
    advisory_note: str = "Risk-review context only; not an order or recommendation."


@dataclass(frozen=True)
class PortfolioPI3Result:
    request: PortfolioPI3Request
    version: PortfolioPI3VersionMetadata
    window: PortfolioTrendWindowSelection
    compatibility: PortfolioPI3CompatibilityValidation
    result_available: bool
    summary: str
    limitations: tuple[str, ...] = field(default_factory=tuple)
    sections: dict[str, str] = field(default_factory=dict)
