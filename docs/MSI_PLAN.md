# Market Scanning Intelligence (MSI) Plan

This document plans Market Scanning Intelligence (MSI) only. It does not
implement runtime behavior. Do not implement or commit runtime code from this
plan until the plan is reviewed and approved.

MSI answers one primary question:

> What deserves my attention today?

The answer must be bounded, current, explainable, and conservative. MSI scans a
named watchlist or universe, discovers time-sensitive research candidates,
ranks them, and explains why each candidate matters now. It does not turn rank
order into a trade queue. It does not tell the user to buy, sell, hold, add,
trim, enter, exit, or place an order.

MSI is the cross-symbol discovery layer:

- PI-1 ranks current held-position risk and strength.
- PI-2 stores and compares explicit portfolio snapshots.
- PI-3 analyzes portfolio trends, recurring risks, health, and review queues.
- TIC evaluates the quality and conditions of a setup on a known symbol.
- MSI discovers which symbols in a bounded market scope are worth researching
  first, then uses TIC and existing engine evidence to explain the result.

The distinction is important:

- TIC answers, "Is this a real setup?"
- MSI answers, "Which setups, events, or unusual conditions should I inspect
  first?"

## Primary Answer Contract

For a request such as:

```text
What deserves my attention today?
```

MSI must answer:

1. What scope was actually scanned.
2. How much of that scope had usable data.
3. Which candidates deserve review first.
4. Why each candidate matters now.
5. Whether the candidate is constructive, defensive, event-driven, or mixed.
6. What evidence produced the rank.
7. What evidence is missing or contradictory.
8. Whether earnings or another scheduled event changes the interpretation.
9. What confidence and data-quality caps apply.
10. Which candidates were excluded and why.

MSI must not imply that it scanned "the market" when it scanned only a
watchlist, taxonomy group, index membership file, or provider-supported subset.
The scope name, membership source, membership timestamp, eligible count,
analyzed count, and excluded count must be visible.

If no default scope is configured, the unqualified question must fail closed:

```text
No default daily-attention scope is configured. Choose a named watchlist or
universe; no market-wide scan was inferred.
```

If the scan finds no qualifying candidate, that is a valid result:

```text
No candidate in the scanned scope has a sufficiently supported "why now" case.
```

MSI must never manufacture a top opportunity merely because the output shape
expects a ranked list.

## Goals

MSI should let the workstation answer questions such as:

- What deserves my attention today?
- Scan my default watchlist.
- Scan the semiconductor universe.
- Which names have the strongest supported opportunity scores?
- Which setups are emerging but not yet confirmed?
- Which symbols combine relative volume, momentum, and sector strength?
- Which names have a fresh company-specific catalyst?
- Which symbols report earnings soon?
- Which post-earnings reactions deserve review?
- Which names are moving with their sector, and which are diverging?
- Where is momentum improving or deteriorating?
- Which candidates have a clear setup rather than only a large price move?
- Why is `SYMBOL` ranked above `OTHER`?
- Which candidates are high-priority but low-confidence?
- Which candidates were excluded because the data was stale or incomplete?
- What is the best-supported "why now" case in this scope?

The output must be useful for:

- user-maintained watchlists;
- taxonomy groups already defined in `config/symbols.yaml`;
- explicit symbol lists;
- bounded named universes with timestamped membership;
- optional held-position overlays without replacing PI-1;
- premarket, regular-session, after-hours, and closed-market review.

## Non-Goals

MSI must not include:

- Order placement, modification, cancellation, or execution.
- Buy, sell, hold, add, trim, short, cover, entry, exit, stop, target-order, or
  position-sizing instructions.
- Autonomous monitoring, alerts, daemons, scheduled scans, or background jobs.
- A promise to scan every listed security unless a complete, timestamped
  universe source and adequate provider capability exist.
- Direct provider calls outside `DataRouter`.
- Agent-side ranking, scoring, or candidate selection as the source of truth.
- A new setup classifier that duplicates TIC.
- A new catalyst-quality model that duplicates TIC.
- Portfolio risk ranking that duplicates PI-1.
- Historical rank-change claims without stored MSI scan snapshots.
- Automatic creation or mutation of watchlists.
- Automatic universe expansion from arbitrary web search results.
- Forecasted returns, win rates, price targets, or probability-of-profit claims.
- A recommendation engine or "best stocks to buy" surface.
- Silent substitution of mock data when configured providers fail.
- Silent removal of symbols whose missing data could materially bias the scan.
- Scanning an unbounded user phrase such as "all stocks" without an approved
  universe definition and resource budget.

## Vocabulary And Wording Boundary

Approved MSI language:

- deserves review;
- attention candidate;
- review priority;
- opportunity score;
- evidence quality;
- setup discovery;
- developing setup;
- event-driven;
- earnings-aware;
- relative-volume confirmation;
- momentum strength;
- sector-relative strength;
- why now;
- confirmation still needed;
- data-limited candidate;
- excluded from ranking;
- research context, not an instruction to trade.

Avoid user-facing labels that imply action:

- buy candidate;
- sell candidate;
- short candidate;
- trade priority;
- action priority;
- entry candidate;
- exit candidate;
- must act;
- act now;
- take the trade;
- best stock to buy;
- highest-conviction trade.

`opportunity_score` means the quality and timeliness of a research opportunity.
It does not mean expected return and does not imply a bullish direction. A
well-supported downside-risk setup can have a high opportunity score because it
is timely and coherent.

`review_priority` means ordering for human review. It does not mean action
priority.

`why_now` means timestamp-supported urgency. It must not use "new", "today",
"just reported", "breaking", or "surging" unless the underlying timestamps and
session context support that wording.

Every top-candidate section must include the boundary:

```text
This is a research-priority ranking, not an instruction to trade.
```

## Current State

The workstation currently has:

- single-symbol analysis through `analyze_with_router`;
- quote, candle, news, position, sector, extended-hours, narrative, memory,
  confidence, explainability, and safety output;
- multi-timeframe technical analysis;
- `IndicatorSet.relative_volume`, based on available candle history;
- taxonomy groups, peers, sector ETFs, market-context symbols, and correlation
  clusters in `config/symbols.yaml`;
- a basic watchlist summary in `sector.analyze_watchlist`;
- a `watchlist` CLI command;
- PI-1, PI-2, and PI-3 portfolio intelligence;
- a planned TIC setup and trade-research layer;
- thin CLI, interaction, and MCP boundaries.

The current watchlist implementation is intentionally small:

- it accepts an explicit symbol tuple;
- fetches one quote and one primary candle window per symbol;
- sorts strongest and weakest changes;
- flags absolute volume above a fixed threshold;
- reports sector divergences and clusters.

It does not yet:

- resolve named watchlists or named universes;
- record membership provenance or coverage;
- use a staged breadth/depth scan;
- compute session-normalized relative volume;
- score momentum quality;
- integrate an earnings calendar;
- distinguish scheduled event risk from catalyst quality;
- reuse TIC setup discovery;
- compute opportunity score or review priority;
- produce deterministic "why now" reasons;
- compute scan-level confidence;
- explain exclusions;
- enforce resource budgets for broad scans;
- answer "What deserves my attention today?" through the engine.

MSI replaces the basic watchlist summary as the serious cross-symbol discovery
surface. The old summary may remain as a low-cost diagnostic until MSI is
implemented, but it must not be presented as equivalent to MSI.

## Relationship To PI-1, PI-2, PI-3, And TIC

### PI-1

PI-1 remains the source of truth for:

- biggest held-position risk;
- attention-first ranking inside the portfolio;
- strongest and weakest held-position reads;
- support proximity;
- portfolio-specific PnL and concentration context.

MSI may annotate a scan candidate as held and may consume a PI-1
`PortfolioPositionAssessment` when a held overlay is explicitly requested.
MSI must not recompute or replace PI-1 portfolio risk.

If the same held symbol appears in both outputs:

- PI-1 explains why it matters to the portfolio;
- MSI explains why it matters in the selected market scope today.

Those are separate rankings and must remain labeled.

### PI-2

PI-2 remains the source of truth for stored portfolio snapshot comparisons.
MSI must not infer scan-rank movement from PI-2 portfolio history.

Future MSI scan history may adopt PI-2's snapshot and compatibility patterns,
but scan persistence is outside the initial MSI scope.

### PI-3

PI-3 remains the source of truth for portfolio trends, recurring risks, health,
and portfolio review workflows.

A future combined daily review may display both PI-3 portfolio review items and
MSI market-scan candidates. It must keep their ranking lenses separate rather
than pretending a portfolio risk score and a market opportunity score are the
same metric.

### TIC

TIC is a hard dependency for full MSI setup discovery.

MSI must consume, not duplicate:

- `SetupKind`;
- setup quality score and band;
- level quality;
- breakout/breakdown validation;
- catalyst quality;
- volume confirmation when compatible;
- setup confidence caps;
- confirmation-needed reasons;
- TIC review wording.

MSI uses a bounded subset of TIC output for shortlisted symbols. It does not
need to render TIC's full entry-zone, invalidation, risk/reward, management, or
monitoring sections in the scan table.

If TIC is unavailable during phased delivery:

- MSI may operate in a clearly labeled technical-discovery preview;
- setup score must be `unavailable`;
- no candidate may be described as a confirmed setup;
- full MSI acceptance criteria are not met.

