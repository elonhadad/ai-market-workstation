# Portfolio Intelligence PI-2 Plan

This document plans PI-2 only. It does not implement runtime behavior.

PI-2 adds explicit portfolio history so the workstation can answer
change-over-time questions without agent-side inference. PI-1 ranks the current
portfolio state. PI-2 should persist timestamped PI-1 evidence and compare
snapshots only when comparable stored history exists.

## Goals

PI-2 should let the engine answer questions such as:

- What changed since yesterday?
- Is MNTS getting worse?
- Has RGTI moved up in risk ranking?
- Which holding improved most recently?
- Which holding is deteriorating fastest?
- Is my portfolio healthier or weaker than yesterday?
- What changed since my last portfolio review?
- Show me risk trend for the last 7 days.

The output must distinguish true stored historical change from current-session
market context. If no stored baseline exists, the answer must say history is
unavailable and fall back to PI-1 current-state rankings.

## Non-Goals

PI-2 must not include:

- TA-2 or new technical-analysis pattern intelligence.
- New market data providers.
- Provider calls outside `DataRouter`.
- Autonomous jobs, background schedulers, alerts, or monitoring.
- Cloud storage or external services.
- Broker credentials, account identifiers, or secrets in persisted rows.
- Trading, order, allocation, rebalancing, stop-loss, or execution logic.
- Agent-side rank movement inference.
- A new confidence philosophy separate from the existing conservative model.

## Current State

PI-1 can produce current portfolio rankings:

```text
portfolio prompt
  -> interaction forced or portfolio route
  -> PortfolioAnalysisRequest
  -> analyze_portfolio_with_router
  -> DataRouter.get_positions
  -> analyze_with_router per held symbol
  -> portfolio rankings
  -> format_portfolio_analysis
  -> safety validation
```

PI-1 deliberately does not store or compare portfolio history. It says no stored
prior portfolio snapshot is available. This prevents false claims such as "RGTI
moved up in risk ranking" when only one current-state analysis exists.

PI-2 should add the missing persistence and comparison layer while preserving
PI-1 as the current-state source of truth.

## Proposed Architecture

Add a portfolio history layer beside the existing PI-1 analyzer:

```text
Explicit snapshot command/tool
  -> existing ask/portfolio analysis flow
  -> PortfolioAnalysisResult
  -> PortfolioSnapshotBuilder
  -> PortfolioHistoryStore SQLite repository
  -> saved snapshot and per-position rows
```

```text
History/change question
  -> interaction/MCP future route
  -> PortfolioHistoryRequest
  -> PortfolioHistoryStore
  -> load latest and baseline snapshots
  -> PortfolioComparisonEngine
  -> PortfolioHistoryResult
  -> format_portfolio_history
  -> safety validation
```

Proposed modules for implementation:

```text
src/ai_market_workstation/portfolio_history.py
src/ai_market_workstation/storage/portfolio_history.py
src/ai_market_workstation/response.py
```

The storage repository owns SQLite reads/writes. The comparison engine owns
deterministic change calculations. The formatter owns user-facing wording. MCP
and CLI wrappers must call existing engine/interaction entry points, not
providers directly.

Local write semantics are intentionally narrow:

- MCP and CLI remain broker-read-only. They must not write to brokerage,
  provider, order, allocation, or account systems.
- PI-2 may write only to the local SQLite history database, and only through
  explicit snapshot capture tools or commands.
- History writes must never be triggered implicitly by ordinary market,
  portfolio, or symbol questions.
- A local history write is not a trading action and must not be described as
  one.

## Data Flow

### Capture Flow

```text
capture_portfolio_snapshot
  -> run PI-1 portfolio analysis
  -> fail closed if portfolio unavailable
  -> normalize PortfolioAnalysisResult into snapshot rows
  -> write snapshot metadata
  -> write per-position snapshot rows
  -> write ranking snapshot rows
  -> return snapshot id, timestamp, position count, limitations
```

Snapshot capture should be explicit. PI-2 should not add autonomous capture,
scheduled capture, or background monitoring.

### Comparison Flow

```text
portfolio_change_briefing(question)
  -> classify requested baseline
  -> load latest snapshot
  -> load prior snapshot by policy
  -> check comparability
  -> calculate changes
  -> build truthfulness limitations
  -> format comparison result
```

Baseline policies:

- `previous`: immediately preceding snapshot before the latest snapshot.
- `yesterday`: latest snapshot from the previous market date if available.
- `last_review`: most recent snapshot marked as a review snapshot.
- `last_n_days`: snapshots within a requested lookback, such as 7 days.

If the requested baseline is missing, stale, or not comparable, PI-2 must not
substitute a different baseline without saying so.

Market-date semantics:

- `captured_at_utc` is the canonical persisted instant.
- `captured_at_israel` is the user-facing display timestamp.
- `market_date_et` is the U.S. equities market date used for previous-day and
  weekly comparisons.
