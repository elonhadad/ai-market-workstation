# Trade Intelligence Core Plan

This document plans the Trade Intelligence Core (TIC) only. It does not
implement runtime behavior. Do not implement and do not commit code from
this plan until it is reviewed.

TIC turns the workstation from a portfolio-triage tool into a serious
trade-research assistant. It does not turn the workstation into a trading
tool. TIC must remain advisory-only and read-only. It must never tell the
user to buy, sell, hold, add, trim, place a stop, place a bracket, or
otherwise execute. It describes setup quality, entry-zone quality,
invalidation, risk/reward, confirmation needed, review priority, and the
exact conditions that would make a setup invalid.

## Goals

TIC should let the workstation answer trade-research questions such as:

- What is the current setup quality on `SYMBOL`?
- Is this a clean breakout setup, a failed breakout, a reclaim attempt, a
  pullback, a range, or no setup?
- How good is the support and resistance in this name? Is it a real level,
  a tested level, or just a single touch?
- Has the breakout/breakdown been validated, or is it still pending
  volume and time confirmation?
- What did premarket and the current session do to this setup?
- Is there a real catalyst, or is the move sector-driven, or is it noise?
- Is volume confirming the move, contradicting it, or absent?
- Where is invalidation? What price would make this setup invalid?
- What entry zone does the structure imply, and how good is that zone?
- What is the risk/reward to the next reasonable target if entry happens
  inside the zone?
- For positions already held, what is the current management read:
  protected, in trouble, pending invalidation, near target, or no signal?
- What confirmation is still needed before this setup can be trusted?
- What is the review priority across watched symbols and held positions?
- What confidence and data-quality caps apply to this read?

The output must be conservative. It ranks evidence and describes
conditions. It does not place actions on a clock the user did not ask for.

## Non-Goals

TIC must not include:

- Order placement, order modification, cancellation, bracket orders,
  trailing stops, OCO, or any execution path.
- Autonomous monitoring, alerting, scheduled refresh jobs, or background
  workers.
- Position sizing recommendations expressed in shares, dollars, or risk
  fraction. (Risk/reward is presented as a ratio and as price levels, not
  as sizing.)
- Direct provider calls outside `DataRouter`.
- New providers in this plan. (Providers may be discussed as future work
  but are not added in TIC phases.)
- Replacing the conservative confidence model. TIC extends it.
- Forecasting, price targets beyond structural levels, or probabilistic
  outcome claims that are not derived from existing memory and confidence.
- Agent-side synthesis as the source of truth. The engine is the source
  of truth; agents only restate.
- A "trading mode" or "live mode". TIC is one read-only research surface.

## Vocabulary And Wording Boundary

TIC must not use, in user-facing output, any of:

- buy, sell, short, cover, hold, add, trim, scale in, scale out, exit,
  enter here, exit here.
- place an order, set a stop, stop loss at, bracket, trail, OCO, target
  price (as an order field), take profit (as an order field), execute,
  fill.
- "you should", "you must", "we recommend", "I recommend", "I would".

TIC must use, where applicable:

- setup quality (label and score).
- entry-zone quality (label, range, and score).
- invalidation (price level and condition).
- risk/reward (ratio plus price evidence).
- confirmation needed (explicit list of conditions).
- review priority (ordering, not action).
- "what would make this setup invalid" (explicit invalidation conditions).
- "this is research context, not an instruction to trade" (advisory
  boundary on every TIC section that names price levels).

The safety layer (`safety.assert_safe_response`,
`safety.validate_advisory_text`) must extend its forbidden-phrase list to
cover the additional execution language above before TIC ships.

## Current State

The workstation currently has:

- single-symbol analysis (`analyze_with_router`) producing a
  `TechnicalSummary`, a multi-timeframe `TechnicalAnalysis`, news,
  sector context, narratives, memory, contradictions, and confidence;
- portfolio analysis (PI-1) producing rankings, attention queues, and
  per-position assessments;
- portfolio history and comparisons (PI-2);
- portfolio trends, recurring risks, weekly summaries, and review queues
  (PI-3);
- a premarket Phase B portfolio session summary with prior-session
  comparison close, premarket price, and weighted covered movement;
- the technical engine modules `indicators.py`, `patterns.py`,
  `levels.py`, `confirmation.py`, `mtf.py`, and `models.py`.

Today the engine answers "what is going on with this symbol", "what's my
biggest risk", and "how is the portfolio premarket". It does not answer
"is this a real setup", "where is the invalidation", "what is the
risk/reward", "what confirmation is still missing", or "is the breakout
real". TIC fills that gap.

## Proposed Architecture

Add a trade-intelligence engine that sits beside the symbol analyzer and
the portfolio analyzer. It calls the existing engine path; it does not
call providers directly.

Planned module layout:

```text
src/ai_market_workstation/trade_intel/
    __init__.py
    setups.py            # setup-type classifier
    levels_quality.py    # support/resistance quality scoring
    breakouts.py         # breakout/breakdown validation
    catalysts.py         # catalyst/news quality scoring
    volume_quality.py    # volume confirmation scoring
    entry_zone.py        # entry-zone construction and scoring
    invalidation.py      # invalidation derivation
    risk_reward.py       # risk/reward computation
    management.py        # held-position management read
    monitoring.py        # exit-condition monitoring (read-only)
    confidence.py        # TIC-level caps and penalties
    models.py            # TIC dataclasses
```

Primary entry points (planned, not fixed):

```text
analyze_trade_intel_with_router(request, router, memory_store=None)
analyze_trade_intel_with_mocks(request)
analyze_trade_intel_with_configured_providers(request, config_path)
```