## Proposed Architecture

Add a market-scanning engine beside the symbol, portfolio, and TIC engines.

Planned module layout:

```text
src/ai_market_workstation/market_scan/
    __init__.py
    models.py              # MSI request/result dataclasses and enums
    scopes.py              # watchlist/universe resolution and provenance
    session.py             # scan-time and market-session context
    breadth.py             # low-cost first-pass candidate generation
    relative_volume.py     # session-aware RVOL calculations
    momentum.py            # multi-horizon momentum and overextension
    sector_strength.py     # sector/group relative-strength calculations
    earnings.py            # scheduled/recent earnings context
    why_now.py             # deterministic urgency reasons
    scoring.py             # opportunity and priority score breakdowns
    ranking.py             # eligibility, ordering, ties, and diversity view
    confidence.py          # candidate and scan-level caps/penalties
    engine.py              # staged scan orchestration
    formatters.py          # plain-text MSI output
```

Planned configuration:

```text
config/watchlists.yaml
config/universes.yaml
config/market_scan.yaml
```

Primary entry points, names planned rather than fixed:

```text
scan_market_with_router(request, router, memory_store=None)
scan_market_with_mocks(request)
scan_market_with_configured_providers(request, config_path)
```

High-level flow:

```text
MarketScanRequest
  -> resolve watchlist/universe scope
  -> snapshot scope membership and provenance
  -> determine market session and scan timestamp
  -> apply scope filters and resource budget
  -> build shared market/sector context
  -> breadth scan
       price movement
       baseline relative volume
       baseline momentum
       sector-relative strength
       extended-hours abnormality
  -> merge candidate ingress lanes
       technical/momentum lane
       catalyst/event lane
       earnings lane
       sector-leader/divergence lane
  -> deterministic shortlist
  -> depth analysis on shortlist
       existing symbol analysis
       TIC setup/catalyst subset
       earnings context
       full relative-volume quality
       confidence
  -> opportunity score
  -> why-now reasons
  -> review-priority score
  -> eligibility gates and final ranking
  -> raw rank plus diversified attention view
  -> scan-level confidence and limitations
  -> safety validation
  -> structured MarketScanResult and formatted text
```

The MSI engine never calls IBKR, Finnhub, Yahoo, SEC, cache adapters, or any
provider directly. All data access goes through `DataRouter`.

## Scope Model

MSI must know exactly what it scanned.

Supported scope kinds:

```python
class ScanScopeKind(str, Enum):
    DEFAULT_DAILY_ATTENTION = "default_daily_attention"
    WATCHLIST = "watchlist"
    UNIVERSE = "universe"
    TAXONOMY_GROUP = "taxonomy_group"
    EXPLICIT_SYMBOLS = "explicit_symbols"
```

### Watchlists

A watchlist is a user-curated, bounded symbol set.

Planned watchlist properties:

```text
name
label
symbols
description
default_for_daily_attention
include_held_symbols
enabled
updated_at
```

Rules:

- Symbols are normalized and deduplicated.
- Invalid symbols are reported, not silently discarded.
- A watchlist may reference taxonomy groups, but resolved membership is frozen
  for the scan.
- Watchlist order is not the result rank.
- A missing named watchlist is an unavailable scope, not an empty scan.
- An empty watchlist returns an explicit empty-scope result.
- MSI does not mutate a watchlist.

Example planned configuration:

```yaml
watchlists:
  daily:
    label: Daily attention
    symbols:
      - INTC
      - MU
      - IREN
      - PYPL
    default_for_daily_attention: true
    include_held_symbols: true
    updated_at: "2026-06-18"
```

### Universes

A universe is a larger, named, bounded set with a declared membership source.

Planned universe properties:

```text
name
label
membership_source
membership_as_of
symbols or membership_file
instrument_types
exchanges
minimum_price
minimum_median_dollar_volume
exclude_otc
maximum_symbols
enabled
```

Allowed initial membership sources:

- explicit configuration;
- local timestamped membership file;
- an approved provider capability routed through `DataRouter`;
- an existing taxonomy-group expansion.

Rules:

- `membership_as_of` is mandatory for dynamic index or exchange universes.
- A stale membership file is disclosed and may cap scan confidence.
- "All US stocks" is unavailable until a complete source and resource policy
  are configured.
- Provider-returned membership must include provenance and timestamp.
- The resolved membership is frozen for one scan action.
- Filters are applied before market-data fan-out.
- Excluded instrument types are counted and explained.
- Delisted, unsupported, malformed, or duplicate symbols are reported in scope
  diagnostics.

MSI must not infer a market universe from the tickers mentioned in news.

### Default Daily-Attention Scope

The default unqualified question should resolve exactly one configured scope.

Recommended v1 behavior:

```text
default daily-attention watchlist
  + optional currently held symbols
  -> deduplicate
  -> annotate each source
```

Held symbols are an overlay, not a requirement. If portfolio data is
unavailable:

- the configured watchlist scan may continue;
- held status is `unknown`;
- no PI-1 portfolio risk claim is made;
- the limitation is visible.

If more than one scope is marked default, scope resolution fails closed.

## Scan Resource Budget

Every scan request must have an explicit bounded budget.

Planned request controls:

```text
max_scope_symbols
max_depth_candidates
max_results
provider_call_budget
time_budget_seconds
allow_partial
```

Recommended initial limits:

- explicit symbols: maximum 100;
- watchlist: maximum 100;
- universe membership after filters: maximum 2,000;
- depth shortlist: maximum 30;
- formatted ranked candidates: default 10, maximum 25.

These values are configuration, not hidden constants.

If a scope exceeds the allowed budget:

- do not silently truncate by alphabetical order;
- use a declared deterministic prefilter only when the required prefilter data
  is available;
- otherwise return `scope_too_large`;
- report requested count, allowed count, and the rule that blocked the scan.

`allow_partial=True` permits a partial scan only when:

- the analyzed subset is selected by a documented deterministic rule;
- the output labels the result partial;
- coverage is visible;
- scan confidence is capped;
- the answer does not claim to represent the full universe.

## Two-Stage Scan Design

Universe scanning cannot run full DEEP symbol analysis and TIC on every member.
MSI therefore uses two stages.

### Stage A: Breadth

Purpose:

- cheaply identify symbols with enough current evidence to justify depth work;
- preserve broad coverage;
- detect separate technical, event, and sector ingress lanes.

Breadth inputs should use batch or request-coalesced router capabilities where
available:

- current/session quote snapshot;
- current and recent daily change;
- current session volume;
- historical volume baseline;
- short and medium momentum windows;
- taxonomy/sector membership;
- sector ETF or group baseline;
- scheduled earnings window;
- fresh catalyst/event index when available.

Breadth must not run full news, sector-peer, narrative, memory, and TIC analysis
independently for every large-universe member.

Breadth output per symbol:

```text
eligible for depth
ingress lanes
breadth score
data coverage
exclusion reason
```

### Candidate Ingress Lanes

MSI must not rely on a single largest-mover sort. Shortlist candidates enter
through one or more lanes:

1. Momentum/price-action lane.
2. Relative-volume lane.
3. Catalyst/news lane.
4. Earnings/event lane.
5. Sector-leader lane.
6. Sector-divergence lane.
7. Extended-hours abnormal-move lane.
8. TIC setup-proximity lane when a cheap compatible signal exists.

The catalyst and earnings lanes matter because a quiet symbol with a newly
timestamped event may deserve attention before price movement appears.

For watchlists below the depth threshold, MSI may depth-analyze every eligible
symbol.

For larger universes, each lane contributes a capped number of candidates to
the merged shortlist. The merge is deterministic and deduplicated.

Recommended initial lane quota:

```text
shortlist_size = min(max_depth_candidates, max(3 * max_results, max_results + 10))
```

No one lane may consume more than 50% of the shortlist unless fewer candidates
exist in the other supported lanes.

### Stage B: Depth

Depth analysis runs only on the merged shortlist.

It should reuse:

- `analyze_with_router`;
- the same per-action caching/coalescing router;
- TIC setup and catalyst components;
- earnings context;
- session-aware relative volume;
- sector-strength context built once per group;
- existing confidence, freshness, provenance, and safety structures.

Depth analysis produces the candidate evidence used for final scoring and
ranking.

## Proposed Models

Names are planned, not fixed. Dataclasses should be `frozen=True`, consistent
with the rest of the codebase.

```python
class ScanDirection(str, Enum):
    CONSTRUCTIVE = "constructive"
    DEFENSIVE = "defensive"
    EVENT_DRIVEN = "event_driven"
    MIXED = "mixed"
    UNAVAILABLE = "unavailable"
```

```python
class ScanCandidateState(str, Enum):
    QUALIFIED = "qualified"
    DEVELOPING = "developing"
    EVENT_RISK = "event_risk"
    DATA_LIMITED = "data_limited"
    NO_CLEAR_WHY_NOW = "no_clear_why_now"
    EXCLUDED = "excluded"
```

```python
class ScanIngressLane(str, Enum):
    MOMENTUM = "momentum"
    RELATIVE_VOLUME = "relative_volume"
    CATALYST = "catalyst"
    EARNINGS = "earnings"
    SECTOR_LEADER = "sector_leader"
    SECTOR_DIVERGENCE = "sector_divergence"
    EXTENDED_HOURS = "extended_hours"
    SETUP_PROXIMITY = "setup_proximity"
```