- `market_session` records closed, premarket, regular, or after-hours context at
  capture time.
- "Yesterday" means the previous U.S. equities market date, not the Israel
  calendar date.
- On weekends and U.S. market holidays, "yesterday" skips to the previous U.S.
  equities market date. If no snapshot exists for that market date, the answer
  must say the comparison is unavailable.

## Data Model

Names are planned, not fixed.

```python
SnapshotKind = Literal["capture", "review", "manual_validation"]
NamedRank = Literal[
    "attention_first",
    "biggest_damage",
    "closest_to_support",
    "weakest_technical",
    "strongest_technical",
    "largest_exposure",
    "carrying_positive_contributor",
]


@dataclass(frozen=True)
class PnlSourceCoverage:
    broker_reported_count: int
    estimated_count: int
    unavailable_count: int


@dataclass(frozen=True)
class PortfolioDataCoverage:
    position_count: int
    market_value_available_count: int
    pnl_available_count: int
    support_distance_available_count: int
    technical_score_available_count: int
    stale_or_fallback_count: int


@dataclass(frozen=True)
class VersionCompatibility:
    comparable: bool
    mismatched_fields: tuple[str, ...]
    confidence_cap: int | None
    explanation: str


@dataclass(frozen=True)
class PortfolioSnapshot:
    snapshot_id: int
    portfolio_scope_id: str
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
    pnl_source_coverage: PnlSourceCoverage
    data_coverage: PortfolioDataCoverage
    portfolio_confidence: int
    confidence_band: str
    snapshot_schema_version: int
    engine_version: str
    confidence_model_version: str
    pi_version: str
    limitations: tuple[str, ...]
```

```python
@dataclass(frozen=True)
class PortfolioPositionSnapshot:
    snapshot_id: int
    canonical_symbol: str
    provider_symbol: str
    instrument_id: str | None
    currency: str
    security_type: str
    quantity: float
    market_value: float | None
    pnl: float | None
    pnl_pct: float | None
    pnl_source: str
    pnl_source_coverage: str
    support_distance_pct: float | None
    support: float | None
    latest_price: float | None
    technical_score: int | None
    technical_trend: str | None
    attention_score: float | None
    data_quality_score: float | None
    health_score_inputs: Mapping[str, float | None]
    confidence_score: int
    confidence_band: str
    freshness: Freshness
    data_quality_flags: tuple[str, ...]
    limitations: tuple[str, ...]
```

```python
@dataclass(frozen=True)
class PortfolioRankingSnapshot:
    snapshot_id: int
    ranking_name: NamedRank
    ranking_method: str
    ranking_version: str
    canonical_symbol: str
    rank: int
    score: float
    label: str
    evidence: tuple[str, ...]
    limitations: tuple[str, ...]
```

```python
@dataclass(frozen=True)
class PortfolioComparisonRequest:
    question: str = ""
    baseline_policy: str = "previous"
    lookback_days: int | None = None
```

```python
@dataclass(frozen=True)
class PortfolioPositionChange:
    canonical_symbol: str
    current_snapshot_id: int
    baseline_snapshot_id: int
    position_status: Literal["unchanged", "added", "removed"]
    quantity_change: float | None
    quantity_changed: bool
    market_value_change: float | None
    pnl_change: float | None
    pnl_pct_change: float | None
    support_distance_change_pct: float | None
    technical_score_change: int | None
    attention_first_rank_change: int | None
    biggest_damage_rank_change: int | None
    closest_to_support_rank_change: int | None
    weakest_technical_rank_change: int | None
    strongest_technical_rank_change: int | None
    largest_exposure_rank_change: int | None
    carrying_positive_contributor_rank_change: int | None
    confidence_change: int | None
    data_quality_change: str
    explanation: str
    limitations: tuple[str, ...]
```

```python
@dataclass(frozen=True)
class PortfolioComparisonResult:
    current_snapshot: PortfolioSnapshot | None
    baseline_snapshot: PortfolioSnapshot | None
    current_snapshot_id: int | None
    baseline_snapshot_id: int | None
    baseline_policy: str
    comparison_interval: str | None
    snapshot_count_used: int
    data_coverage: PortfolioDataCoverage
    version_compatibility: VersionCompatibility
    comparable: bool
    summary: str
    changes: tuple[PortfolioPositionChange, ...]
    biggest_deterioration: PortfolioPositionChange | None
    biggest_improvement: PortfolioPositionChange | None
    named_rank_changes: Mapping[NamedRank, tuple[PortfolioPositionChange, ...]]
    portfolio_health_direction: str
    confidence: int
    limitations: tuple[str, ...]
    sections: dict[str, str]
```

Snapshot comparability metadata is mandatory:

- `snapshot_schema_version` identifies storage field semantics.
- `engine_version` identifies the analysis engine that produced the snapshot.
- `ranking_method` and `ranking_version` identify rank semantics for each
  ranking row.
- `confidence_model_version` identifies confidence scoring semantics.
- `pi_version` identifies the PI model family that built the snapshot.

Comparisons must refuse rank movement, or downgrade overall comparison
confidence, when these versions differ. A schema or ranking version mismatch
must not be hidden behind a normal comparison.

Portfolio scope is mandatory:

- `portfolio_scope_id` or `account_alias_hash` is a local, non-secret scope key
  derived from user configuration.
- The broker account number must never be stored.
- Comparisons are blocked when snapshot scopes differ.
- If a future multi-account setup exists, scope labels must be explicit in
  output without exposing broker identifiers.

Position and instrument identity rules:

- `canonical_symbol` is the normalized engine symbol used for matching.
- `provider_symbol` preserves the provider-facing symbol when it differs.
- `instrument_id` is optional and may be stored only if it is non-secret and
  safe to persist locally.
- `currency` and `security_type` are stored so later comparisons do not compare
  incompatible instruments.
- Added, removed, and quantity-changed positions weaken conclusions before any
  deterioration or improvement language is used.

## Storage Plan

Use local SQLite only. Do not use cloud storage or external services.

The existing migration already has early `portfolio_snapshots` and `positions`
tables. PI-2 should avoid overloading those broad Phase 1 placeholders if doing
so would blur history semantics. Prefer an additive migration with explicit PI-2
tables:

```text
002_portfolio_history.sql
```

Proposed tables:

```sql
portfolio_history_snapshots
  id INTEGER PRIMARY KEY
  portfolio_scope_id TEXT NOT NULL
  snapshot_kind TEXT NOT NULL
  review_note TEXT
  captured_at_utc TEXT NOT NULL
  captured_at_israel TEXT NOT NULL
  market_date_et TEXT NOT NULL
  market_session TEXT NOT NULL
  source TEXT NOT NULL
  positions_provider TEXT NOT NULL
  positions_freshness TEXT NOT NULL
  positions_timestamp TEXT
  position_count INTEGER NOT NULL
  total_market_value REAL
  total_broker_reported_pnl REAL
  total_estimated_pnl REAL
  pnl_source_coverage_json TEXT NOT NULL
  data_coverage_json TEXT NOT NULL
  portfolio_confidence INTEGER NOT NULL
  confidence_band TEXT NOT NULL
  snapshot_schema_version INTEGER NOT NULL
  engine_version TEXT NOT NULL
  confidence_model_version TEXT NOT NULL
  pi_version TEXT NOT NULL
  limitations_json TEXT NOT NULL
```

```sql
portfolio_history_positions
  id INTEGER PRIMARY KEY
  snapshot_id INTEGER NOT NULL
  canonical_symbol TEXT NOT NULL
  provider_symbol TEXT NOT NULL
  instrument_id TEXT
  currency TEXT NOT NULL
  security_type TEXT NOT NULL
  quantity REAL NOT NULL
  market_value REAL
  pnl REAL
  pnl_pct REAL
  pnl_source TEXT NOT NULL
  pnl_source_coverage TEXT NOT NULL
  support_distance_pct REAL
  support REAL
  latest_price REAL
  technical_score INTEGER
  technical_trend TEXT
  attention_score REAL
  data_quality_score REAL
  health_score_inputs_json TEXT NOT NULL
  confidence_score INTEGER NOT NULL
  confidence_band TEXT NOT NULL
  freshness TEXT NOT NULL
  data_quality_flags_json TEXT NOT NULL
  limitations_json TEXT NOT NULL
  FOREIGN KEY(snapshot_id) REFERENCES portfolio_history_snapshots(id)
```

```sql
portfolio_history_rankings
  id INTEGER PRIMARY KEY
  snapshot_id INTEGER NOT NULL
  ranking_name TEXT NOT NULL
  ranking_method TEXT NOT NULL
  ranking_version TEXT NOT NULL
  canonical_symbol TEXT NOT NULL
  rank INTEGER NOT NULL
  score REAL NOT NULL
  label TEXT NOT NULL
  evidence_json TEXT NOT NULL
  limitations_json TEXT NOT NULL
  FOREIGN KEY(snapshot_id) REFERENCES portfolio_history_snapshots(id)
```

Suggested indexes:

```sql
CREATE INDEX idx_portfolio_history_snapshots_scope_captured
    ON portfolio_history_snapshots(portfolio_scope_id, captured_at_utc);

CREATE INDEX idx_portfolio_history_snapshots_scope_market_date
    ON portfolio_history_snapshots(portfolio_scope_id, market_date_et, snapshot_kind);

CREATE INDEX idx_portfolio_history_positions_symbol_snapshot
    ON portfolio_history_positions(canonical_symbol, snapshot_id);

CREATE INDEX idx_portfolio_history_rankings_snapshot_name
    ON portfolio_history_rankings(snapshot_id, ranking_name);

CREATE UNIQUE INDEX idx_portfolio_history_positions_unique_symbol
    ON portfolio_history_positions(snapshot_id, canonical_symbol);

CREATE UNIQUE INDEX idx_portfolio_history_rankings_unique_rank
    ON portfolio_history_rankings(snapshot_id, ranking_name, rank);

CREATE UNIQUE INDEX idx_portfolio_history_rankings_unique_symbol
    ON portfolio_history_rankings(snapshot_id, ranking_name, canonical_symbol);
```

Storage rules:

- Store normalized engine fields, not raw provider payloads.
- Store no secrets, broker credentials, access tokens, or account identifiers.
- Store a sanitized local `portfolio_scope_id` or `account_alias_hash`, not a
  broker account number.
- Persist timestamps in ISO form and show Israel-time renderings in output.
- Store JSON only for small structured lists such as limitations and evidence.
- Keep migrations additive and deterministic.
- Store ranking rows only for named PI-1 ranks:
  `attention_first`, `biggest_damage`, `closest_to_support`,
  `weakest_technical`, `strongest_technical`, `largest_exposure`, and
  `carrying_positive_contributor`.
- Store normalized numeric fields needed by PI-3, including attention score,
  data-quality score, support distance, technical score, PnL source coverage,
  and health-score inputs.

Atomicity and recovery rules:

- Open SQLite connections with `PRAGMA foreign_keys=ON`.
- Write snapshot metadata, positions, and ranking rows in one transaction.
- Roll back the entire snapshot if any metadata, position, or ranking write
  fails.
- A partial snapshot must never be visible to comparison logic.
- Corrupt or unreadable databases must fail closed with a history-unavailable
  diagnostic.
- The application must not silently recreate a corrupt database in a way that
  erases history. Recovery should require an explicit user action such as
  moving the corrupt file aside.

## Snapshot Lifecycle

### Capture

Snapshot capture should be explicit and user-triggered:

```text
python -m ai_market_workstation.cli portfolio-snapshot capture --providers configured
```

or through future MCP:

```text
capture_portfolio_snapshot()
```

Capture creates `snapshot_kind="capture"` by default. It is a local SQLite write
only; it must not write to any broker, provider, order, allocation, or account
system.

Review snapshots are explicit baselines:

```text
python -m ai_market_workstation.cli portfolio-history capture --kind review \
  --review-note "manual morning review"
```

or through future MCP:

```text
capture_portfolio_snapshot(snapshot_kind="review", review_note="manual review")
```

A review snapshot is created by running the same PI-1 portfolio analysis and
storing the result with `snapshot_kind="review"`. `review_note` is optional,
local only, and must not contain secrets. A `last_review` comparison may use
only snapshots whose `snapshot_kind` is `review`; ordinary captures and manual
validations do not satisfy that baseline.

Manual validation snapshots use `snapshot_kind="manual_validation"` and are for
explicitly marked local checks. They should not be used as normal review
baselines unless the user asks for that snapshot kind.

Capture should return:

- snapshot id
- captured timestamp in Israel time
- market date in ET
- snapshot kind
- portfolio scope label without broker account identifiers
- provider and freshness
- number of positions captured
- top current risk lenses
- limitations
- reminder that no trading action was taken

### Status

History status should answer operational questions without running analysis:

```text
portfolio_history_status()
```

Output:

- snapshot count
- latest snapshot timestamp
- earliest snapshot timestamp
- symbols covered
- most recent snapshot freshness
- whether there is enough history for yesterday / previous / 7-day comparison

### Retention

Initial PI-2 can keep all snapshots. A later cleanup policy may be added, but it
must not silently delete history used for user-visible trend claims.

### Idempotency

The first implementation should detect duplicate or near-duplicate captures for
the same `portfolio_scope_id`, `snapshot_kind`, and `market_date_et`.

Minimum behavior:

- Exact duplicate snapshot content within a short window can be rejected with a
  clear "already captured" message or saved with a duplicate warning.
- Near-duplicate captures within minutes can be allowed, but comparison output
  must disclose that the interval may not represent a meaningful change.
- Duplicate handling must never merge rows across portfolio scopes.

## Comparison Logic

Comparison should be deterministic and explanation-first.

### Position Matching

Match positions by `canonical_symbol` within the same `portfolio_scope_id`.
Provider symbols are evidence, not the primary join key.

Cases:

- Symbol exists in both snapshots: compare metrics.
- Symbol exists only in latest: report as new in captured portfolio history.
- Symbol exists only in baseline: report as no longer present in latest snapshot.
- Quantity changed: disclose quantity change before interpreting PnL movement.
- Currency or security type differs: block direct metric comparison and report
  the instrument identity mismatch.