High-level flow:

```text
TradeIntelRequest
  -> existing analyze_with_router (single source for quote/candles/news/
     position/sector/extended_hours/technical/confidence/explainability)
  -> setup classifier (uses TechnicalAnalysis + extended_hours + sector)
  -> levels-quality scorer (uses LevelMap + candle history)
  -> breakout/breakdown validator
  -> catalyst quality scorer (uses NewsSummary + NarrativeSummary)
  -> volume confirmation scorer (uses IndicatorSet + Candle.volume)
  -> entry-zone builder (uses LevelMap + IndicatorSet)
  -> invalidation builder
  -> risk/reward calculator
  -> held-position management read (uses PortfolioPositionAssessment if
     the symbol is held)
  -> monitoring read (exit-condition status, descriptive only)
  -> TIC-level confidence (extends ConfidenceBreakdown caps)
  -> TradeIntelResult sections
  -> safety.assert_safe_response
  -> format_trade_intel
```

The TIC engine never calls IBKR/Finnhub/Yahoo or any provider adapter.
All data comes from `analyze_with_router` and from
`PortfolioAnalysisResult` when the symbol is held.

## Data Flow

1. Run the existing single-symbol pipeline:

```text
analysis = analyze_with_router(AnalysisRequest(symbol, mode), router,
                               memory_store=shared)
```

2. Run TIC pure functions on `analysis` (no extra provider calls).
3. If the symbol is held, look up the `PortfolioPositionAssessment` from
   the portfolio analyzer; do not re-fetch broker rows.
4. Build the structured `TradeIntelResult`.
5. Run safety validation on every TIC section.
6. Return the structured result and a formatted text view.

Reuse, not duplication. The existing primary candle window reuse
(`perf: reuse primary candle window in symbol analysis`) is a hard
requirement; TIC must not reintroduce duplicate candle calls.

## Proposed Models

Names are planned, not fixed. All dataclasses must be `frozen=True` to
match the codebase pattern.

```python
class SetupKind(str, Enum):
    NONE = "none"
    BREAKOUT_PENDING = "breakout_pending"
    BREAKOUT_CONFIRMED = "breakout_confirmed"
    BREAKOUT_FAILED = "breakout_failed"
    BREAKDOWN_PENDING = "breakdown_pending"
    BREAKDOWN_CONFIRMED = "breakdown_confirmed"
    BREAKDOWN_FAILED = "breakdown_failed"
    RECLAIM_PENDING = "reclaim_pending"
    RECLAIM_CONFIRMED = "reclaim_confirmed"
    PULLBACK_TO_SUPPORT = "pullback_to_support"
    PULLBACK_TO_MA = "pullback_to_ma"
    RANGE_BOUND = "range_bound"
    GAP_FILL_PENDING = "gap_fill_pending"
    GAP_FILL_FAILED = "gap_fill_failed"
    NO_CLEAR_SETUP = "no_clear_setup"
```

```python
class SetupQualityBand(str, Enum):
    UNAVAILABLE = "unavailable"
    LOW = "low"
    MEDIUM = "medium"
    GOOD = "good"
    HIGH = "high"
```

```python
@dataclass(frozen=True)
class LevelQuality:
    price: float
    side: str                    # "support" | "resistance"
    source: str                  # swing_low/swing_high/repeated_touch/overnight/premarket
    touch_count: int
    age_candles: int             # how long the level has been respected
    rejections: int              # count of rejection events at the level
    breaks: int                  # count of confirmed breaks of the level
    average_reaction_pct: float | None
    score: int                   # 0-100
    quality_band: SetupQualityBand
    evidence: tuple[str, ...]
    limitations: tuple[str, ...]
```

```python
@dataclass(frozen=True)
class BreakoutValidation:
    direction: str               # "up" | "down"
    level: float | None
    closed_through: bool
    held_through_close: bool
    follow_through_candles: int
    follow_through_required: int
    relative_volume: float | None
    relative_volume_required: float
    time_validated: bool
    failed_breakout_signal: bool
    state: str                   # pending | confirmed | failed | unavailable
    evidence: tuple[str, ...]
    limitations: tuple[str, ...]
```

```python
@dataclass(frozen=True)
class CatalystQuality:
    has_strong_company_specific: bool
    sector_driven: bool
    macro_only: bool
    relevance_score: int
    quality_score: int
    age_hours: float | None
    contradicts_price: bool
    score: int
    band: SetupQualityBand
    evidence: tuple[str, ...]
    limitations: tuple[str, ...]
```

```python
@dataclass(frozen=True)
class VolumeConfirmation:
    relative_volume: float | None
    relative_volume_required: float
    direction_aligned: bool
    expansion_state: str         # expanding | contracting | neutral | unavailable
    confirmed: bool
    score: int
    band: SetupQualityBand
    limitations: tuple[str, ...]
```

```python
@dataclass(frozen=True)
class EntryZone:
    low: float | None
    high: float | None
    anchor_level: LevelQuality | None
    rationale: str
    score: int
    band: SetupQualityBand
    limitations: tuple[str, ...]
```

```python
@dataclass(frozen=True)
class Invalidation:
    price: float | None
    distance_pct: float | None
    condition: str               # close_below | close_above | break_with_volume | etc.
    timeframe: str
    derivation: str              # nearest_support | swing_low | atr_buffer | level_break
    limitations: tuple[str, ...]
```