```python
class EarningsState(str, Enum):
    UNAVAILABLE = "unavailable"
    NONE_IN_WINDOW = "none_in_window"
    DATE_ESTIMATED = "date_estimated"
    UPCOMING = "upcoming"
    TODAY_BEFORE_MARKET = "today_before_market"
    TODAY_AFTER_MARKET = "today_after_market"
    TODAY_TIME_UNKNOWN = "today_time_unknown"
    REPORTED_RECENTLY = "reported_recently"
```

```python
@dataclass(frozen=True)
class ScanScopeResolution:
    kind: ScanScopeKind
    name: str
    label: str
    requested_symbols: tuple[str, ...]
    resolved_symbols: tuple[str, ...]
    membership_source: str
    membership_as_of: str | None
    resolved_at: str
    filters_applied: tuple[str, ...]
    invalid_symbols: tuple[str, ...]
    duplicate_symbols: tuple[str, ...]
    excluded_symbols: tuple[str, ...]
    limitations: tuple[str, ...]
```

```python
@dataclass(frozen=True)
class EarningsContext:
    state: EarningsState
    event_date: str | None
    session_timing: str | None
    date_confirmed: bool
    days_to_event: int | None
    days_since_event: int | None
    source: str | None
    source_timestamp: str | None
    freshness: Freshness
    evidence: tuple[str, ...]
    limitations: tuple[str, ...]
```

```python
@dataclass(frozen=True)
class RelativeVolumeRead:
    value: float | None
    method: str
    current_volume: float | None
    baseline_volume: float | None
    baseline_sessions: int
    session_segment: str
    time_aligned: bool
    volume_reliable: bool
    score: int | None
    evidence: tuple[str, ...]
    limitations: tuple[str, ...]
```

```python
@dataclass(frozen=True)
class MomentumRead:
    direction: ScanDirection
    intraday_return_pct: float | None
    five_day_return_pct: float | None
    twenty_day_return_pct: float | None
    short_slope: float | None
    medium_slope: float | None
    acceleration: str
    overextended: bool | None
    score: int | None
    evidence: tuple[str, ...]
    contradictions: tuple[str, ...]
    limitations: tuple[str, ...]
```

```python
@dataclass(frozen=True)
class SectorStrengthRead:
    group: str | None
    benchmark_symbol: str | None
    group_return_pct: float | None
    benchmark_return_pct: float | None
    relative_return_pct: float | None
    breadth_positive_pct: float | None
    leaders_available: int
    members_available: int
    state: str
    score: int | None
    evidence: tuple[str, ...]
    limitations: tuple[str, ...]
```

```python
@dataclass(frozen=True)
class WhyNowReason:
    kind: str
    summary: str
    observed_value: str
    threshold: str
    observed_at: str | None
    source: str
    strength: int
    limitations: tuple[str, ...]
```

```python
@dataclass(frozen=True)
class OpportunityScoreBreakdown:
    final_score: int | None
    setup_points: float
    momentum_points: float
    relative_volume_points: float
    catalyst_points: float
    sector_points: float
    event_timing_points: float
    available_weight: float
    missing_components: tuple[str, ...]
    caps_applied: tuple[str, ...]
    explanation: str
```

```python
@dataclass(frozen=True)
class ReviewPriorityBreakdown:
    final_score: int | None
    opportunity_points: float
    why_now_points: float
    event_urgency_points: float
    setup_transition_points: float
    held_overlay_points: float
    caps_applied: tuple[str, ...]
    explanation: str
```

```python
@dataclass(frozen=True)
class MarketScanCandidateConfidence:
    final_score: int | None
    band: str
    base_analysis_score: int | None
    setup_confidence: int | None
    volume_confidence: int | None
    catalyst_confidence: int | None
    earnings_confidence: int | None
    sector_confidence: int | None
    data_confidence: int | None
    caps_applied: tuple[str, ...]
    penalties_applied: tuple[str, ...]
    reason: str
```

```python
@dataclass(frozen=True)
class MarketScanCandidate:
    symbol: str
    scope_sources: tuple[str, ...]
    held: bool | None
    direction: ScanDirection
    state: ScanCandidateState
    ingress_lanes: tuple[ScanIngressLane, ...]
    analysis: AnalysisResult | None
    trade_intel: TradeIntelResult | None
    earnings: EarningsContext
    relative_volume: RelativeVolumeRead
    momentum: MomentumRead
    sector_strength: SectorStrengthRead
    why_now: tuple[WhyNowReason, ...]
    opportunity: OpportunityScoreBreakdown
    review_priority: ReviewPriorityBreakdown
    confidence: MarketScanCandidateConfidence
    evidence: tuple[str, ...]
    contradictions: tuple[str, ...]
    limitations: tuple[str, ...]
```

```python
@dataclass(frozen=True)
class ScanExclusion:
    symbol: str
    stage: str
    reason_code: str
    explanation: str
    retryable: bool
    data_sources_attempted: tuple[str, ...]
```

```python
@dataclass(frozen=True)
class MarketScanConfidence:
    final_score: int | None
    band: str
    scope_coverage: float
    breadth_coverage: float
    depth_coverage: float
    event_coverage: float
    volume_coverage: float
    sector_coverage: float
    candidate_confidence_floor: int | None
    caps_applied: tuple[str, ...]
    penalties_applied: tuple[str, ...]
    reason: str
```

```python
@dataclass(frozen=True)
class MarketScanRequest:
    question: str = ""
    scope_kind: ScanScopeKind = ScanScopeKind.DEFAULT_DAILY_ATTENTION
    scope_name: str | None = None
    symbols: tuple[str, ...] = ()
    mode: AnalysisMode = AnalysisMode.FAST
    max_results: int = 10
    max_depth_candidates: int = 30
    include_held_overlay: bool = True
    allow_partial: bool = False
    degraded: bool = False
```

```python
@dataclass(frozen=True)
class MarketScanResult:
    request: MarketScanRequest
    scope: ScanScopeResolution
    scan_started_at: str
    scan_completed_at: str
    market_session: str
    raw_ranked_candidates: tuple[MarketScanCandidate, ...]
    attention_candidates: tuple[MarketScanCandidate, ...]
    developing_candidates: tuple[MarketScanCandidate, ...]
    event_risk_candidates: tuple[MarketScanCandidate, ...]
    data_limited_candidates: tuple[MarketScanCandidate, ...]
    exclusions: tuple[ScanExclusion, ...]
    sector_summary: tuple[SectorStrengthRead, ...]
    confidence: MarketScanConfidence
    limitations: tuple[str, ...]
    advisory_note: str
```

## Market-Session Awareness

"Today" depends on session.

MSI must classify the scan using the existing Eastern market-session logic and
show Israel-time output consistently with the rest of the workstation.

Required session states:

- premarket;
- regular session;
- after-hours;
- closed weekday;
- weekend/holiday.

Session changes the meaning of evidence:

- Premarket price and volume must not be compared directly with full-session
  volume.
- Regular-session cumulative volume should use a time-aligned baseline.
- After-hours movement must be labeled after-hours and use separate volume
  availability.
- Closed-market scans use the latest completed session and scheduled-event
  context; they must not imply live movement.
- Weekend scans must not use "today's momentum" for Friday data without saying
  "latest completed session".

The scan timestamp, market session, and latest usable market-data timestamp must
be separate fields.

## Relative Volume Design

Absolute volume thresholds are not sufficient. A $5 million-share threshold can
be ordinary for one symbol and extraordinary for another.

MSI requires session-aware relative volume.

### Regular-Session Intraday RVOL

Preferred method:

```text
current cumulative RTH volume through elapsed session minute
------------------------------------------------------------
median cumulative RTH volume through the same minute over N prior sessions
```

Initial baseline:

- 20 complete prior regular sessions;
- minimum usable baseline: 10 sessions;
- median, not mean, to reduce event-day distortion.

### Completed-Session RVOL

```text
latest completed RTH session volume
-----------------------------------
median complete RTH volume over N prior sessions
```

### Premarket RVOL

Premarket RVOL is available only when:

- extended-hours volume is reliable;
- historical premarket volume for comparable elapsed time exists;
- session segmentation is correct.

Otherwise it is `unavailable`. Regular-session volume must not be used as a
premarket baseline.

### Relative-Volume Bands

Planned bands:

```text
< 0.8     quiet
0.8-1.19  normal
1.2-1.49  elevated
1.5-1.99  strong
>= 2.0    exceptional
```

These bands contribute to attention only when volume is reliable and
time-aligned.

Fail-closed rules:

- Missing volume is not zero.
- Quote volume from a fallback provider is not automatically reliable.
- Fewer than 10 baseline sessions makes RVOL unavailable.
- A full-session baseline cannot validate intraday RVOL.
- Premarket and regular-session volume cannot be mixed.
- Corporate actions or obvious split-adjustment mismatches invalidate the
  baseline until adjusted data is available.

## Momentum Design

Momentum should identify coherent, time-relevant movement without rewarding
noise or pure overextension.

Inputs:

- intraday/session return;
- 5-session return;
- 20-session return;
- short and medium moving-average slopes;
- multi-timeframe alignment from the existing technical engine;
- volatility state;
- distance from moving averages in ATR units;
- reversal and failed-breakout signals from TIC/technical patterns.

Momentum output is directional:

- constructive;
- defensive;
- mixed;
- unavailable.

Planned score components:

```text
multi-timeframe direction alignment     0-35
short-horizon strength                  0-20
medium-horizon strength                 0-20
acceleration                            0-15
non-overextension quality               0-10
```

Rules:

- Strong downside momentum may score highly as a defensive attention signal.
- Overextension does not erase momentum, but it reduces setup quality.
- One large gap without follow-through is not coherent momentum.
- Intraday direction that contradicts 20-day direction is mixed unless TIC
  identifies a supported reversal or reclaim.
- Missing medium-horizon candles caps the momentum score at 60.
- Stale current-session data makes momentum unavailable for "today" wording.

## Sector Strength Design

MSI must distinguish:

- a strong symbol in a strong group;
- a strong symbol diverging from a weak group;
- a weak symbol in broad group weakness;
- a symbol-specific move with little sector confirmation.

Sector context should be built once per resolved taxonomy group, not once per
candidate.

Preferred baselines:

1. taxonomy group peers;
2. configured sector ETF;
3. broad benchmark such as `SPY` or `QQQ`;
4. no sector score when coverage is inadequate.

Planned components:

```text
group return versus broad benchmark     0-35
positive/negative group breadth         0-25
leader participation                    0-20
multi-horizon consistency               0-20
```

Minimum coverage:

- at least 3 usable group members; and
- at least 50% of resolved group membership.

If either condition fails:

- sector score is unavailable;
- the candidate may still rank through other evidence;
- confidence is capped;
- output says sector confirmation is incomplete.

Sector strength must use the same session window and timestamp policy for the
candidate, peers, ETF, and benchmark.

## Catalyst Integration

MSI should reuse TIC's `CatalystQuality` for depth candidates.

Catalyst dimensions:

- company-specific versus sector or macro;
- source reliability;
- relevance;
- freshness;
- contradiction with price;
- whether the headline describes a scheduled event, completed event, rumor, or
  generic market roundup.

Planned catalyst urgency:

- strong company-specific item within 6 hours: high;
- strong company-specific item within 24 hours: medium-high;
- relevant sector item within 24 hours: medium;
- older than 72 hours without a continuing event: low;
- generic or clickbait-style headline: no positive urgency contribution.

Rules:

- No news result means catalyst unavailable, not "no catalyst".
- No strong company-specific item in available news may be stated only when
  news retrieval succeeded.
- Sector-only news may explain a move but cannot be presented as a
  company-specific catalyst.
- A timestamped catalyst can create a shortlist ingress candidate even before
  material price movement.
- Rumors never produce high catalyst confidence without confirmation.

Large-universe catalyst ingress requires an approved batch market-news/event
capability. MSI must not call per-symbol news for thousands of symbols during
Stage A.

## Earnings Awareness

Earnings awareness is separate from catalyst quality.

The current workstation can recognize earnings language in news, but it does
not have a typed earnings-calendar provider path. MSI requires one before it can
make complete upcoming-earnings claims.

Planned provider contract:

```text
EarningsCalendarProvider
  -> get_earnings_events(symbols, start_date, end_date)
  -> ProviderResult[list[EarningsEvent]]
```

The capability must be routed through `DataRouter`.

Planned `EarningsEvent` fields:

```text
symbol
event_date
session_timing          # before_market | after_market | during_market | unknown
date_confirmed
fiscal_period
source
source_timestamp
```

MSI does not need estimates, whisper numbers, or consensus surprises for the
initial phase. Those may be future additions.

### Earnings Windows

Initial awareness windows:

- upcoming: next 7 calendar days;
- imminent: today or next 2 market sessions;
- recent reaction: previous 2 market sessions;
- stale historical event: outside the recent-reaction window.

Rules:

- Earnings proximity raises review urgency, not bullishness.
- Imminent earnings cap setup confidence because binary event risk can override
  current technical structure.
- `date_confirmed=False` must render as estimated.
- Missing calendar data is `earnings unavailable`, not `no earnings`.
- News mentioning earnings does not prove the next scheduled event date.
- A post-earnings reaction requires both an event date and subsequent price
  evidence.
- Before-market and after-market timing must be shown when available.
- If provider sources disagree on the date, confidence is capped and the
  disagreement is disclosed.

Planned confidence caps:

- estimated earnings date inside 7 days: cap candidate confidence at 70;
- confirmed earnings within 2 sessions: cap setup confidence at 65;
- earnings today with unknown session timing: cap at 60;
- earnings calendar unavailable: no earnings-specific claim and scan-level
  event-coverage cap.

These caps do not suppress the candidate. An imminent event may make the symbol
more important to review while making the directional setup less trustworthy.

## Setup Discovery

MSI uses TIC to classify shortlisted symbols.

Relevant TIC fields:

- setup kind;
- setup score and band;
- anchor-level availability;
- breakout/breakdown state;
- volume confirmation;
- catalyst quality;
- confirmation needed;
- setup limitations;
- setup confidence.

MSI candidate states:

- `QUALIFIED`: supported setup and supported why-now reason.
- `DEVELOPING`: partial setup or pending confirmation with enough evidence to
  keep reviewing.
- `EVENT_RISK`: earnings or another scheduled event dominates the read.
- `DATA_LIMITED`: potentially interesting, but major evidence is unavailable.
- `NO_CLEAR_WHY_NOW`: valid symbol analysis but no time-sensitive reason for
  attention.
- `EXCLUDED`: failed a hard data or scope gate.

`NO_CLEAR_SETUP` is not converted into a setup. A symbol can still appear in an
event-risk section if earnings or a catalyst creates a legitimate why-now case.

MSI must never duplicate TIC's pattern, level, breakout, or catalyst
classification logic.

## Opportunity Score

`opportunity_score` is a 0-100 evidence score for research quality and
timeliness. It is not expected return.

Initial weighted components:

```text
setup quality                 25
momentum quality              20
relative-volume quality       15
catalyst quality              15
sector-relative strength      15
event/timing quality          10
                              --
                             100
```

Each component contributes its weighted points directly:

```text
component_points = component_score / 100 * component_weight
final_score = sum(component_points)
```

Unavailable components contribute no points and are listed as missing. MSI
must not renormalize the remaining components to 100, because that could make a
candidate with missing evidence appear stronger than a fully observed
candidate.

### Opportunity Eligibility

A candidate is rank-eligible only when:

- current price/session evidence is usable;
- momentum or TIC setup evidence is available;
- at least 60 total component weight is available;
- at least one why-now reason crosses its materiality threshold;
- candidate confidence is at least 40;
- no hard exclusion applies.

Candidates below these gates may appear under developing, event-risk, or
data-limited sections, but not in the primary opportunity ranking.

### Opportunity Bands

Planned bands:

```text
0-39    weak evidence
40-59   developing
60-74   supported
75-89   strong
90-100  exceptional evidence
```

An exceptional score does not remove confidence caps or the advisory boundary.

### Earnings Modifiers

Earnings does not add directional quality by itself.

- Confirmed earnings within 7 days may add event-timing points.
- Confirmed earnings within 2 sessions shifts the candidate toward
  `EVENT_RISK`.
- Imminent earnings caps setup confidence.
- Recent earnings plus coherent reaction, relative volume, and catalyst
  evidence can score strongly.
- An estimated date adds less timing value than a confirmed date.

## Why-Now Model

Every primary ranked candidate must answer "Why now?" with structured evidence.

Allowed why-now reason kinds:

- fresh company-specific catalyst;
- confirmed earnings proximity;
- post-earnings reaction;
- elevated time-aligned relative volume;
- momentum acceleration;
- setup near confirmation;
- breakout/breakdown pending or confirmed;
- reclaim or reversal at a modeled level;
- sector leadership;
- sector divergence;
- abnormal premarket or after-hours movement;
- held-position overlay from PI-1, clearly labeled.

Initial materiality gates:

```text
company catalyst age                 <= 24 hours
earnings proximity                   <= 2 market sessions
recent earnings reaction             <= 2 market sessions
time-aligned relative volume         >= 1.5
sector relative return difference    >= 1.0 percentage point
setup proximity                      <= 0.5 ATR from confirmation level
abnormal extended-hours move         existing abnormal_move == True
```

Momentum acceleration thresholds must be calibrated from deterministic test
fixtures before implementation. MSI must not use an unreviewed magic constant
for acceleration.

Rules:

- A candidate may have multiple why-now reasons.
- Reasons are ordered by strength and timestamp relevance.
- The formatter shows the top three.
- Every reason names its observed value, threshold, timestamp, and source.
- "Fresh" requires a timestamp.
- "Unusual" requires a baseline.
- "Sector leader" requires adequate group coverage.
- "Near setup confirmation" requires a real TIC anchor level.
- A large raw percentage move without volume, event, sector, or setup support is
  not enough by itself.
- If no reason crosses a threshold, the candidate cannot enter the primary
  ranking.

## Review Priority

Review priority answers which candidate to inspect first. It remains separate
from opportunity quality.

Initial formula:

```text
review_priority =
  0.55 * opportunity_score
  0.20 * why_now_strength
  0.10 * event_urgency
  0.10 * setup_transition_urgency
  0.05 * held_overlay
```

`held_overlay` is available only when:

- the symbol is held;
- PI-1 output is available;
- the requested scan includes held overlay.

The overlay can raise review priority because the symbol matters personally,
but it cannot change the market opportunity score.

For non-held-only scans, the missing 5% is omitted and the maximum raw review
priority is 95 unless configuration explicitly rescales it. The preferred v1
behavior is not to rescale; this keeps the held overlay visible as a distinct
source of urgency.

Priority labels:

```text
80-100  review first
65-79   review soon
45-64   monitor
0-44    lower current priority
```

Rules:

- Review priority cannot exist when opportunity score is unavailable, except
  for an `EVENT_RISK` candidate displayed in a separate event section.
- Data quality does not create a positive opportunity score.
- A data outage may create a data-limited review item, but it must not outrank a
  supported market candidate in the primary list.
- The top three priority components are visible.
- Priority ties within 3 points are labeled close.

## Ranking Design

MSI produces two views:

1. Raw evidence rank.
2. Diversified attention view.

### Raw Evidence Rank

Sort order:

1. review priority descending;
2. opportunity score descending;
3. candidate confidence descending;
4. available evidence weight descending;
5. symbol ascending for deterministic final tie-breaking.

Raw rank must never be altered to create a prettier list.

### Diversified Attention View

A raw universe rank can be dominated by one sector or correlation cluster.
MSI may provide a separate diversified view for practical review:

- default maximum 2 candidates per taxonomy group in the first 10;
- default maximum 3 candidates per correlation cluster in the first 10;
- skipped higher raw-ranked names remain visible with their raw rank;
- diversification never changes the raw score.

Example:

```text
MU is raw rank #4 but appears after the first diversified group because two
other memory-semiconductor candidates already occupy the initial attention
list.
```

This is a presentation policy, not hidden score manipulation.

### Ranking Explanations

Every ranked item must expose:

```text
raw rank
attention-view rank
review-priority score and formula
opportunity score and components
why-now reasons
missing components
confidence caps
direction
candidate state
scope sources
```

Allowed explanation:

```text
INTC ranks #2 for review priority because relative volume is 1.8x its
time-aligned baseline, the semiconductor group is outperforming QQQ, and TIC
shows a developing reclaim setup. Earnings are confirmed in two sessions, so
event risk raises urgency but caps setup confidence. This is a
research-priority ranking, not an instruction to trade.
```

## Confidence Model

MSI confidence is separate from opportunity score and review priority.

High opportunity with low confidence is possible and must be visible.

### Candidate Confidence Inputs

- current price freshness;
- candle freshness and completeness;
- relative-volume baseline quality;
- volume reliability;
- TIC setup confidence;
- catalyst source quality and freshness;
- earnings date quality;
- sector coverage;
- provider reliability and disagreement;
- missing components;
- current-session applicability.

MSI should extend the existing `ConfidenceBreakdown`, not replace it.

Planned candidate caps:

- current price unavailable: candidate excluded;
- current price stale for an active-session scan: excluded from primary rank;
- fallback primary candles: cap at 65;
- RVOL baseline below 20 but at least 10 sessions: cap at 70;
- sector coverage below required threshold: cap at 70;
- earnings calendar unavailable: cap event-aware confidence at 65;
- estimated earnings date inside 7 days: cap at 70;
- confirmed earnings within 2 sessions: cap setup confidence at 65;
- earnings today with unknown timing: cap at 60;
- TIC unavailable: cap candidate confidence at 55 and no qualified setup label;
- no fresh company-specific catalyst for a catalyst-driven claim: cap at 60;
- provider disagreement on current price or event date: cap at 60;
- closed market with time-sensitive intraday reason: cap at 60.

### Scan-Level Confidence

Scan confidence summarizes whether the ranking represents the requested scope.

Inputs:

- scope-resolution confidence;
- analyzed/resolved coverage;
- breadth data coverage;
- depth completion;
- event-calendar coverage;
- volume-baseline coverage;
- sector coverage;
- confidence of top-ranked candidates;
- provider failures and partial-scan status.

Initial approach:

```text
base = lower_quartile(top_candidate_confidences)
coverage_cap = cap_from_scope_and_stage_coverage
event_cap = cap_from_earnings_and_catalyst_coverage
final = min(base - penalties, coverage_cap, event_cap)
```

Scan-level hard caps:

- scope membership unavailable: no scan confidence;
- analyzed coverage below 50%: cap at 40 and no full-scope claim;
- analyzed coverage 50-79%: cap at 60;
- analyzed coverage 80-94%: cap at 75;
- universe membership stale beyond configured tolerance: cap at 65;
- event coverage below 50% when the answer discusses earnings/catalysts: cap at
  55;
- partial scan: cap at 60;
- configured degraded mode with no valid provider path: unavailable, no mock
  substitution.

The output must explain why confidence is not higher.

## Fail-Closed Rules

MSI must preserve "unavailable" as a real state at every layer.

### Scope Failures

- Missing watchlist: unavailable, not empty.
- Missing universe: unavailable, not empty.
- Multiple default scopes: configuration error.
- Empty explicit symbol list: empty-scope result.
- Stale dynamic membership: visible limitation and confidence cap.
- Unbounded scope: rejected.
- Unsupported instrument: excluded with reason.

### Market-Data Failures

- Missing quote: exclude from primary ranking.
- Missing current-session candles: no current momentum claim.
- Stale active-session price: no "today" rank.
- Missing volume: RVOL unavailable.
- Insufficient RVOL history: RVOL unavailable.
- Provider disagreement: disclose and cap.
- Fallback data: label and cap.

### Catalyst And Earnings Failures

- News unavailable: catalyst unavailable.
- No relevant item after successful retrieval: no supported catalyst found.
- Earnings calendar unavailable: earnings unknown.
- Event date disagreement: estimated/disputed, never confirmed.
- News headline alone: cannot establish next earnings date.

### Sector Failures

- Fewer than 3 usable group members: sector score unavailable.
- Less than 50% group coverage: sector score unavailable.
- Mixed timestamps/windows: sector comparison unavailable.
- Missing benchmark: group-only context may be shown, but no benchmark-relative
  strength claim.

### Setup Failures

- TIC unavailable: no qualified setup.
- Missing anchor levels: no setup-proximity why-now reason.
- Missing volume reliability: no volume-confirmed breakout claim.
- `NO_CLEAR_SETUP`: remains no clear setup.

### Ranking Failures

- Missing price plus momentum/setup: candidate excluded.
- Available component weight below 60: not primary-rank eligible.
- No material why-now reason: not primary-rank eligible.
- Confidence below 40: data-limited, not primary-rank eligible.
- No eligible candidates: return no-qualified-candidate result.
- Missing component values are never converted to zero measurements, even
  though their weighted contribution is zero.
- Partial scan rank is labeled partial and never described as the full-universe
  rank.

### Configured Degraded Mode

Configured-provider failure must not switch to mock data.

MSI may continue with valid configured fallbacks when the router permits them.
It must disclose:

- providers attempted;
- fallback used;
- coverage lost;
- confidence impact.

## Output Shape

`format_market_scan(result)` should remain readable in plain text because CLI
and MCP return text.

Required sections:

```text
Daily attention summary
Scan scope and coverage
Market session and timestamps
Attention candidates
Why now
Developing setups
Earnings and event risk
Sector strength
Data-limited candidates
Exclusions
Confidence
Limitations
Advisory note
```

Suggested compact candidate table:

```text
Rank | Symbol | State | Direction | Priority | Opportunity | Why now | Earnings | RVOL | Momentum | Sector | Confidence
```

The table is followed by deterministic explanations for the top candidates.

Example answer shape:

```text
Daily attention summary
Scope: daily watchlist + held overlay
Resolved: 24 symbols
Breadth analyzed: 23
Depth analyzed: 12
Primary-rank eligible: 5
Session: regular market
Market data current through: <timestamp>

Attention candidates
1. SYMBOL — review priority 82, opportunity 76, confidence 68
   Why now: 1.9x time-aligned relative volume; sector group outperforming its
   benchmark; developing TIC breakout setup.
   Earnings: confirmed in two sessions. Event risk raises urgency and caps setup
   confidence.
   This is a research-priority ranking, not an instruction to trade.

No-qualified-candidate case
No symbol in the scanned scope passed the minimum evidence, why-now, and
confidence gates. Three names remain in developing status.
```

Every candidate with a number in the table must render unavailable values as
`unavailable`, never blank or zero.

## Watchlist And Universe Configuration Plan

### `config/watchlists.yaml`

Owns user-curated bounded symbol sets and exactly one optional default daily
scope.

Validation:

- unique watchlist names;
- at most one default;
- valid symbol syntax;
- no duplicate resolved symbols;
- `updated_at` required;
- referenced taxonomy groups must exist.

### `config/universes.yaml`

Owns named universe definitions and membership provenance.

Validation:

- unique universe names;
- allowed membership source;
- membership timestamp present;
- maximum-symbol limit present;
- filters explicit;
- membership file exists when configured;
- no silent fallback to another universe.

### `config/market_scan.yaml`