### Metric Changes

For each shared symbol:

- `market_value_change = latest.market_value - baseline.market_value` when both
  values are available.
- `pnl_change = latest.pnl - baseline.pnl` when both values are available and PnL
  sources are comparable.
- `support_distance_change_pct = latest.distance - baseline.distance` when both
  support distances are available.
- `technical_score_change = latest.technical_score - baseline.technical_score`
  when both scores are available.
- named rank changes are computed separately for each supported ranking name.
- `confidence_change = latest.confidence_score - baseline.confidence_score`.

Missing values must produce unavailable comparison fields, not zero deltas.

### Ranking Movement

Rank movement is valid only for named PI-1 rankings:

- `attention_first`
- `biggest_damage`
- `closest_to_support`
- `weakest_technical`
- `strongest_technical`
- `largest_exposure`
- `carrying_positive_contributor`

Generic `risk_rank_change` must not exist. "Risk" is a user-facing category that
may combine several lenses, while movement must be measured in one named rank at
a time.

Comparable ranking conditions:

- same `portfolio_scope_id`
- same `snapshot_schema_version` or an approved migration compatibility rule
- same `engine_version` or confidence is capped with an explicit warning
- same `confidence_model_version` or comparison confidence is capped
- same `pi_version` or comparison confidence is capped
- same `ranking_method` and `ranking_version`
- same ranking label semantics
- no unavailable portfolio snapshot
- current and baseline both include the symbol or explicitly explain added or
  removed status
- top-ranking inputs are not dominated by missing data

If ranking versions differ, named rank movement for that ranking is unavailable.
If confidence model or engine versions differ, the comparison may still report
raw metric changes but must downgrade confidence and explain why.

User-facing wording:

- "RGTI moved from #3 to #1 in attention-first ranking" only when both ranks
  exist in stored snapshots.
- "RGTI moved closer to #1 in closest-to-support ranking" only when both
  snapshots contain comparable `closest_to_support` rank rows.
- "Rank movement is unavailable because there is no prior snapshot" when the
  baseline is missing.
- "Rank movement is not comparable because the baseline had missing support
  data" when the old ranking was data-limited.
- "RGTI risk ranking moved up" is forbidden because it hides which named ranking
  changed.

### Improving And Deteriorating

Initial deterministic scoring:

```text
deterioration_score =
  negative_pnl_change_weight
  + worse_support_distance_weight
  + weaker_technical_score_weight
  + higher_attention_rank_weight
  + lower_confidence_weight
  + worse_data_quality_weight
```

```text
improvement_score =
  positive_pnl_change_weight
  + better_support_distance_weight
  + stronger_technical_score_weight
  + lower_attention_rank_weight
  + higher_confidence_weight
  + better_data_quality_weight
```

Do not call a symbol "better" or "worse" from one metric alone unless the output
names the exact metric:

- acceptable: "MNTS has worse broker-reported PnL versus the previous snapshot."
- avoid: "MNTS is getting worse" unless multiple comparable deterioration
  signals support that conclusion.

### Portfolio Health Direction

Portfolio-level direction can be:

```text
stronger
weaker
mixed
unchanged
unavailable
```

Compute it conservatively from:

- aggregate broker-reported PnL change
- count of improving vs deteriorating positions
- movement in attention-first and biggest-damage rankings
- data-quality changes
- confidence changes

If signals conflict, choose `mixed` and explain the conflict.

### Trend Over Last N Days

For "last 7 days":

- require at least two snapshots in the window for a minimal trend
- prefer three or more snapshots for trend confidence above low
- use timestamped rows, not calendar assumptions
- list snapshot timestamps used
- disclose gaps, duplicate captures, and stale data

Trend output should use compact tables:

```text
Symbol | latest rank | prior rank | rank change | PnL change | support distance change | confidence change
```

### Comparison Result Metadata

Every comparison result must carry metadata used by the formatter:

- `comparison_interval`: human-readable interval such as previous snapshot,
  previous U.S. market date, last review, or 7-day window.
- `snapshot_count_used`: count of snapshots used in the comparison or trend.
- `baseline_snapshot_id`: exact stored baseline snapshot.
- `current_snapshot_id`: exact stored current snapshot.
- `data_coverage`: comparable counts for market value, PnL, support distance,
  technical score, stale/fallback rows, and unavailable rows.
- `version_compatibility`: mismatched schema, engine, ranking, confidence, or PI
  versions plus any confidence cap.

The formatter must show enough of this metadata to make history claims
traceable, while keeping broker account identifiers out of output.

## Confidence And Truthfulness Rules

PI-2 must preserve PI-1 truthfulness and add history-specific rules:

- If no snapshot exists, say no portfolio history exists.
- If only one snapshot exists, say comparison is unavailable.
- If no prior snapshot matches the requested baseline, say so.
- If `last_review` is requested and no `snapshot_kind="review"` snapshot exists,
  say last-review comparison is unavailable.
- If portfolio scopes differ, block the comparison.
- If schema or ranking versions differ, block affected rank movement.
- If engine, confidence model, or PI versions differ, cap confidence and explain
  the version mismatch.
- Do not infer yesterday from latest candles or current market data.
- Resolve "yesterday" as previous U.S. equities market date, not Israel calendar
  date.
- Do not infer rank movement from current rankings.
- Do not compare broker-reported PnL to estimated PnL without labeling the
  source mismatch.
- Do not compare stale baseline data to fresh latest data without a caveat.
- Do not treat missing market value, PnL, support distance, technical score, or
  rank as zero.
- Always show latest and baseline snapshot timestamps in Israel time.
- Always show the snapshot count used for a trend.
- If data quality changed materially, include it in the answer and cap
  confidence.

History confidence inputs:

- latest snapshot confidence
- baseline snapshot confidence
- freshness and provider quality of both snapshots
- completeness of comparable fields
- time distance between snapshots
- number of snapshots used for trend
- ranking method compatibility
- data-quality changes

Suggested caps:

- no latest snapshot: unavailable result
- one snapshot only: no comparison above unavailable
- baseline missing: no comparison above unavailable
- portfolio scope mismatch: unavailable result
- last-review baseline missing: unavailable result
- snapshot schema mismatch: unavailable result unless an explicit migration
  compatibility rule exists
- ranking method mismatch: rank movement unavailable
- ranking version mismatch: affected rank movement unavailable
- confidence model mismatch: comparison confidence capped at 60
- engine or PI version mismatch: comparison confidence capped at 65 unless a
  compatibility map says otherwise
- stale or fallback data in either top comparison item: comparison confidence cap
  at 70
- less than three snapshots for 7-day trend: trend confidence cap at 60
- source mismatch between broker-reported and estimated PnL: contribution-change
  confidence cap at 65

## Output Shape

Future `format_portfolio_history(result)` should produce compact plain text:

```text
Portfolio history summary
Snapshot timestamps
What changed
Improved most
Deteriorated most
Rank movement
Portfolio health direction
Per-position change table
Data quality and limitations
Confidence
Advisory note
```

Required wording:

- "Current snapshot: <Israel time>."
- "Baseline snapshot: <Israel time>."
- "Market date: <ET market date>."
- "Rank movement is unavailable" when no comparable prior rank exists.
- "Last-review comparison is unavailable" when no review snapshot exists.
- "Comparison blocked because portfolio scopes differ" when scopes differ.
- "Version mismatch limits this comparison" when engine, PI, ranking, schema, or
  confidence versions differ.
- "This is advisory portfolio history analysis, not an instruction to trade."

Forbidden wording:

- buy, sell, hold, add, trim, stop, exit, enter
- action priority
- trade priority
- "getting worse" without metric and snapshot evidence
- "moved up" without stored rank evidence

## MCP Plan

Future tools:

```text
capture_portfolio_snapshot()
portfolio_change_briefing(question?)
portfolio_history_status()
```

### `capture_portfolio_snapshot()`

Purpose:

- User-triggered snapshot capture.
- Calls existing ask/portfolio analysis flow or an equivalent engine entry point.
- Stores normalized PI-1 result in SQLite.
- Returns snapshot id, timestamp, count, limitations, and advisory boundary.

Boundaries:

- No direct provider calls from MCP.
- No trading/order tool.
- No autonomous scheduling.
- No raw secrets in output.
- This tool is allowed to write only to local SQLite history.
- It must not write to broker, provider, order, allocation, or account systems.

### `portfolio_change_briefing(question?)`

Purpose:

- Answer history questions from stored snapshots.
- Default question could be "What changed since my last portfolio review?"
- Must fail closed when insufficient history exists.
- Must not capture a snapshot implicitly.
- Must not assert movement unless stored comparable snapshots support it.

Routing examples:

```text
What changed since yesterday? -> portfolio_change_briefing
Has RGTI moved up in risk ranking? -> portfolio_change_briefing
Show me risk trend for the last 7 days -> portfolio_change_briefing
What is my biggest risk right now? -> portfolio_briefing
Check my positions -> check_positions
Analyze RGTI -> ask_market
```

### `portfolio_history_status()`

Purpose:

- Show whether history exists and which comparisons are possible.
- Does not capture a new snapshot.
- Does not run provider calls.

## CLI Plan

Possible commands:

```bash
python -m ai_market_workstation.cli portfolio-history capture --providers configured
python -m ai_market_workstation.cli portfolio-history capture --kind review --review-note "manual review"
python -m ai_market_workstation.cli portfolio-history status
python -m ai_market_workstation.cli portfolio-history compare --baseline previous
python -m ai_market_workstation.cli portfolio-history compare --baseline yesterday
python -m ai_market_workstation.cli portfolio-history trend --days 7
```