```python
@dataclass(frozen=True)
class RiskReward:
    entry_low: float | None
    entry_high: float | None
    invalidation_price: float | None
    target_price: float | None
    target_source: str           # next_resistance | prior_swing_high | range_top
    risk_pct: float | None
    reward_pct: float | None
    ratio: float | None
    band: SetupQualityBand
    limitations: tuple[str, ...]
```

```python
class ManagementState(str, Enum):
    UNAVAILABLE = "unavailable"
    NOT_HELD = "not_held"
    PROTECTED = "protected"             # in profit, far from invalidation
    AT_RISK = "at_risk"                 # close to invalidation
    PENDING_INVALIDATION = "pending"    # invalidation condition partially met
    INVALIDATED = "invalidated"
    NEAR_TARGET = "near_target"
    NO_SIGNAL = "no_signal"
```

```python
@dataclass(frozen=True)
class ManagementRead:
    state: ManagementState
    held: bool
    average_cost: float | None
    pnl_source: str
    distance_to_invalidation_pct: float | None
    distance_to_target_pct: float | None
    confirmation_outstanding: tuple[str, ...]
    evidence: tuple[str, ...]
    limitations: tuple[str, ...]
```

```python
@dataclass(frozen=True)
class MonitoringRead:
    exit_conditions_met: tuple[str, ...]   # descriptive, not actions
    exit_conditions_pending: tuple[str, ...]
    invalidation_touched: bool
    invalidation_closed_through: bool
    target_touched: bool
    target_closed_through: bool
    limitations: tuple[str, ...]
```

```python
@dataclass(frozen=True)
class TradeIntelConfidence:
    final_score: int
    band: str
    setup: int
    levels: int
    breakout: int
    volume: int
    catalyst: int
    data: int
    caps_applied: tuple[str, ...]
    penalties_applied: tuple[str, ...]
    reason: str
```

```python
class TradeIntelQuestionKind(str, Enum):
    SETUP = "setup"
    BREAKOUT_VALIDATION = "breakout_validation"
    LEVELS_QUALITY = "levels_quality"
    ENTRY_ZONE = "entry_zone"
    RISK_REWARD = "risk_reward"
    INVALIDATION = "invalidation"
    MANAGEMENT_REVIEW = "management_review"
    EXIT_MONITORING = "exit_monitoring"
    CONFIRMATION_NEEDED = "confirmation_needed"
```

```python
@dataclass(frozen=True)
class TradeIntelRequest:
    symbol: str
    question: str = ""
    kind: TradeIntelQuestionKind = TradeIntelQuestionKind.SETUP
    mode: AnalysisMode = AnalysisMode.DEEP
    degraded: bool = False
```

```python
@dataclass(frozen=True)
class TradeIntelResult:
    request: TradeIntelRequest
    analysis: AnalysisResult
    setup_kind: SetupKind
    setup_score: int
    setup_band: SetupQualityBand
    levels_quality: tuple[LevelQuality, ...]
    breakout_validation: BreakoutValidation
    catalyst_quality: CatalystQuality
    volume_confirmation: VolumeConfirmation
    entry_zone: EntryZone
    invalidation: Invalidation
    risk_reward: RiskReward
    management: ManagementRead
    monitoring: MonitoringRead
    confirmation_needed: tuple[str, ...]
    review_priority: int                # 0-100
    confidence: TradeIntelConfidence
    sections: dict[str, str]
    limitations: tuple[str, ...]
    advisory_note: str
```

## Component Design

### Setup Detection

Inputs:

- `TechnicalAnalysis` from existing engine (alignment, reversal signals,
  intraday trend, levels).
- Last 5–10 candles on the primary timeframe.
- Extended-hours context (premarket high/low, overnight gap, abnormal
  move).
- Sector context (so we can flag sector-driven moves).

Output: `SetupKind`, `setup_score` (0–100), `SetupQualityBand`.

Rules (planned):

- A setup is `BREAKOUT_PENDING` when the latest close is at or above the
  observed nearest resistance, the previous candle was below it, and
  volume is not yet confirmed.
- It becomes `BREAKOUT_CONFIRMED` only when there is at least one
  follow-through candle holding above the broken level with relative
  volume above the configurable threshold and no failed-breakout pattern.
- It becomes `BREAKOUT_FAILED` when a `failed_breakout` pattern is
  reported by `detect_patterns` or when the breakout candle was rejected
  back below the level on the next confirmed close.
- Mirror logic for breakdown and reclaim.
- `PULLBACK_TO_SUPPORT` requires an existing higher-timeframe uptrend
  (alignment ≥ "mixed" with higher TF up), price within an ATR buffer of
  observed nearest support, and no breakdown pattern in the last N
  candles.
- `RANGE_BOUND` requires a level pair with at least 3 touches each, no
  break, and lower volatility state.
- `NO_CLEAR_SETUP` is the default. It is not a failure; it is a real
  read.

`setup_score` is a transparent weighted sum of:

- alignment alignment-status (0–25)
- pattern strength weighted by category (0–25)
- level quality of the anchor level (0–25)
- volume agreement (0–15)
- catalyst/sector consistency (0–10)

Score → band: `<25 LOW`, `25–49 MEDIUM`, `50–74 GOOD`, `≥75 HIGH`.

### Pattern Detection

Reuse `detect_patterns(candles, timeframe)` from
`technical/patterns.py`. TIC must not reimplement candle pattern
detection. TIC adds:

- a per-pattern *contextual* weight (e.g., a hammer at observed support
  with bullish higher TF is weighted more than a hammer mid-range);