Owns:

- scan limits;
- breadth/depth thresholds;
- lane quotas;
- score weights;
- why-now materiality thresholds;
- earnings windows;
- sector coverage minimums;
- confidence caps;
- diversified-view limits.

Weights and thresholds must be validated to prevent invalid totals or negative
values.

## Performance And Provider-Call Design

MSI will magnify any duplicate provider-call behavior.

Hard prerequisites:

- per-action request caching/coalescing described in
  `docs/PROVIDER_LATENCY_AUDIT.md`;
- shared sector context per taxonomy group;
- batch or coalesced breadth snapshots;
- batch earnings lookup;
- no full per-symbol news analysis across a broad universe;
- no repeated full symbol analysis between breadth and depth.

The per-action cache must be scoped to one user-visible scan and discarded
afterward. It must preserve provider provenance and freshness.

Planned scan metrics:

```text
scope size
symbols filtered before fetch
breadth symbols attempted/completed
depth symbols attempted/completed
provider calls by capability
duplicate request keys
cache/coalescing hit count
elapsed time by stage
exclusions by reason
```

Performance must not change truthfulness:

- a timeout produces a partial or unavailable result;
- it does not silently drop slow symbols;
- timed-out symbols appear in exclusions;
- ranking confidence reflects coverage loss.

## Interaction Routing Plan

Add a distinct MSI interaction intent:

```python
class InteractionIntent(str, Enum):
    ANALYSIS = "analysis"
    POSITIONS = "positions"
    PORTFOLIO_ANALYSIS = "portfolio_analysis"
    MARKET_SCAN = "market_scan"
    UNKNOWN = "unknown"
```

MSI prompt hints:

- what deserves my attention today;
- scan my watchlist;
- scan the watchlist;
- scan the `<name>` universe;
- market scan;
- opportunity scan;
- strongest opportunities;
- setups to review;
- unusual volume across;
- earnings this week in;
- sector leaders in;
- rank my watchlist.

Routing rules:

- An explicit single symbol remains symbol analysis or TIC.
- A held-portfolio risk question remains PI-1.
- A stored portfolio change question remains PI-2 or PI-3.
- A cross-symbol discovery question routes to MSI.
- "Rank my holdings by risk" must not route to MSI.
- "Rank my watchlist by opportunity" routes to MSI.
- "What deserves my attention today?" routes to MSI only when a default scope
  exists.
- "What deserves attention in my portfolio?" routes to PI-1/PI-3, not MSI.
- "Buy candidates today" must not be normalized into an MSI request without
  preserving the advisory boundary; preferred behavior is to reject the action
  framing and offer a research-priority scan.
- Unknown scope names fail closed.

The interaction layer remains thin. It parses scope and options, then calls the
MSI engine. It does not rank symbols itself.

## MCP Integration Plan

Add one thin read-only MCP tool after the CLI and interaction flow exist:

```text
market_scan(question?, scope_kind?, scope_name?, symbols?, limit?)
```

Purpose:

- answer watchlist and universe discovery questions;
- default to the configured daily-attention scope only when one exists;
- return engine-produced MSI output.

Suggested schema constraints:

- `question`: maximum 1,200 characters;
- `scope_kind`: approved enum only;
- `scope_name`: maximum 100 characters;
- `symbols`: maximum 100 explicit symbols;
- `limit`: 1-25;
- no provider name or raw config path accepted from the MCP caller.

MCP flow:

```text
market_scan(...)
  -> existing CLI scan command or forced MSI ask route
  -> interaction/scanner engine
  -> DataRouter
  -> formatter and safety validator
  -> text result
```

MCP boundaries:

- no direct provider imports;
- no agent-side scoring;
- no tool-side scope expansion;
- no order or action tools;
- no implicit watchlist writes;
- no implicit scan snapshot writes;
- no implicit portfolio snapshot capture;
- engine output is the source of truth;
- preserve Israel time, market session, freshness, coverage, confidence,
  exclusions, and advisory wording.

MCP tool description should say:

```text
Run a read-only market scan over a configured watchlist, named universe, or
explicit bounded symbol list. Use for "What deserves my attention today?",
opportunity ranking, earnings-aware review, sector strength, relative volume,
momentum, and setup discovery. The result is research-priority output, not a
trade or action plan.
```

The Codex market-workstation skill template must route:

- unqualified daily-attention scan -> `market_scan`;
- named watchlist/universe scan -> `market_scan`;
- single-symbol setup -> TIC tool;
- portfolio attention -> portfolio tools.

If the MCP tool is unavailable, Codex must not simulate a market scan from model
memory.

## CLI Integration Plan

Add an explicit `scan` command because MSI needs deterministic scope and budget
controls that are awkward to express only through natural language.

Planned commands:

```bash
python -m ai_market_workstation.cli scan daily \
  --providers configured \
  --limit 10

python -m ai_market_workstation.cli scan watchlist daily \
  --providers configured \
  --limit 10

python -m ai_market_workstation.cli scan universe semiconductors \
  --providers configured \
  --limit 10

python -m ai_market_workstation.cli scan symbols INTC MU IREN PYPL \
  --providers configured \
  --limit 10
```

Planned options:

```text
--providers mock|configured
--config <provider config>
--limit <1-25>
--max-depth <bounded integer>
--allow-partial
--degraded
--show-exclusions
--show-engine-path
--json                      future, not initial requirement
```

The existing ask route should also support:

```bash
python -m ai_market_workstation.cli ask \
  "What deserves my attention today?" \
  --providers configured
```

CLI rules:

- explicit scan subcommands validate scope before provider calls;
- configured failures never use mocks;
- output is the same formatter used by MCP;
- CLI does not independently calculate scores;
- nonzero exit code for invalid scope/configuration;
- a valid scan with no qualifying candidates exits successfully.

## Persistence Boundary

Initial MSI is current-state and read-only. It does not require scan-history
persistence.

Therefore initial MSI must not claim:

- rank improved;
- rank deteriorated;
- newly entered the top list;
- setup changed since yesterday;
- catalyst is new since last scan;
- recurring opportunity.

Those claims require stored comparable MSI snapshots.

A future MSI history phase may add:

- explicit local scan snapshot capture;
- rank movement;
- candidate recurrence;
- why-now reason changes;
- watchlist review history;
- compatibility validation.

That future design should reuse PI-2 and PI-3 patterns:

- explicit capture only;
- local SQLite only;
- no implicit scheduler;
- versioned scoring model;
- scope membership compatibility;
- no comparison across incompatible score versions.

## Phased Implementation Plan

### Phase 0: Plan, Vocabulary, And Dependency Review

- Review and approve this document.
- Lock the meaning of opportunity score, review priority, and why now.
- Decide default-scope behavior.
- Confirm TIC dependency and implementation ordering.
- Review all user-facing ranking labels.
- No runtime changes.

### Phase 1: Scope Models And Configuration

- Add MSI models and enums.
- Add watchlist/universe/scan configuration schemas.
- Implement pure scope resolution and validation.
- Add membership provenance and coverage models.
- No provider fan-out, CLI, MCP, or scoring yet.

### Phase 2: Router Capabilities And Scan Budgets

- Add typed earnings-calendar capability through provider interfaces and
  `DataRouter`.
- Add batch/coalesced breadth snapshot capability or a provider-neutral
  equivalent.
- Add per-action request caching/coalescing.
- Add scan resource budgets and timeout accounting.
- Instrument provider-call counts and duplicate keys.

### Phase 3: Relative Volume, Momentum, And Sector Strength

- Add session-aware relative-volume calculations.
- Add momentum scoring.
- Add shared sector-strength computation.
- Add deterministic fixtures for premarket, regular, after-hours, and closed
  sessions.
- Keep all functions pure after data retrieval.

### Phase 4: Earnings And Catalyst Ingress

- Add typed `EarningsContext`.
- Add earnings windows, date-quality rules, and confidence caps.
- Add catalyst/event ingress that does not require full per-symbol news calls
  across a broad universe.
- Reuse existing/TIC catalyst quality for depth candidates.

### Phase 5: Breadth Scan And Shortlisting

- Add Stage A breadth records.
- Add ingress lanes and lane quotas.
- Add deterministic merge and deduplication.
- Add exclusions and partial-scan accounting.
- Validate that large scopes remain within call and time budgets.

### Phase 6: TIC Depth Integration

- Consume TIC setup/catalyst output for shortlist candidates.
- Add candidate states.
- Add why-now reasons.
- Ensure MSI does not duplicate TIC setup logic.
- Block qualified-setup wording when TIC evidence is unavailable.

### Phase 7: Scoring, Ranking, And Confidence

- Add opportunity score.
- Add review-priority score.
- Add eligibility gates.
- Add raw ranking and diversified attention view.
- Add candidate and scan-level confidence.
- Add deterministic explanations.

### Phase 8: Engine And Formatter

- Add `scan_market_with_router`.
- Build structured `MarketScanResult`.
- Add plain-text formatter.
- Add safety validation to every section.
- Add no-qualified-candidate and unavailable-scope formats.

### Phase 9: CLI And Interaction Routing

- Add explicit `scan` CLI.
- Route cross-symbol discovery prompts to MSI.
- Preserve single-symbol, portfolio, PI-2, and PI-3 routing.
- Add engine-path diagnostics.