The existing `ask` command can later route history prompts once the comparison
engine and formatter are tested:

```bash
python -m ai_market_workstation.cli ask "Has RGTI moved up in risk ranking?" --providers configured
```

Routing rule:

- Current-state portfolio prompts use PI-1.
- Change-over-time prompts use PI-2 only when history exists.
- If PI-2 history is missing, return a history-unavailable answer and optionally
  include PI-1 current-state context only if clearly labeled.
- `last_review` prompts require at least one stored review snapshot.
- Ordinary history questions must not create snapshots automatically.

## Test Plan

Tests should be deterministic and mostly mock/temporary-SQLite based.

### Schema And Repository Tests

- migration applies to an empty SQLite database
- repository saves a snapshot and returns it by id
- repository returns latest snapshot
- repository returns previous snapshot before latest
- repository returns latest snapshot for previous market date when available
- repository returns snapshots in a lookback window
- missing database/table fails with controlled error or migration-required result
- no account id, token, or credential field is required for storage
- transaction rollback leaves no partial snapshot after a ranking write failure
- `PRAGMA foreign_keys=ON` rejects orphan position and ranking rows
- corrupt database fails closed and does not silently recreate history
- duplicate or near-duplicate captures are rejected or clearly flagged
- portfolio scope mismatch blocks comparison
- stored broker account numbers are not accepted as required schema fields

### Snapshot Builder Tests

- captures all held symbols from `PortfolioAnalysisResult`
- preserves broker-reported PnL source
- preserves estimated PnL source
- preserves unavailable PnL as unavailable
- preserves support distance and technical score when available
- preserves freshness, confidence, flags, and limitations
- does not store raw provider errors beyond sanitized limitations
- fails closed if PI-1 portfolio result is unavailable
- writes `snapshot_schema_version`, `engine_version`, `confidence_model_version`,
  `pi_version`, and ranking versions
- stores `captured_at_utc`, `captured_at_israel`, `market_date_et`, and
  `market_session`
- stores `snapshot_kind` and optional `review_note`
- stores canonical symbol, provider symbol, currency, and security type
- stores normalized numeric PI-3 inputs for attention score, data-quality score,
  support distance, technical score, PnL source coverage, and health-score inputs

### Comparison Tests

- no snapshots returns history-unavailable result
- one snapshot returns comparison-unavailable result
- previous snapshot comparison computes PnL delta
- yesterday comparison requires a previous-date snapshot
- weekend "yesterday" resolves to the previous U.S. equities market date
- missing PnL does not become zero delta
- broker-reported vs estimated PnL source mismatch is disclosed
- rank movement computes #3 to #1 only from stored ranking rows
- rank movement unavailable when ranking method missing or mismatched
- version mismatch prevents affected rank movement
- confidence model mismatch caps comparison confidence
- snapshot schema mismatch blocks comparison unless compatibility is explicit
- support-distance deterioration ranks correctly
- technical-score improvement ranks correctly
- new symbol and removed symbol are disclosed
- quantity change is disclosed before interpreting PnL movement
- quantity change weakens deterioration and improvement conclusions
- last-review comparison is unavailable unless a review snapshot exists
- data-quality degradation caps confidence
- 7-day trend lists snapshot timestamps used

### Formatter Tests

- required sections appear
- latest and baseline Israel timestamps appear
- no-history output says no stored snapshot exists
- one-snapshot output says no comparison baseline exists
- rank movement is not asserted without stored ranks
- stale/missing/fallback limitations appear
- confidence and caps appear
- output has no forbidden trade/action language

### Interaction And MCP Tests

- `What changed since yesterday?` routes to PI-2 after implementation
- `Has RGTI moved up in risk ranking?` routes to PI-2, not symbol analysis
- `What is my biggest risk right now?` remains PI-1
- `Check my positions` remains raw positions
- `Analyze RGTI` remains symbol analysis
- MCP `portfolio_change_briefing` calls existing ask/interaction flow
- MCP `capture_portfolio_snapshot` does not call providers directly
- MCP `portfolio_history_status` does not run capture
- invalid/oversized questions fail closed

### Configured Validation

Manual configured validation should be separate from unit tests:

- capture snapshot with configured providers
- check history status
- capture a second snapshot later
- compare previous snapshots
- verify timestamps and freshness labels
- verify no rank movement appears before two snapshots exist

## Phased Implementation

### Phase 1: Models And Storage

- Add PI-2 dataclasses/enums.
- Add SQLite migration for explicit history tables.
- Add `PortfolioHistoryStore` with save/load methods.
- Add portfolio scope, snapshot kind, version metadata, market-date fields, and
  named rank storage.