- explicit invalidation strings per pattern (e.g., "close back below
  hammer low invalidates the reversal read");
- aggregation across timeframes via the existing `MTF` analysis.

No new pattern class is added in TIC.

### Support/Resistance Quality

Reuse `compute_levels(...)` and `LevelMap` from `technical/levels.py`.
Add `LevelQuality` per level by walking history candles and counting:

- touch_count (already available);
- rejection events (a candle that traded into the level and closed back
  away from it);
- break events (a candle that closed through the level by more than an
  ATR fraction);
- average reaction percentage on touches;
- age in candles since the level first formed.

Score (0–100) is a transparent weighted sum:

- touch_count (capped at 6) → 30
- rejections (capped at 4) → 30
- inverse breaks (penalty per break) → 20
- average reaction strength → 10
- age (higher is better, capped) → 10

Band thresholds match `SetupQualityBand`.

A level with one touch and no reaction history is explicitly `LOW`. A
level the engine *invented* (e.g., default fallback) is `UNAVAILABLE` and
must surface as a limitation. The fail-closed behavior added by
`fix: fail closed on missing technical levels` is preserved.

### Breakout/Breakdown Validation

Inputs: nearest level (from `LevelMap`), recent candles, ATR, relative
volume.

Validation rules (planned):

- `closed_through` requires a candle close beyond the level by at least
  `0.25 * ATR(14)` (configurable).
- `held_through_close` requires the next candle to not close back inside
  the level.
- `follow_through_candles` ≥ 2 by default for confirmation.
- `relative_volume` ≥ 1.5 (configurable) for confirmation.
- A `failed_breakout` or `failed_breakdown` pattern from
  `detect_patterns` overrides confirmation and forces the failed state.
- If volume is unavailable, the state is `pending` and the limitation
  "volume confirmation unavailable" is recorded. Confirmation cannot be
  asserted on unavailable volume.

### Premarket / Session Context

Reuse premarket Phase B fields directly:

- `prior_session_comparison_close`,
- `premarket_price` and `premarket_price_timestamp`,
- `premarket_change_pct`,
- `premarket_detected`, `after_hours_detected`, `regular_detected`,
- `overnight_support`, `overnight_resistance`,
- `abnormal_move`.

TIC adds:

- a "session context" flag on each setup describing how premarket and
  the overnight gap interact with the setup (e.g., a breakout that gapped
  through the level vs. a breakout that traded through);
- guardrails that reduce setup confidence when an abnormal premarket
  move overlaps the breakout level (gap-driven breakouts are weaker than
  intraday-traded breakouts).

No new premarket field is added by TIC.

### Catalyst / News Quality

Reuse `NewsSummary` and `NarrativeSummary`. Add `CatalystQuality`:

- `has_strong_company_specific` from `news_summary`.
- `sector_driven` when sector_specific dominates and no strong
  company-specific item.
- `macro_only` when generic dominates and average relevance is low.
- `age_hours` from the latest item timestamp.
- `contradicts_price` when an existing `Contradiction` of kind
  `bearish_price_neutral_news` or similar is reported.

Score is a transparent sum of relevance, quality, recency, and
non-contradiction. Macro-only or sector-only catalysts cap the catalyst
band at MEDIUM.

### Volume Confirmation

Reuse `IndicatorSet.relative_volume` and `IndicatorSet.volatility_state`.
Add `VolumeConfirmation`:

- `direction_aligned` when relative volume rises on candles in the
  direction of the setup.
- `confirmed` requires both `relative_volume ≥ threshold` and
  `direction_aligned`.
- If `data_status.volume_reliable` is False or candle volume is missing,
  `confirmed` is False and a limitation is recorded.

### Invalidation Levels

Invalidation is always a price level *and* a condition, never a price
alone. Derivation:

- For `BREAKOUT_*`, invalidation is "close back below the broken level"
  with a small ATR buffer.
- For `BREAKDOWN_*`, invalidation is "close back above the broken level".
- For `PULLBACK_TO_SUPPORT`, invalidation is "close below the anchor
  support by ≥ 0.25 * ATR(14)".
- For `RECLAIM_*`, invalidation is "close back below the reclaim level".
- For `RANGE_BOUND`, invalidation is "close outside the range by
  ≥ 0.25 * ATR(14)".

If the anchor level is `UNAVAILABLE`, invalidation is `unavailable` and
the section says so explicitly.

### Entry-Zone Reasoning

Entry zone is a *price band* with a rationale, not an order. Derivation:

- For breakout setups, the zone is from the broken level to
  `level + 0.5 * ATR`. If price is already above the upper bound, the
  zone is "above the previous high with confirmation"; the zone band
  becomes LOW because chasing is penalized.
- For pullback setups, the zone is the anchor level ± 0.25 * ATR.
- For range-bound setups, two zones are reported: one near the floor and
  one near the ceiling, each with its own band.
- For reclaim setups, the zone is "above the reclaim level on a held
  close".

Entry-zone score reflects:

- distance from current price (closer to the zone is better);
- level quality of the anchor;
- alignment between higher and lower timeframes;
- catalyst/volume support.

### Risk/Reward Estimation

Compute as price-level math:

```text
risk_pct  = (entry_mid - invalidation_price) / entry_mid
reward_pct = (target_price - entry_mid) / entry_mid
ratio = abs(reward_pct / risk_pct)   # only when both are available
```

Targets:

- Breakouts: next nearest resistance above the broken level. If none,
  target is `unavailable` and the section says so.
- Breakdowns: next nearest support below the broken level. If none,
  target is `unavailable`.
- Pullbacks: prior swing high.
- Range setups: opposite end of the range.

A ratio is only reported when both `risk_pct` and `reward_pct` come from
available levels. If either is missing, the section says
`risk/reward unavailable` and explains why.

`RiskReward.band`:

- LOW for ratio < 1.0
- MEDIUM for 1.0 ≤ ratio < 1.8
- GOOD for 1.8 ≤ ratio < 2.5
- HIGH for ratio ≥ 2.5

Wording: "implied risk/reward to the next observed resistance is
~`X.X`:1" — never "expected".

### Position-Management Review

Only runs when the symbol is held. Inputs:

- `PortfolioPositionAssessment` (broker-reported PnL, average cost,
  distance to support);
- TIC `Invalidation`, `RiskReward`, and `MonitoringRead`.

Output: `ManagementRead.state` from a deterministic table:

- PROTECTED: positive broker PnL, latest close > average cost, distance
  to invalidation > 1.5 * ATR.
- AT_RISK: latest close within 0.5 * ATR of invalidation, or PnL turning
  negative for the first time inside the trend.
- PENDING_INVALIDATION: invalidation touched intrabar but not closed
  through.
- INVALIDATED: invalidation closed through.
- NEAR_TARGET: latest close within 0.5 * ATR of target.
- NO_SIGNAL: position exists but no anchor level / setup is available.

The management section never says "trim", "exit", "scale out", "stop
out", or "take profit". It says "the management read is X because Y" and
states what would change the state.

### Exit-Condition Monitoring

Descriptive only. Reports which exit *conditions* are met or pending,
based on intrabar/closed-through monitoring of invalidation and target.
It does not say "exit". It is a status board.

### Confidence And Data-Quality Caps

Extend the existing `ConfidenceBreakdown` with TIC-level caps. New caps
(planned values, conservative on purpose):

- no usable anchor level: cap at 50.
- breakout_validation pending without volume: cap at 60.
- catalyst macro_only or contradictory to price: cap at 65.
- abnormal premarket move overlapping the anchor level: cap at 65.
- delayed price during active session: cap at 70 (already exists in the
  existing model; TIC reuses it).
- fallback candles for the primary timeframe: cap at 65.
- held position with PnL source unavailable: cap management read at 65,
  do not cap the underlying setup.
- weekend/closed market on time-sensitive setups (breakout pending,
  breakdown pending): cap at 60 with a "review next session" note.

Penalties:

- partial level evidence (single touch): −10 on level score.
- single-timeframe alignment only: −5 on setup score.
- gap-driven breakout: −10 on setup score.
- weak catalyst on a momentum setup: −5 on setup score.

Caps and penalties must be transparent in the output (`caps_applied`,
`penalties_applied`).

### Review Priority

A 0–100 score, used to order TIC results across symbols (single-symbol
TIC always reports its own priority; portfolio-level TIC orders held and
watched names by it). It is a weighted sum of:

- setup quality
- proximity to invalidation (closer to invalidation increases priority
  for held names; closer to entry zone increases priority for watched
  names)
- catalyst freshness
- breakout validation pending state
- data-quality penalties (lower data quality reduces priority)

Review priority is not action priority. Wording must be "review first",
"review soon", "monitor", "no review needed now".

### Strict No-Order / No-Execution Boundary

Reinforced through three layers:

1. The forbidden-phrase list in `safety.py` is extended (see "Vocabulary
   And Wording Boundary").
2. Every TIC section that names a price runs through
   `assert_safe_response`, identical to existing PI-1 and analysis flows.
3. Formatter unit tests assert specific banned strings (e.g., "place a
   stop", "stop loss at", "take profit at", "buy here", "sell here") do
   not appear in any setup, even on synthetic worst-case fixtures.

There is no order tool, no order MCP method, and no order CLI command.
TIC must never emit JSON that resembles an order ticket.

## Output Shape

`format_trade_intel(result)` produces sections similar to existing
analysis output:

```text
Setup
Setup quality
Levels quality
Breakout/breakdown validation
Premarket / session context
Catalyst / news quality
Volume confirmation
Entry zone
Invalidation
Risk / reward
Management read         (only when held)
Exit-condition monitor  (only when held)
Confirmation needed
Review priority
Confidence
Limitations
Advisory note
```

Each numeric price is paired with a derivation source. The "Advisory
note" is required:

> This is research context, not an instruction to trade.

## Reuse From PI-1, PI-2, PI-3, And Premarket Phase B

TIC must reuse the following without duplication. If a TIC component
needs something the existing engine already produces, it must consume the
existing structure rather than re-derive it.

From the analysis engine:

- `analyze_with_router` (entry point).
- `TechnicalSummary`, `TechnicalAnalysis`, `IndicatorSet`, `LevelMap`,
  `PatternSignal`, `TimeframeAlignment`, `ConfirmationQuality`.
- `compute_levels`, `compute_indicators`, `detect_patterns`,
  `compute_confirmation`, `analyze_multi_timeframe`.
- `NewsSummary`, `NarrativeSummary`, `MemorySummary`,
  `ExtendedHoursSummary`, `SectorContext`, `Contradiction`.
- `ConfidenceBreakdown` (TIC adds caps; it does not replace the model).

From PI-1:

- `PortfolioPositionAssessment` for held-name management reads (no
  re-fetch of broker rows).
- `PortfolioRankings` ordering rules as a precedent for TIC review
  priority — same no-action wording rules apply.
- The advisory wording table from PI-1 (extend it; do not replace).

From PI-2:

- Stored portfolio snapshots and comparisons. TIC's "what changed for
  this setup since last review" pulls from comparison results when
  available; if not, it states "no stored comparison available".

From PI-3:

- `PortfolioReviewQueueItem`, `PortfolioReviewSignalKind`,
  `PortfolioRecurringRisk`. TIC's review-priority feeds into these
  queues so trade-research priorities are visible from PI-3 reviews.
- Compatibility validation rules (`PortfolioPI3CompatibilityValidation`)
  for stored comparisons. TIC must not bypass compatibility caps.

From premarket Phase B:

- `prior_session_comparison_close`, `premarket_price`,
  `premarket_change_pct`, `overnight_support`, `overnight_resistance`,
  `abnormal_move`.
- The baseline contract: do not promise a literal raw final RTH trade.
  TIC carries the same provenance and uncertainty wording.

From routing/safety/freshness:

- `DataRouter` only. No provider adapters in TIC.
- `safety.assert_safe_response` and `safety.validate_advisory_text`,
  with an extended forbidden-phrase list.
- `apply_age_aware_freshness` for any timestamp-driven flag.

From the latency audit:

- The "primary candle window reuse" pattern. TIC must not duplicate the
  5-min/1-day candle call. TIC must not reintroduce a sector context
  rebuild per held symbol; if portfolio-level TIC iterates across held
  names, it must use the proposed per-action `CachingDataRouter`
  decorator from `docs/PROVIDER_LATENCY_AUDIT.md` as a prerequisite.

## Phases

### Phase 0: Plan And Vocabulary

- Review and approve this document.
- Update `safety.py` forbidden-phrase list (planned only; the actual
  edit lands in Phase 1).
- Lock the `SetupKind`, `SetupQualityBand`, and `ManagementState`
  enumerations.

### Phase 1: Models, Pure Components, Wording Boundary

- Add the new dataclasses and enums in `trade_intel/models.py`.
- Land the extended forbidden-phrase list in `safety.py` and unit-test
  it before any TIC engine code is added.
- Add pure scoring helpers (level quality, volume quality, catalyst
  quality, risk/reward math) with no provider access.
- Unit-test all pure helpers.
- No CLI, MCP, or interaction changes yet.

### Phase 2: Setup Classifier And Breakout Validator

- Add `setups.py` and `breakouts.py`.
- Consume `TechnicalAnalysis`, `LevelMap`, `IndicatorSet`,
  `ExtendedHoursSummary` only.
- Unit-test against deterministic candle fixtures (extend
  `tests/fixtures` with breakout/failed-breakout/range/pullback
  fixtures).

### Phase 3: Entry Zone, Invalidation, Risk/Reward

- Add `entry_zone.py`, `invalidation.py`, `risk_reward.py`.
- Unit-test boundary cases (no anchor level, no target, gap-driven
  breakout, missing ATR).

### Phase 4: Catalyst, Volume, Confidence Caps

- Add `catalysts.py`, `volume_quality.py`, `confidence.py` (TIC-level
  caps).
- Wire TIC confidence caps into the existing `ConfidenceBreakdown`
  output.

### Phase 5: TIC Engine And Formatter

- Add `analyze_trade_intel_with_router` and the `TradeIntelResult`
  builder.
- Add `format_trade_intel`.
- Add safety validation on every TIC section.
- Unit-test full pipeline against mocks.

### Phase 6: Held-Position Management Read And Monitoring

- Add `management.py` and `monitoring.py`.
- Wire `PortfolioPositionAssessment` consumption.
- Add tests for held vs. not-held flows and for INVALIDATED /
  PENDING_INVALIDATION transitions.

### Phase 7: Interaction Routing And MCP

- Add `InteractionIntent.TRADE_INTEL` (or extend `ANALYSIS` with a kind
  flag — to be decided in Phase 0 review).
- Route trade-research prompts to TIC.
- Add an MCP tool `trade_intel(symbol, question?)` that calls the
  existing ask flow only.
- Add interaction and MCP tests.

### Phase 8: Portfolio-Level Review Priority

- Add a TIC-level priority list across held positions, surfaced through
  PI-3 review queues.
- Requires the optional `CachingDataRouter` from the latency audit so
  per-symbol TIC analysis does not re-fan out provider calls.

### Phase 9: Real-Use Validation

- Run mock tests.
- Run configured CLI checks against IBKR/Yahoo/Finnhub.
- Validate weekend/closed-market wording.
- Validate degraded-mode wording.
- Validate held vs. watched flows.
- Validate that no TIC output contains forbidden execution language.

## Tests

Tests must be deterministic and mostly mock-based, mirroring PI-1.

### Setup Classifier Tests

- `test_no_clear_setup_default`
- `test_breakout_pending_when_close_through_level_no_volume`
- `test_breakout_confirmed_with_follow_through_and_volume`
- `test_breakout_failed_after_failed_breakout_pattern`
- `test_breakdown_pending_and_confirmed_mirror_breakout`
- `test_reclaim_pending_and_confirmed`
- `test_pullback_to_support_requires_higher_tf_uptrend`
- `test_range_bound_requires_paired_levels`
- `test_gap_driven_breakout_capped_to_lower_band`
- `test_setup_unavailable_when_levels_unavailable`

### Pattern Reuse Tests

- `test_pattern_signals_consumed_not_reimplemented`
- `test_contextual_weight_increases_with_level_quality`
- `test_invalidation_string_attached_to_each_pattern`

### Levels-Quality Tests

- `test_level_quality_high_with_multiple_touches_and_rejections`
- `test_level_quality_low_with_single_touch`
- `test_level_quality_unavailable_when_compute_levels_returns_empty`
- `test_level_break_count_penalizes_score`
- `test_level_age_increases_score_up_to_cap`

### Breakout/Breakdown Validation Tests

- `test_breakout_pending_without_volume`
- `test_breakout_confirmed_with_volume_and_follow_through`
- `test_breakout_failed_with_pattern_signal`
- `test_breakout_validation_unavailable_without_volume_data`
- `test_breakdown_validation_mirror_cases`

### Premarket/Session Context Tests

- `test_session_context_marks_gap_driven_breakouts`
- `test_abnormal_premarket_caps_setup_band`
- `test_no_premarket_data_does_not_invent_session_context`

### Catalyst/News Tests

- `test_strong_company_specific_catalyst`
- `test_sector_driven_caps_band_to_medium`
- `test_macro_only_caps_band_to_medium`
- `test_contradicts_price_reduces_score`
- `test_news_unavailable_yields_unavailable_band`

### Volume Confirmation Tests

- `test_volume_confirmed_with_relative_volume_and_alignment`
- `test_volume_unconfirmed_without_alignment`
- `test_volume_unavailable_when_volume_not_reliable`

### Entry Zone Tests

- `test_entry_zone_for_breakout_setup`
- `test_entry_zone_for_pullback_setup`
- `test_entry_zone_for_range_setup_returns_two_zones`
- `test_chasing_above_zone_lowers_band`
- `test_entry_zone_unavailable_when_anchor_unavailable`

### Invalidation Tests

- `test_invalidation_breakout_close_back_below_level`
- `test_invalidation_pullback_close_below_support_with_atr_buffer`
- `test_invalidation_unavailable_when_anchor_missing`
- `test_invalidation_describes_condition_not_only_price`

### Risk/Reward Tests

- `test_ratio_computed_when_both_sides_available`
- `test_ratio_unavailable_when_target_missing`
- `test_ratio_unavailable_when_invalidation_missing`
- `test_ratio_band_thresholds`
- `test_no_recommendation_language_in_risk_reward_text`

### Management Read Tests (Held)

- `test_protected_state_with_positive_pnl_far_from_invalidation`
- `test_at_risk_state_within_atr_of_invalidation`
- `test_pending_invalidation_when_intrabar_touched_not_closed`
- `test_invalidated_when_closed_through`
- `test_near_target_when_within_atr_of_target`
- `test_no_signal_when_no_anchor_level`
- `test_management_read_only_for_held_positions`
- `test_management_read_uses_existing_position_assessment`

### Monitoring Tests

- `test_monitoring_lists_pending_and_met_conditions`
- `test_monitoring_does_not_use_action_language`

### Confidence Cap Tests

- `test_no_anchor_level_caps_confidence_at_50`
- `test_pending_breakout_without_volume_caps_at_60`
- `test_macro_only_catalyst_caps_at_65`
- `test_abnormal_premarket_overlap_caps_at_65`
- `test_fallback_primary_timeframe_caps_at_65`
- `test_caps_visible_in_caps_applied_field`

### Review Priority Tests

- `test_priority_higher_when_held_close_to_invalidation`
- `test_priority_higher_when_watched_close_to_entry_zone`
- `test_priority_lower_with_data_quality_penalty`
- `test_priority_wording_is_review_not_action`

### Safety Wording Tests

- `test_no_buy_sell_hold_add_trim_in_any_section`
- `test_no_stop_loss_at_or_target_at_in_any_section`
- `test_no_place_an_order_or_set_a_stop_in_any_section`
- `test_advisory_note_present_when_prices_named`
- `test_extended_forbidden_phrases_blocked_by_safety`

### Engine Pipeline Tests

- `test_analyze_trade_intel_with_mocks_held_symbol`
- `test_analyze_trade_intel_with_mocks_watched_symbol`
- `test_analyze_trade_intel_handles_no_data_symbol`
- `test_analyze_trade_intel_does_not_call_providers_directly`
- `test_analyze_trade_intel_reuses_primary_candle_window`

### Interaction And MCP Tests

- `test_setup_question_routes_to_tic`
- `test_held_management_question_routes_to_tic`
- `test_buy_sell_question_does_not_route_to_tic`
- `test_mcp_trade_intel_tool_calls_ask_flow_only`
- `test_mcp_trade_intel_rejects_oversized_input`

### Formatter Tests

- `test_required_sections_present`
- `test_levels_named_with_derivation_source`
- `test_unavailable_fields_render_as_unavailable`
- `test_advisory_note_appears_in_every_priced_section`
- `test_full_format_passes_safety_validation`

## Model And Data Requirements

TIC's required inputs are all already produced by the existing engine.
Hard prerequisites:

- `TechnicalAnalysis.levels.nearest_support`,
  `TechnicalAnalysis.levels.nearest_resistance`,
  `TechnicalAnalysis.alignment`, `TechnicalAnalysis.reversal_signals`.
- `IndicatorSet.atr_14`, `IndicatorSet.relative_volume`,
  `IndicatorSet.volatility_state`.
- `Candle.volume` reliability via `data_status.volume_reliable`.
- `ExtendedHoursSummary.premarket_*`, `overnight_support`,
  `overnight_resistance`, `abnormal_move`.
- `NewsSummary.has_strong_company_catalyst`, `average_relevance`,
  `average_quality`, `generic_count`, `low_quality_count`, items'
  `published_at`.
- `Contradiction` items.
- `PortfolioPositionAssessment` (only for held names).

If any of these are unavailable, TIC fails closed on the affected
component, exactly like `fix: fail closed on missing technical levels`
fails closed on missing levels. There is no "default setup".

Optional inputs (improve quality but not required):

- `MemorySummary.outcomes` (used to weight the risk/reward band when a
  comparable historical context exists).
- `NarrativeSummary` primary signal (used to weight the catalyst band).

No new provider is added in TIC. Future work *may* add an earnings
calendar or filings feed to improve catalyst detection; that is out of
scope here.

## Top Blockers Before TIC Can Be Trusted

These must be resolved before TIC ships, in this order:

1. **Wording boundary in `safety.py`.** The current forbidden-phrase
   list focuses on order verbs (`buy now`, `sell now`, `place an
   order`, `stop loss at`). TIC requires the list to also block
   `take profit`, `bracket`, `trail`, `OCO`, `target price`, `enter the
   trade`, `exit the trade`, `add to`, `trim`, `scale in`, `scale out`,
   and "you should". Without this, the safety layer can pass output
   that reads like an order ticket.

2. **Volume reliability across providers.** TIC's breakout validation
   leans on `data_status.volume_reliable`. The Yahoo fallback path
   currently treats fallback quotes as `volume_reliable=False`. TIC must
   never assert "breakout confirmed by volume" on fallback data. Tests
   need to enforce this and the Yahoo provider's volume semantics need
   to be documented before TIC can trust the field.

3. **Level quality data.** `compute_levels` already detects swing,
   repeated-touch, overnight, and premarket levels. It does not today
   record rejection counts, break counts, or average reaction strength.
   TIC needs that signal to score level quality. Either the level
   detector exposes these fields (preferred, low-risk because it is
   purely additive) or TIC re-walks history candles to compute them.
   The plan above assumes TIC re-walks candles on the existing primary
   timeframe; the candle reuse pattern already prevents this from
   triggering an extra fetch.

4. **Failed-breakout pattern coverage.** TIC's breakout-failed state
   depends on `detect_patterns` returning a `failed_breakout`
   signal at the right moment. The current detector requires a 10+
   candle history establishing the level. On low-history symbols (new
   listings, extended-hours-only history, degraded mode) TIC will
   default to "pending" and must say so. Tests must pin this so the
   absence of a pattern signal is not silently treated as confirmation.

5. **Premarket overlap with breakout level.** Phase B made
   `prior_session_comparison_close` honest about not being a literal
   final RTH trade. TIC's gap-driven breakout cap depends on this
   value. If the comparison close is unavailable, the gap-driven flag
   must be unavailable, not False. This must be implemented before TIC
   relies on the cap.

6. **Sector-context recompute cost.** The latency audit shows sector
   context is rebuilt per held symbol in portfolio flows, leading to
   3× duplicate primary-candle calls per peer/sector member that
   overlaps the held set. Single-symbol TIC is fine today, but
   portfolio-level TIC review (Phase 8) will multiply the cost.
   The optional per-action `CachingDataRouter` from
   `docs/PROVIDER_LATENCY_AUDIT.md` is a prerequisite for Phase 8.

7. **Held vs. watched routing.** TIC's management read only runs for
   held symbols. The interaction layer must distinguish "research a
   setup on `INTC`" (watched flow) from "what is my management read on
   my INTC position" (held flow). Today the interaction layer routes by
   intent and symbol; it does not have an explicit held vs. watched
   axis. This must be added in Phase 7.

8. **Truthfulness on stored snapshots for "what changed for this
   setup".** PI-2 comparisons and PI-3 trends operate on stored
   snapshots. TIC's "what changed since last review for this setup"
   must consume those structures and must not invent comparisons when
   no compatible baseline exists. Compatibility validation
   (`PortfolioPI3CompatibilityValidation`) gates this.

9. **Confidence ceiling on "high quality" setups.** The existing
   `confidence_band` tops out at "High confidence" for scores ≥ 80. TIC
   adds caps but does not raise the ceiling. Reviewers must confirm
   that even a textbook setup with strong catalyst, level quality,
   volume, and alignment cannot score above the existing ceiling
   without explicit reason. The default behavior is to keep the ceiling
   exactly where it is.

10. **Wording review for every `SetupKind` and every
    `ManagementState`.** Each state needs an approved set of phrases
    that does not slip into action language. The full table must be
    reviewed by a non-implementer before Phase 5 ends.

## Acceptance Criteria

TIC is ready only when:

- The wording boundary is enforced in `safety.py` and proven by tests.
- All TIC components fail closed on missing required inputs, mirroring
  `fix: fail closed on missing technical levels`.
- Setup classification is deterministic and tested across every
  `SetupKind`.
- Level quality, breakout validation, catalyst quality, volume
  confirmation, entry zone, invalidation, and risk/reward each have
  their own dataclass with `evidence` and `limitations`.
- Risk/reward is reported as a ratio plus levels, never as sizing.
- Management read runs only for held names and consumes
  `PortfolioPositionAssessment` (no broker re-fetch).
- Monitoring is descriptive only, never prescriptive.
- TIC confidence caps and penalties are visible in the output.
- Review priority is reported as review priority, not action priority.
- TIC reuses existing engine, PI-1, PI-2, PI-3, and premarket Phase B
  structures rather than re-deriving them.
- TIC does not add a new provider call path and does not reintroduce
  duplicate candle fetches.
- Output passes `safety.assert_safe_response` and the extended
  forbidden-phrase tests on synthetic worst-case fixtures.
- Interaction and MCP routes for trade-research prompts exist and are
  tested; "buy/sell" prompts do not route to TIC.
- Full unit suite passes.
- A non-implementer wording review has signed off on every section's
  language.