### Phase 10: MCP And Skill Integration

- Add thin `market_scan` MCP tool.
- Update MCP documentation.
- Update Codex skill template and sync tooling.
- Add MCP schema, subprocess, timeout, and failure tests.

### Phase 11: Configured Validation

- Validate a small watchlist with configured providers.
- Validate a larger named universe.
- Validate premarket, regular, after-hours, weekend, and holiday behavior.
- Validate earnings date availability and disagreement handling.
- Validate provider outage, fallback, stale data, and partial scans.
- Audit provider-call counts and latency.
- Review every output for non-action wording.

## Test Plan

Tests must be deterministic and mostly mock-based. Configured-provider checks
should be narrow and explicit.

### Scope Resolution Tests

- `test_missing_default_scope_fails_closed`
- `test_multiple_default_scopes_fail_validation`
- `test_named_watchlist_resolves_and_deduplicates`
- `test_missing_named_watchlist_is_unavailable_not_empty`
- `test_named_universe_includes_membership_provenance`
- `test_stale_universe_membership_caps_confidence`
- `test_explicit_symbols_enforce_maximum`
- `test_invalid_symbols_reported`
- `test_held_overlay_deduplicates_scope_symbols`
- `test_portfolio_unavailable_does_not_block_nonheld_watchlist`

### Resource Budget Tests

- `test_unbounded_scope_rejected`
- `test_scope_over_limit_does_not_alphabetically_truncate`
- `test_partial_scan_requires_allow_partial`
- `test_partial_scan_reports_coverage`
- `test_depth_shortlist_respects_limit`
- `test_provider_call_budget_stops_with_visible_exclusions`
- `test_timeout_produces_partial_or_unavailable_result`

### Relative Volume Tests

- `test_intraday_rvol_uses_time_aligned_baseline`
- `test_completed_session_rvol_uses_complete_sessions`
- `test_premarket_rvol_does_not_use_regular_session_baseline`
- `test_missing_volume_is_unavailable_not_zero`
- `test_fallback_quote_volume_is_not_trusted`
- `test_fewer_than_ten_baseline_sessions_is_unavailable`
- `test_ten_to_nineteen_sessions_caps_confidence`
- `test_split_mismatch_invalidates_volume_baseline`

### Momentum Tests

- `test_constructive_multitimeframe_momentum`
- `test_defensive_multitimeframe_momentum`
- `test_gap_without_followthrough_is_not_coherent_momentum`
- `test_overextension_reduces_quality`
- `test_intraday_and_medium_term_conflict_is_mixed`
- `test_tic_reclaim_can_resolve_momentum_reversal_context`
- `test_missing_medium_window_caps_score`
- `test_stale_active_session_data_blocks_today_momentum`

### Sector Strength Tests

- `test_group_outperformance_scores_sector_strength`
- `test_group_underperformance_scores_defensive_strength`
- `test_symbol_divergence_from_group`
- `test_sector_context_computed_once_per_group`
- `test_fewer_than_three_members_is_unavailable`
- `test_below_fifty_percent_coverage_is_unavailable`
- `test_mixed_session_windows_block_comparison`
- `test_missing_benchmark_avoids_relative_claim`

### Catalyst Tests

- `test_fresh_company_specific_catalyst_creates_ingress`
- `test_sector_only_news_does_not_become_company_catalyst`
- `test_generic_roundup_adds_no_urgency`
- `test_news_unavailable_is_not_no_catalyst`
- `test_old_catalyst_loses_why_now_strength`
- `test_rumor_cannot_receive_high_catalyst_confidence`
- `test_large_universe_does_not_fetch_news_per_symbol_in_breadth`

### Earnings Tests

- `test_confirmed_upcoming_earnings`
- `test_estimated_earnings_date_labeled_estimated`
- `test_today_before_market_state`
- `test_today_after_market_state`
- `test_today_unknown_timing_caps_confidence`
- `test_recent_earnings_reaction_requires_price_evidence`
- `test_missing_calendar_is_unavailable_not_none_in_window`
- `test_news_headline_does_not_define_next_earnings_date`
- `test_provider_date_disagreement_caps_confidence`
- `test_imminent_earnings_raises_priority_but_caps_setup_confidence`

### Breadth And Shortlist Tests

- `test_watchlist_below_threshold_depth_analyzes_all_eligible`
- `test_large_universe_uses_breadth_before_depth`
- `test_each_ingress_lane_has_quota`
- `test_one_lane_cannot_monopolize_shortlist`
- `test_quiet_fresh_catalyst_candidate_enters_shortlist`
- `test_earnings_candidate_enters_shortlist_without_large_move`
- `test_shortlist_merge_is_deterministic`
- `test_duplicate_candidate_lanes_merge_without_duplicate_analysis`

### TIC Integration Tests

- `test_msi_consumes_tic_setup_result`
- `test_msi_does_not_reimplement_setup_classifier`
- `test_no_clear_setup_remains_no_clear_setup`
- `test_tic_unavailable_blocks_qualified_setup_label`
- `test_missing_anchor_blocks_setup_proximity_reason`
- `test_pending_breakout_without_volume_not_called_confirmed`
- `test_tic_confidence_caps_preserved`

### Opportunity Score Tests

- `test_opportunity_weights_sum_to_one_hundred`
- `test_unavailable_component_is_not_renormalized`
- `test_candidate_requires_sixty_available_weight`
- `test_candidate_requires_price_and_momentum_or_setup`
- `test_high_defensive_setup_can_score_as_attention_opportunity`
- `test_earnings_alone_does_not_create_directional_score`
- `test_imminent_earnings_shifts_candidate_to_event_risk`
- `test_score_breakdown_matches_final_score`

### Why-Now Tests

- `test_rvol_above_threshold_creates_reason`
- `test_rvol_below_threshold_does_not_create_reason`
- `test_fresh_catalyst_reason_includes_timestamp`
- `test_sector_leader_requires_coverage`
- `test_setup_proximity_requires_anchor_and_atr`
- `test_abnormal_extended_hours_reason_preserves_session_label`
- `test_no_material_reason_blocks_primary_rank`
- `test_top_three_reasons_sorted_by_strength_and_recency`
- `test_new_wording_requires_timestamp_evidence`

### Review Priority Tests

- `test_priority_formula_matches_breakdown`
- `test_held_overlay_changes_priority_not_opportunity`
- `test_nonheld_candidate_does_not_invent_held_overlay`
- `test_data_outage_does_not_create_positive_priority`
- `test_event_risk_displayed_separately_when_opportunity_unavailable`
- `test_close_priority_scores_labeled_close`
- `test_priority_wording_is_review_not_action`

### Ranking Tests

- `test_raw_rank_sort_order_is_deterministic`
- `test_alphabetical_final_tiebreaker`
- `test_diversified_view_does_not_change_raw_rank`
- `test_group_limit_applied_only_to_attention_view`
- `test_skipped_raw_candidate_remains_visible`
- `test_no_eligible_candidates_returns_valid_empty_rank`
- `test_partial_rank_never_claims_full_universe`

### Confidence Tests

- `test_candidate_confidence_independent_from_opportunity_score`
- `test_high_opportunity_low_confidence_visible`
- `test_stale_active_price_excludes_candidate`
- `test_fallback_candles_cap_candidate`
- `test_low_sector_coverage_caps_candidate`
- `test_tic_unavailable_caps_candidate`
- `test_scan_confidence_uses_coverage_caps`
- `test_below_fifty_percent_coverage_caps_at_low`
- `test_partial_scan_caps_confidence`
- `test_configured_failure_never_uses_mock_data`

### Formatter And Safety Tests

- `test_required_scan_sections_present`
- `test_scope_and_coverage_visible`
- `test_market_session_and_timestamps_visible`
- `test_unavailable_values_render_as_unavailable`
- `test_top_candidates_include_why_now`
- `test_exclusions_render_reason_codes`
- `test_no_buy_sell_hold_add_trim_language`
- `test_no_action_priority_or_trade_priority_language`
- `test_advisory_boundary_present_for_ranked_candidates`
- `test_full_scan_output_passes_safety_validation`

### Interaction Tests

- `test_daily_attention_question_routes_to_msi`
- `test_named_watchlist_scan_routes_to_msi`
- `test_named_universe_scan_routes_to_msi`
- `test_single_symbol_setup_routes_to_tic`
- `test_portfolio_attention_routes_to_pi1_or_pi3`
- `test_rank_holdings_by_risk_does_not_route_to_msi`
- `test_rank_watchlist_by_opportunity_routes_to_msi`
- `test_unknown_scope_fails_closed`

### CLI Tests

- `test_scan_daily_cli`
- `test_scan_watchlist_cli`
- `test_scan_universe_cli`
- `test_scan_symbols_cli`
- `test_scan_limit_validation`
- `test_no_qualified_candidates_exit_success`
- `test_invalid_scope_exit_failure`
- `test_show_exclusions`
- `test_show_engine_path`

### MCP Tests

- `test_market_scan_tool_listed_after_implementation`
- `test_market_scan_schema_limits_symbols_and_results`
- `test_market_scan_calls_cli_or_interaction_only`
- `test_market_scan_does_not_import_providers`
- `test_market_scan_timeout_returns_tool_error`
- `test_market_scan_preserves_coverage_and_confidence`
- `test_market_scan_has_no_write_or_order_behavior`
- `test_codex_skill_routes_daily_attention_to_market_scan`