- Add transaction-wrapped writes and corrupt-DB fail-closed handling.
- Add repository tests using temporary SQLite.
- No CLI, MCP, or interaction routing yet.

### Phase 2: Snapshot Builder

- Convert `PortfolioAnalysisResult` to snapshot rows.
- Preserve labels, freshness, confidence, limitations, rankings, and evidence.
- Preserve canonical/provider symbols, instrument metadata, normalized scores,
  coverage counts, and PI/ranking/confidence version fields.
- Add explicit capture engine function.
- Add tests for unavailable portfolio and missing fields.

### Phase 3: Comparison Engine

- Implement previous/yesterday/lookback comparison logic.
- Implement per-symbol change records.
- Implement rank movement only from stored ranking rows.
- Implement `last_review` only from `snapshot_kind="review"`.
- Block comparisons across portfolio scopes and incompatible schema/ranking
  versions.
- Implement conservative history confidence.
- Add deterministic comparison tests.

### Phase 4: Formatter

- Add `format_portfolio_history`.
- Add no-history, one-snapshot, comparison, and trend output tests.
- Enforce advisory-only wording.

### Phase 5: CLI

- Add explicit `portfolio-history capture/status/compare/trend` commands.
- Keep ask routing unchanged until CLI behavior is validated.
- Add CLI tests with temp SQLite.

### Phase 6: Interaction And MCP

- Add `portfolio_change_briefing`, `capture_portfolio_snapshot`, and
  `portfolio_history_status`.
- Route change-over-time prompts to PI-2.
- Keep raw positions and single-symbol analysis unchanged.
- Update Codex skill template and sync instructions.

### Phase 7: Configured Validation

- Run manual configured capture and comparison.
- Review output for truthfulness, stale data, and false rank movement.
- Add regression tests for any real-use defects found.

## Risks And Guardrails

Risk: false historical movement.

Guardrail: rank and trend language requires two comparable stored snapshots.

Risk: stale or low-quality baseline creates misleading direction.

Guardrail: disclose baseline data quality and cap comparison confidence.

Risk: PnL source mismatch.

Guardrail: compare broker-reported to broker-reported and estimated to estimated.
When sources differ, label the mismatch and avoid strong conclusions.

Risk: user reads rankings as trading instructions.

Guardrail: use evidence and risk-review language only. Keep advisory note in
every history output.

Risk: privacy leakage in local database.

Guardrail: no secrets, credentials, tokens, or raw account identifiers. Keep
database local and out of git.

Risk: comparing different portfolios.

Guardrail: require matching local `portfolio_scope_id` or `account_alias_hash`
and block comparisons across scopes.

Risk: incompatible historical semantics after engine, ranking, confidence, or PI
changes.

Guardrail: persist version metadata and refuse or downgrade comparison
confidence when versions differ.

Risk: partial or corrupted history creates false trend claims.

Guardrail: transaction-wrapped writes, foreign-key enforcement, rollback on
failure, and fail-closed corrupt database handling.

Risk: last-review language is inferred from ordinary captures.

Guardrail: `last_review` comparisons require `snapshot_kind="review"` and must
say unavailable when no review snapshot exists.

Risk: autonomous behavior creeps in.

Guardrail: PI-2 capture is explicit only. No scheduler, daemon, alerting, or
background monitoring.

Risk: agent bypasses engine truth.

Guardrail: MCP tools return engine output. Codex skill must not assert rank
movement unless the tool output contains snapshot evidence.

## Acceptance Criteria

PI-2 is complete only when:

- Snapshots are stored in local SQLite with no secrets or account identifiers.
- Snapshot capture is explicit and user-triggered.
- Local writes are limited to SQLite history; MCP and CLI remain broker-read-only.
- Snapshot writes are transaction-wrapped and cannot leave partial rows visible.
- Corrupt history databases fail closed without silent destructive recreation.
- Snapshots include scope, kind, market-date, coverage, and version metadata.
- Review comparisons require `snapshot_kind="review"`.
- Comparisons are blocked across different portfolio scopes.
- History status can report whether comparisons are possible.
- Previous/yesterday/lookback comparisons use stored snapshots only, and
  "yesterday" means the previous U.S. equities market date.
- Rank movement is unavailable unless both snapshots contain comparable ranking
  rows.
- Rank movement uses named rankings only, never generic risk-rank movement.
- Version mismatches refuse affected rank movement or cap confidence with an
  explicit explanation.
- Missing values are not treated as zero.
- Broker-reported and estimated PnL sources are preserved.
- All comparison output shows latest and baseline timestamps in Israel time.
- Comparison output identifies current and baseline snapshot ids and data
  coverage counts.
- Confidence is conservative and explains limitations.
- No output contains buy/sell/hold/add/trim/stop/action-plan wording.
- Full tests pass before MCP/interaction routing is enabled.