### Performance Tests

- `test_breadth_does_not_run_full_analysis_for_every_universe_symbol`
- `test_depth_candidate_analyzed_once`
- `test_sector_context_shared_by_group`
- `test_earnings_lookup_batched`
- `test_per_action_cache_deduplicates_identical_requests`
- `test_scan_cache_does_not_persist_across_actions`
- `test_provider_metrics_report_stage_counts`

## Model And Data Requirements

### Existing Inputs MSI Reuses

From the current analysis engine:

- `AnalysisResult`;
- `DataStatus`;
- `TechnicalAnalysis`;
- `IndicatorSet`;
- `ExtendedHoursSummary`;
- `NewsSummary`;
- `SectorContext`;
- `NarrativeSummary`;
- `Contradiction`;
- `ConfidenceBreakdown`;
- provider provenance and freshness.

From taxonomy:

- group membership;
- peers;
- sector ETFs;
- market-context symbols;
- correlation clusters;
- narrative tags.

From PI-1:

- held status;
- optional `PortfolioPositionAssessment`;
- portfolio attention overlay, when explicitly requested.

From TIC:

- setup kind and score;
- setup confidence;
- level quality;
- breakout/breakdown state;
- catalyst quality;
- volume confirmation;
- confirmation needed.

### New Required Inputs

MSI requires:

- named watchlist and universe definitions;
- universe membership provenance and timestamp;
- a reliable current/breadth market snapshot path;
- sufficient historical volume for time-aligned RVOL;
- multi-horizon candles for momentum;
- typed earnings-calendar events;
- provider-call budget and timeout metadata;
- shared sector baselines;
- TIC shortlist analysis.

### Provider Additions

No provider may be called outside `DataRouter`.

Required provider-neutral additions:

- earnings-calendar protocol and router method;
- batch/coalesced market snapshot protocol or equivalent;
- optional universe-membership protocol for dynamic universes;
- capability-level provenance and partial-result semantics.

Provider support may initially use Finnhub or another configured provider, but
MSI architecture must depend on the protocol and router, not on the provider.

### Optional Inputs

Optional future inputs:

- SEC filing event index;
- analyst-action calendar;
- economic event calendar;
- options-implied move;
- short-interest changes;
- institutional flow;
- stored MSI scan history.

None of these may be inferred from generic news when the typed input is absent.

## Top Blockers Before MSI Can Be Trusted

These blockers should be resolved in order.

1. **TIC is planned but not implemented.**

   Full setup discovery depends on TIC. MSI must not create a second setup
   classifier as a shortcut.

2. **No typed earnings-calendar path exists.**

   `config/providers.yaml` mentions earnings, but provider protocols and
   `DataRouter` expose only quote, candles, news, portfolio, account, and health.
   Earnings awareness cannot be complete until the typed path exists.

3. **No trustworthy broad-universe membership source exists.**

   `config/symbols.yaml` contains useful taxonomy groups, not a complete market
   universe. Broad scans require timestamped membership and instrument filters.

4. **No batch breadth-snapshot capability exists.**

   The current router is primarily per-symbol. A 500-2,000 symbol universe scan
   cannot safely fan out full quote and candle paths without batching,
   coalescing, or an explicit budget.

5. **Relative volume is not session-normalized.**

   Current `IndicatorSet.relative_volume` is useful for symbol analysis but is
   not enough to compare intraday universe candidates fairly. MSI needs
   time-aligned historical baselines.

6. **Volume reliability semantics remain provider-sensitive.**

   Fallback quote volume is currently treated conservatively. MSI must preserve
   this and document candle-volume reliability before using RVOL in ranking.

7. **Sector context is recomputed per symbol.**

   MSI needs shared per-group context and the per-action caching work from the
   latency audit.

8. **The basic watchlist model has no provenance or confidence.**

   `WatchlistSummary` cannot be extended casually into MSI without adding
   scope, coverage, exclusions, candidate confidence, and deterministic
   explanations.

9. **Catalyst ingress for large universes is undefined.**

   Per-symbol news calls across a broad universe are not acceptable. MSI needs
   a batch market-news/event ingress or must limit catalyst-aware scans to
   bounded watchlists.

10. **Default scope is not configured.**

    "What deserves my attention today?" cannot be honest until exactly one
    default daily-attention scope exists.

11. **No MSI safety vocabulary review exists.**

    Opportunity and ranking language can drift into recommendations. Every
    candidate state, score band, and formatter phrase needs review.

12. **No scan-level partial-result contract exists.**

    Provider timeouts and universe coverage loss must become structured
    exclusions and confidence caps, not silent omissions.

## Risks And Guardrails

### Risk: "What Deserves Attention" Becomes "What Should I Trade"

Guardrail:

- Use research-priority language.
- Keep opportunity score separate from expected return.
- Include advisory wording on every ranked item.
- Safety tests block action language.

### Risk: Large Movers Dominate Without Quality

Guardrail:

- Require a material why-now reason.
- Add setup, volume, sector, catalyst, and confidence evidence.
- Treat unsupported large moves as developing or mixed.

### Risk: Missing Data Inflates Scores

Guardrail:

- Do not renormalize missing component weights.
- Require at least 60 available weight.
- Show missing components.
- Apply confidence caps.

### Risk: Low Confidence Names Disappear Completely

Guardrail:

- Keep data-limited and event-risk sections.
- Do not let data-quality uncertainty create positive opportunity points.
- Explain why a symbol was not primary-rank eligible.

### Risk: One Sector Fills The Entire Answer

Guardrail:

- Preserve raw rank.
- Add a separate diversified attention view.
- Show group/cluster limits explicitly.

### Risk: Earnings Awareness Sounds Directional

Guardrail:

- Earnings raises urgency and uncertainty.
- It does not imply positive or negative direction.
- Imminent events cap setup confidence.

### Risk: The Scanner Claims Market-Wide Coverage

Guardrail:

- Show scope name, source, membership timestamp, and coverage.
- Reject unbounded scopes.
- Label partial scans.

### Risk: Provider Costs And Latency Explode

Guardrail:

- Two-stage scan.
- Batch/coalesced breadth path.
- Lane quotas.
- Bounded depth shortlist.
- Per-action cache.
- Provider-call and time budgets.

### Risk: Quiet Catalyst Names Are Missed

Guardrail:

- Separate catalyst and earnings ingress lanes.
- Do not shortlist only by price or volume.

### Risk: Scanner Logic Leaks Into MCP Or Codex

Guardrail:

- Engine owns scope resolution, scoring, ranking, confidence, and exclusions.
- MCP and Codex only route and restate.

### Risk: Current And Historical Claims Blur

Guardrail:

- Initial MSI is current-state only.
- No rank-change or "new since last scan" wording without stored MSI history.
- Timestamps required for fresh/new wording.

### Risk: Held Overlay Replaces Portfolio Intelligence

Guardrail:

- PI-1 remains the portfolio-risk source.
- Held overlay affects review priority only.
- Market opportunity and portfolio risk remain separate fields.

## Acceptance Criteria

MSI is ready only when:

- The engine can answer "What deserves my attention today?" for exactly one
  configured default scope.
- Named watchlists, named universes, taxonomy groups, and explicit symbol lists
  resolve deterministically.
- Every scan reports scope source, membership timestamp, counts, coverage,
  market session, and data timestamps.
- Universe scans are bounded and use a two-stage breadth/depth design.
- Provider-call and time budgets are enforced without silent symbol loss.
- Relative volume is session-aware, time-aligned, and fail-closed.
- Momentum is multi-horizon, directional, and overextension-aware.
- Sector strength uses adequate group coverage and shared context.
- Catalyst integration distinguishes company, sector, macro, generic, and
  unavailable evidence.
- Earnings awareness uses a typed router capability and distinguishes confirmed,
  estimated, imminent, recent, and unavailable states.
- Setup discovery consumes TIC and does not duplicate it.
- Opportunity score, why-now reasons, review priority, and confidence are
  separate structured models.
- Missing score components are not renormalized.
- Every primary candidate has at least one material, timestamp-supported
  why-now reason.
- Review priority is clearly review ordering, not action ordering.
- Raw rank and diversified attention view are both explainable.
- High-opportunity/low-confidence candidates remain visibly labeled.
- A scan with no eligible candidates produces a valid
  no-qualified-candidate answer.
- Excluded and data-limited symbols are visible with reasons.
- Configured provider failure never substitutes mock data.
- Interaction routing keeps single-symbol, portfolio, PI-2, PI-3, TIC, and MSI
  intents distinct.
- CLI provides explicit daily, watchlist, universe, and symbol-list scan paths.
- MCP remains thin and calls the existing CLI/interaction path.
- Codex skill guidance routes scan questions to the MSI MCP tool and preserves
  engine output as the source of truth.
- All formatted output passes safety validation and contains no executable or
  recommendation-style language.
- Full deterministic unit suite passes.
- Configured validation confirms acceptable coverage, provider-call count,
  latency, and truthfulness across market sessions.
- A non-implementer wording review approves every candidate state, score band,
  ranking explanation, and advisory boundary.
