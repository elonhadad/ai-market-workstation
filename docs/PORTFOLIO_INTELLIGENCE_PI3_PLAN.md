# Portfolio Intelligence PI-3 Plan

This document plans PI-3 only. It does not implement runtime behavior.

PI-3 builds on PI-1 current-state portfolio intelligence and PI-2 stored
portfolio history. PI-1 answers "what matters right now." PI-2 stores explicit
snapshots and compares comparable snapshots. PI-3 should turn those stored
snapshots into conservative longer-horizon portfolio review intelligence:
recurring risks, trend detection, weekly summaries, improvement and
deterioration explanations, health scoring, and review assistant workflows.

The engine remains the source of truth. PI-3 must not let Codex, MCP wrappers,
CLI wrappers, or natural-language orchestration invent portfolio trends outside
the tested engine boundary.

## Goals

PI-3 should let the workstation answer questions such as:

- What risks keep recurring in my portfolio?
- Which holdings have been deteriorating across snapshots?
- Which holdings have improved across the last week?
- Is my portfolio health improving, weakening, mixed, or unchanged?
- Summarize my portfolio week.
- What should I review first?
- Why did this position deteriorate?
- Why did this position improve?
- Which risks were already present in prior reviews?
- Has my attention-first risk been persistent or temporary?
- Which holdings are repeatedly close to support?
- Which positions are improving but still data-limited?

The output must be useful for review, but conservative. It should identify
evidence, patterns, recurrence, and uncertainty. It must not produce executable
trading instructions or action plans.

## Non-Goals

PI-3 must not include:

- Code implementation in this planning document.
- New market data providers.
- Direct provider calls outside `DataRouter`.
- Trading, order, allocation, rebalancing, stop-loss, or execution logic.
- Portfolio optimization.
- Autonomous monitoring, alerts, daemons, or scheduled refreshes.
- Implicit snapshot capture during ordinary questions.
- Agent-side trend inference as the source of truth.
- Forecasting future price or portfolio performance from historical snapshots.
- A new confidence philosophy separate from the existing conservative model.
- TA-2 or advanced technical pattern intelligence beyond fields already stored
  by PI-1 and PI-2.
- Cloud storage or external services.

## Current State

PI-1 can rank the current portfolio using the live configured provider path:

- attention-first risk
- biggest damage
- closest to support
- weakest technical
- strongest technical
- largest exposure
- carrying positive contributor

PI-2 can explicitly capture local SQLite snapshots and compare stored snapshots
when a comparable baseline exists. It can answer previous-snapshot and
yesterday-style questions without inferring history from current market data.

PI-2 deliberately keeps change claims narrow:

- rank movement only from named stored rank rows
- improvement and deterioration only from comparable stored metrics
- missing values do not become zero
- stale, fallback, or incompatible data lowers confidence
- no baseline means no comparison

PI-3 should preserve those constraints while adding multi-snapshot reasoning.
The main gap is not storage. The main gap is deterministic interpretation across
several snapshots and across review periods.

## Proposed Architecture

Add a PI-3 portfolio intelligence layer above PI-2 history comparison and below
CLI/MCP/interaction formatting.

Planned engine responsibilities:

- load stored snapshots through the PI-2 history repository
- select an explicit comparison or trend window
- check portfolio scope, schema, engine, ranking, confidence, and PI version
  compatibility
- normalize snapshot spacing, market dates, duplicate captures, and data
  coverage
- compute recurring-risk signals
- compute per-symbol and portfolio-level trends
- compute portfolio health scores and health-score deltas
- explain deterioration and improvement from comparable evidence
- generate weekly portfolio summaries
- generate review assistant queues and review questions
- compute conservative confidence and limitations
- return structured output for a formatter

PI-3 must not call IBKR, Finnhub, Yahoo, caches, or provider adapters directly.
It must read only from stored PI-2 snapshots unless a future workflow explicitly
runs a PI-1 current-state analysis or PI-2 capture through existing engine entry
points.

High-level flow:

```text
PI-3 question
  -> interaction / CLI / MCP route
  -> PortfolioTrendRequest or PortfolioReviewRequest
  -> PortfolioHistoryStore
  -> load scoped snapshots for requested window
  -> compatibility and coverage checks
  -> PortfolioTrendEngine
  -> PortfolioHealthScorer
  -> PortfolioReviewAssistant
  -> structured PI-3 result
  -> formatter
  -> safety validation
```

Possible modules for implementation planning:

- `portfolio_trends.py` for recurring-risk and trend calculations.
- `portfolio_health.py` for health scoring.
- `portfolio_review.py` for weekly summaries and review assistant outputs.
- Existing `portfolio_history.py` can remain the comparison and storage boundary
  if adding new modules creates unnecessary fragmentation.

Module names are planned, not fixed.

## Data Requirements

PI-3 should use normalized fields already planned or stored by PI-2:

- snapshot id
- portfolio scope id
- snapshot kind
- captured timestamp in UTC
- captured timestamp rendered in Israel time
- U.S. market date in ET
- market session
- source and provider freshness
- position count
- total market value
- total broker-reported PnL
- total estimated PnL
- PnL source coverage
- data coverage
- portfolio confidence
- confidence band
- snapshot schema version
- engine version
- ranking method and ranking version
- confidence model version
- PI version
- per-position quantity
- per-position market value
- per-position PnL and PnL percentage
- PnL source
- support distance
- support level
- latest price at capture
- technical score
- technical trend
- attention score
- data-quality score
- health-score inputs
- freshness, data-quality flags, and limitations
- named ranking rows

PI-3 should not require raw provider payloads. If a field was not stored in a
snapshot, PI-3 may report the field as unavailable, but it must not recompute it
from live providers.

## Materiality And Noise Controls

PI-3 must use deterministic materiality gates before it reports improvement,
deterioration, recurrence, persistence, stronger health, or weaker health. These
controls are part of the truthfulness model, not presentation preferences.

Materiality controls should be versioned, for example
`portfolio_materiality_v1`. The formatter must use the raw stored values for
classification before applying display rounding.

### Materiality Thresholds

Default PI-3 materiality thresholds:

Score thresholds assume normalized 0-100 stored scores. If a stored score uses a
different scale, PI-3 must normalize it to 0-100 before applying these
thresholds or mark the comparison unavailable.

| Field | Material movement threshold |
| --- | --- |
| Position PnL percentage | Absolute change of at least 2.0 percentage points. |
| Position PnL dollars | Absolute change of at least the greater of 1.0% of position market value or 0.25% of total portfolio market value, when those denominators are available. |
| Portfolio PnL | Absolute change of at least 0.5% of total portfolio market value. |
| Position exposure weight | Absolute change of at least 2.5 percentage points of portfolio weight. |
| Concentration risk | Position weight at least the greater of 25% or 1.5 times equal-weight exposure for the held-position count. |
| Support distance | Absolute change of at least 2.0 percentage points, or crossing a severity band. Support-pressure bands are high pressure at 0-3%, moderate pressure above 3% through 7%, and not near support above 7%. |
| Technical score | Absolute change of at least 5 points on the stored technical score scale, or crossing a versioned technical band by at least 3 points. |
| Attention score | Absolute change of at least 5 points on the stored attention score scale. |
| Confidence score | Absolute change of at least 5 points, or a confidence-band change with at least 3 points of movement. |
| Data-quality score | Absolute change of at least 5 points, or a freshness/source/coverage change that affects a top-ranked or top-exposure item. |
| Health score | Absolute change of at least 5 points and the health-score hysteresis rules below. |
| Named rank | Rank movement of at least 2 positions, or movement into or out of `#1` or top-3, and the ranking score margin between affected symbols is at least 5 points. Ranking scores within 3 points are treated as a tie or rank churn. |
| Coverage | Comparable field coverage changes by at least 10 percentage points, or by at least 2 positions. For portfolios with 5 or fewer positions, a coverage change affecting any top-ranked or top-exposure item is material data-quality movement. |

If the relevant denominator is unavailable, the threshold using that denominator
is unavailable. PI-3 must not substitute zero or silently choose a weaker
threshold.

### Insignificant Vs Meaningful Movement

Movement is `insignificant` when all comparable metric changes are below their
materiality thresholds, when apparent movement comes only from display rounding,
or when rank movement is only rank churn.

Movement is `meaningful_metric_movement` only when at least one comparable
metric crosses its materiality threshold.

Movement is `meaningful_interpretive_movement` only when either:

- at least two independent market, technical, exposure, or risk metrics move
  materially in the same direction, or
- one primary market, technical, exposure, or risk metric moves by at least two
  times its materiality threshold and no other material metric conflicts.

PI-3 may use metric-specific wording for a single material metric, such as
"support distance materially worsened." It must not report broad position
improvement, deterioration, stronger health, weaker health, recurrence, or
persistence from insignificant movement.

### Duplicate Snapshot Exclusion Rules

Trend and recurrence counts must use independent snapshots after duplicate
filtering.

Exact duplicate snapshots are excluded from trend, recurrence, persistence, and
health-movement counts. Exact duplicates have the same portfolio scope, position
set, quantities, comparable stored metrics, named ranking rows, and version
metadata.

Near-duplicate snapshots are excluded from independent counts when they share
the same portfolio scope, U.S. market date, market session, and are captured less
than 60 minutes apart with no material movement in any comparable metric.

For daily and weekly trend windows, PI-3 should use at most one independent
snapshot per market-date and market-session bucket unless the user explicitly
asks for intraday analysis. The canonical representative of a duplicate group is
the latest snapshot in that group, and excluded snapshot ids must be listed in
limitations.

Snapshots captured less than 60 minutes apart with material movement may support
a material delta, but they must not by themselves establish persistence or a
weekly trend.

### No-Material-Change Outcomes

PI-3 must support explicit no-change outcomes:

- `no_material_change`
- `flat`
- `unchanged`
- `rank_churn`
- `no_material_movers`

If no metric crosses materiality thresholds, PI-3 must say no material change
was detected. Weekly summaries must not force "top improvements" or "top
deteriorations" when all changes are insignificant; they should say no material
improvements or deteriorations were found.

Review queues may still show current risks from the latest snapshot, but those
items must be labeled as current-state risks, not as improving, deteriorating,
recurring, or persistent unless the materiality rules pass.

### Health Score Hysteresis

Health score movement must be stable enough to report.

Health direction can be `stronger` or `weaker` only when:

- the raw health-score delta is at least 5 points after duplicate exclusion,
- at least two non-coverage score components have material movement in the same
  direction, or one non-coverage component moves by at least two times its
  materiality threshold,
- no opposing non-coverage component has material movement large enough to make
  the result mixed, and
- the movement is not primarily coverage-driven.

Health band changes require hysteresis. A band change is reportable only when
the latest raw score is at least 3 points beyond the crossed band boundary, or
the new band is maintained for two independent non-duplicate snapshots.

Health scores should be rounded only after direction and band classification.
A 1-point or 2-point displayed change must not become a health movement claim
because of rounding.

If the health score changes by less than 5 points, PI-3 must report health as
`unchanged` or `flat` unless component conflicts require `mixed`.

### Coverage-Driven Vs Market-Driven Movement

PI-3 must separate coverage-driven changes from market-driven or
technical-driven changes.

Movement is coverage-driven when:

- data-quality, confidence, freshness, provider, or coverage components explain
  at least 50% of the absolute health-score delta,
- comparable field coverage changes by a material amount,
- PnL source changes for a top improvement or deterioration candidate, or
- a top-ranked or top-exposure item changes from stale, fallback, estimated, or
  unavailable data to fresher or broker-reported data, or the reverse.

Coverage-driven movement may be useful, but it must not be reported as market
improvement, market deterioration, stronger health, or weaker health unless
independent market, technical, exposure, or risk metrics also pass materiality
thresholds.

Allowed wording:

- "The score changed mainly because data coverage improved."
- "This is coverage-driven, not market-driven."
- "Market movement is not materially confirmed."

Forbidden wording:

- "The portfolio improved" when the only material movement is better data
  coverage.
- "The portfolio weakened" when the only material movement is worse data
  coverage.

### Trend Significance Requirements

PI-3 may report a trend only after duplicate exclusion and materiality checks.

Two independent comparable snapshots can support only material delta language,
not trend language.

Three or more independent comparable snapshots can support trend language only
when:

- the end-to-end movement crosses the relevant materiality threshold,
- at least 60% of intervals have the same direction as the end-to-end movement,
- the median interval direction agrees with the end-to-end movement,
- the trend is not dominated by a single spike that later retraced more than
  50%, and
- data-quality or source changes do not explain the movement better than market,
  technical, exposure, or risk metrics.

If the end-to-end change is material but interval direction is inconsistent,
the label should be `volatile` or `mixed`, not improving or deteriorating.

If the end-to-end change is below materiality thresholds, the label should be
`flat` or `no_material_change`, even when every small interval has the same
sign.

### Recurrence Severity Requirements

Recurring risk requires repeated occurrence and material severity. Repeated
rank labels alone are not enough.

Default severity gates:

- `closest_to_support`: support distance is 7% or less in each counted snapshot.
- high support pressure: support distance is 3% or less.
- `weakest_technical`: technical score is 40 or lower, or a versioned weak band
  is active.
- `biggest_damage` or negative PnL drag: PnL is negative by at least 2.0% of
  position market value, or negative contribution is at least 0.25% of total
  portfolio market value.
- `largest_exposure`: concentration risk threshold is met.
- `attention_first`: attention score is 70 or higher on the normalized 0-100
  scale, and the top score margin is at least 5 points over the next symbol.
- confidence weakness: confidence is in the low band, or confidence declined by
  a material amount while market or technical risk was also material.
- data-quality recurrence: stale, fallback, unavailable, or source-mismatched
  data recurs in a top-ranked or top-exposure item. This must be labeled as data
  quality recurrence, not market recurrence.

Active recurrence requires the material severity gate in at least two
independent snapshots, including the latest comparable snapshot. If the latest
snapshot no longer meets the severity gate, the result is historical recurrence
or resolved/absent, not active recurrence.

Persistence requires at least three independent snapshots across at least two
market dates or materially different market sessions, severity in at least 70%
of counted independent snapshots, and severity still present in the latest
comparable snapshot.

If ranking scores are unavailable, top-rank recurrence cannot be claimed from
rank position alone unless the underlying metric severity gate is available and
passes.

## Recurring Risk Detection

Recurring risk means a symbol or portfolio-level condition appears repeatedly
across comparable stored snapshots. It does not mean the risk will continue.

Minimum rules:

- Require at least two comparable snapshots to identify recurrence.
- Require at least three comparable snapshots before using stronger language
  such as "persistent."
- Require the snapshots to be meaningfully spaced, or disclose that captures
  were close together and recurrence confidence is limited.
- Detect recurrence only within one portfolio scope.
- Use named PI-1 ranking lenses, stored scores, or stored metrics.
- Do not combine incompatible ranking versions.
- Apply materiality and recurrence-severity gates before reporting recurrence or
  persistence.

Planned recurring-risk lenses:

- repeated `attention_first` top ranking
- repeated `biggest_damage` top ranking
- repeated `closest_to_support` top ranking
- repeated `weakest_technical` top ranking
- repeated largest exposure concentration
- repeated negative PnL drag
- repeated support-distance pressure
- repeated technical weakness
- repeated confidence weakness
- repeated data-quality limitation
- recurring source mismatch or missing data
- recurring conflict, such as improving PnL while technical structure weakens

Output should distinguish:

- `recurring`: appears in at least two comparable snapshots
- `persistent`: appears in most comparable snapshots in the window
- `newly_recurring`: appeared in the latest snapshot and at least one recent
  prior snapshot, but was absent earlier in the window
- `resolved_or_absent`: was recurring earlier but is not present in the latest
  comparable snapshot
- `unavailable`: insufficient or incompatible snapshot evidence

Recurring-risk explanations should include:

- snapshots used
- first and latest observed snapshot
- count of snapshots where the risk appeared
- named lens or metric that produced the signal
- whether the current snapshot still shows the risk
- limitations and confidence caps

Forbidden recurring-risk behavior:

- claiming recurrence from one snapshot
- claiming persistence from two near-duplicate captures
- claiming recurrence from repeated top-rank labels when severity thresholds or
  rank-score margin checks fail
- saying a symbol "keeps getting worse" without metric-level evidence
- treating missing support, PnL, technical score, or rank as no risk
- treating a repeated data gap as a market signal

## Trend Detection Across Snapshots

Trend detection should identify directional movement across stored snapshots,
not predict future movement.

Trendable fields:

- portfolio health score
- position health score
- broker-reported PnL
- estimated PnL when source-compatible
- PnL percentage
- market value
- support distance
- technical score
- attention score
- data-quality score
- confidence score
- named ranking positions
- total portfolio market value
- total broker-reported or estimated PnL
- stale or fallback data count

Trend labels:

- `improving`
- `deteriorating`
- `mixed`
- `flat`
- `volatile`
- `insufficient_history`
- `not_comparable`

Minimum rules:

- Two comparable snapshots can support a simple delta only.
- Three or more comparable snapshots are required for trend language above low
  confidence.
- Trend windows must list the snapshot ids and timestamps used.
- Duplicate or near-duplicate captures must be disclosed.
- Gaps in market dates must be disclosed.
- Stale or fallback data in any top trend item should cap trend confidence.
- Trend detection must not extrapolate beyond the latest snapshot.
- Trend labels must pass the materiality, duplicate-exclusion, and trend
  significance requirements.

Trend calculation should be robust to noisy snapshots:

- Prefer medians or direction counts for recurring trend labels.
- Treat single-snapshot spikes as volatility unless supported by later
  snapshots.
- Treat below-threshold movement as `flat` or `no_material_change`.
- Separate position-level trend from portfolio-level trend.
- Separate metric trend from interpretation.
- Do not allow one high-weight metric to hide missing critical inputs.

Example distinction:

- acceptable: "RGTI support distance worsened across 3 of 4 comparable
  snapshots."
- acceptable: "Portfolio health is mixed because technical scores improved
  while broker-reported PnL weakened."
- forbidden: "RGTI will keep weakening."

## Weekly Portfolio Summaries

Weekly summaries should be generated from stored snapshots within an explicit
U.S. market-date week.

Default weekly window:

- Monday through Friday by U.S. equities market date.
- If the current week is incomplete, label it as week-to-date.
- If the user asks for "last week," use the completed prior U.S. market week.
- Israel display timestamps should still be shown for captured snapshots.

Minimum coverage:

- One snapshot can produce only a current weekly status, not a weekly trend.
- Two snapshots can produce a low-confidence start-to-end summary.
- Three or more snapshots are preferred for trend and recurrence claims.
- Missing trading days, holidays, and no-capture days must be disclosed.
- If no movement passes materiality thresholds, the weekly summary must report
  no material improvements or deteriorations instead of forcing top movers.

Weekly summary sections:

- week covered
- snapshots used
- portfolio health direction
- top recurring risks
- top improvements
- top deteriorations
- rank stability and rank movement
- concentration and exposure notes
- support-proximity notes
- data quality and freshness limitations
- review queue
- confidence and caps
- advisory note

Weekly summaries must avoid action language. "Review queue" means risk-review
priority, not trade priority.

## Deterioration And Improvement Explanations

PI-3 should explain deterioration and improvement as evidence chains, not as
causal certainty.

Explanation structure:

- what changed
- which snapshots support it
- which metrics moved
- whether the change is recurring, persistent, or a one-snapshot delta
- whether rank movement confirms or conflicts with metric movement
- whether PnL source, data quality, or freshness changed
- what makes the explanation uncertain
- what evidence would weaken the interpretation in a later snapshot
- whether the movement passed materiality thresholds or was insignificant

Allowed explanation categories:

- PnL-driven deterioration or improvement
- technical-score deterioration or improvement
- support-distance deterioration or improvement
- attention-score deterioration or improvement
- confidence or data-quality deterioration or improvement
- exposure-driven portfolio impact
- mixed signal, such as better PnL but worse technical structure
- unavailable because comparable evidence is missing

Truthful explanation wording:

- "The deterioration is mainly visible in broker-reported PnL and support
  distance."
- "The improvement is metric-specific: technical score improved, but confidence
  stayed low."
- "The explanation is limited because the baseline used estimated PnL and the
  latest snapshot used broker-reported PnL."
- "No deterioration explanation is available because only one comparable
  snapshot exists."
- "No material deterioration was detected; the observed changes were below the
  configured thresholds."

Forbidden explanation wording:

- "This caused the deterioration" unless the stored evidence includes a tested
  causal signal and the output labels it as evidence-bound.
- "Getting worse" without naming the metrics and snapshots.
- "Improving" when only data quality improved and market/technical metrics are
  unavailable.
- "Recovered" when the latest snapshot only shows a smaller loss.
- "Improved" or "deteriorated" when all metric changes are below materiality
  thresholds.

## Portfolio Health Scoring

PI-3 should add a portfolio health score that summarizes risk state, not future
performance and not trade desirability.

Score direction:

- 0 means weakest health under the model.
- 100 means strongest health under the model.
- A higher score is better portfolio health, not a buy or hold signal.

Planned portfolio health components:

- PnL damage and contribution quality
- concentration and exposure pressure
- technical structure across held symbols
- proximity to support and downside pressure
- recurring-risk burden
- trend direction and trend persistence
- confidence and data quality
- freshness and provider quality
- diversification or correlation cluster pressure when available

Suggested component weights for planning:

- PnL and contribution quality: 15
- concentration and exposure pressure: 15
- technical structure: 20
- support proximity and downside pressure: 15
- recurring risk and trend persistence: 15
- confidence and data quality: 10
- diversification or correlation pressure: 10

Weights are planned defaults. Implementation should keep them versioned and
tested.

Planned health bands:

- 0-39: weak
- 40-59: pressured or mixed
- 60-74: stable
- 75-100: strong

Portfolio health direction:

- `stronger`
- `weaker`
- `mixed`
- `unchanged`
- `unavailable`

Health scoring rules:

- Store or derive score inputs deterministically.
- Version the score method.
- Show component breakdown when health score is used in a conclusion.
- Cap confidence when major score inputs are missing.
- Do not reward missing risk data as healthy.
- Treat unavailable inputs as unknown risk, not zero risk.
- Do not compare health scores across incompatible score versions.
- Disclose whether health movement comes from real metric changes or changed
  data coverage.
- Apply health-score hysteresis before reporting `stronger` or `weaker`.
- If health movement is coverage-driven, label it as coverage-driven and do not
  report stronger or weaker health unless non-coverage metrics also pass
  materiality thresholds.

Portfolio health score must not appear as:

- an allocation recommendation
- a buy/sell/hold signal
- a trading priority
- proof of future performance

## Review Assistant Workflows

PI-3 review assistant workflows should organize portfolio review, not automate
decisions.

Planned workflows:

- daily review from latest stored snapshot
- previous-snapshot review
- last-review comparison
- weekly summary review
- recurring-risk review
- deterioration review
- improvement review
- data-quality review
- review-note baseline creation through explicit snapshot capture

Workflow principles:

- The assistant may suggest that a fresh snapshot is needed, but must not
  capture one unless the user explicitly asks.
- Review snapshots require explicit `snapshot_kind="review"` capture.
- Review notes are local only and must not contain secrets.
- Review output should be phrased as questions and evidence to inspect.
- "Review first" means risk-review priority only.
- The assistant must not turn review findings into executable order actions.

Review queue item fields:

- symbol or portfolio-level item
- review reason
- recurring or one-time signal
- evidence snapshots
- current rank or metric
- trend direction
- confidence
- limitations
- suggested review question

Example review questions:

- "Is the repeated support-proximity risk still present in the latest snapshot?"
- "Did the deterioration come from PnL, technical score, or data-quality change?"
- "Is this rank movement comparable across the same ranking version?"
- "Is the position still largest exposure, or did concentration improve?"

## Confidence And Truthfulness Rules

PI-3 must preserve PI-1 and PI-2 confidence rules and add trend-specific rules.

General rules:

- Confidence must be computed, not invented.
- All trend, recurrence, and health claims must identify stored snapshots used.
- No stored snapshots means no PI-3 history intelligence.
- One stored snapshot means no trend or recurrence.
- Two comparable snapshots can support delta language only.
- Three or more comparable snapshots are required for higher-confidence trend
  or persistent recurrence language.
- Snapshot ids and Israel timestamps must be available in output for history
  claims.
- U.S. market dates must be used for weekly windows and "yesterday" semantics.
- Missing values must not be treated as zero.
- Live current market data must not be mixed into stored trend claims unless the
  output explicitly labels it as separate current-state context.
- PnL source mismatches must be labeled and should cap confidence.
- Schema, ranking, health-score, confidence-model, engine, or PI version
  mismatches must block affected claims or cap confidence.
- Data-quality improvement must not be described as market improvement unless
  market metrics also improved.
- Data-quality deterioration must be included in health and trend limitations.
- Improvement, deterioration, recurrence, persistence, stronger health, and
  weaker health require material movement under `portfolio_materiality_v1` or a
  later versioned materiality model.
- Duplicate and near-duplicate snapshots excluded by materiality controls must
  not count toward trend, recurrence, persistence, weekly summary, or health
  movement claims.
- Coverage-driven movement must be labeled as coverage-driven and must not be
  converted into market-driven language.

Suggested PI-3 confidence caps:

- no snapshots: unavailable result
- one snapshot: trend and recurrence unavailable
- two snapshots only: trend confidence capped at 60
- fewer than three snapshots for weekly summary trend: capped at 60
- duplicate or near-duplicate captures dominate the window: capped at 55
- any top recurring-risk item uses stale or fallback data: capped at 70
- PnL source mismatch in a top explanation: capped at 65
- health-score method mismatch: health movement unavailable
- ranking method mismatch: affected rank trend unavailable
- confidence model mismatch: comparison confidence capped at 60
- engine or PI version mismatch: comparison confidence capped at 65 unless an
  explicit compatibility map says otherwise
- major data coverage change drives the result: capped at 65
- movement below materiality thresholds: no movement claim, not merely a
  confidence cap
- duplicate or near-duplicate snapshots leave fewer than the required number of
  independent snapshots: trend, recurrence, or persistence unavailable
- health-score delta below hysteresis threshold: health movement unavailable or
  unchanged, not capped stronger/weaker language

Required truthfulness wording:

- "Trend is unavailable because fewer than two comparable snapshots exist."
- "Persistence is low confidence because only two snapshots were available."
- "This weekly summary is week-to-date, not a completed week."
- "Health movement is unavailable because health-score versions differ."
- "The result is data-quality driven, not necessarily market driven."
- "No material change was detected under the configured thresholds."
- "Rank movement is treated as churn because ranking scores were too close."
- "Duplicate snapshots were excluded from trend and recurrence counts."
- "Health score movement is unchanged after hysteresis."
- "This is portfolio review context, not an instruction."

Forbidden wording:

- buy, sell, hold, add, trim, stop, exit, enter
- action priority
- trade priority
- guaranteed improvement
- likely to recover
- will keep deteriorating
- risk ranking moved up without naming the stored ranking
- persistent risk without enough comparable snapshots
- improvement, deterioration, recurrence, persistence, stronger health, or
  weaker health when movement is below materiality thresholds
- stronger health or weaker health when the movement is coverage-driven only

## Output Shapes

### Recurring Risk Report

Sections:

- summary
- snapshots used
- recurring risks
- persistent risks
- newly recurring risks
- resolved or absent prior risks
- data-quality limitations
- confidence
- advisory note

### Trend Report

Sections:

- summary
- trend window
- portfolio trend
- position trends
- rank trends
- health-score movement
- conflicting signals
- data-quality limitations
- confidence
- advisory note

### Weekly Summary

Sections:

- week covered
- snapshots used
- portfolio health direction
- top recurring risks
- biggest improvements
- biggest deteriorations
- rank movement and stability
- review queue
- data quality and limitations
- confidence
- advisory note

### Health Score Report

Sections:

- score and band
- score components
- score movement
- strongest contributors
- weakest contributors
- unavailable inputs
- confidence caps
- advisory note

### Review Assistant Report

Sections:

- review scope
- review queue
- recurring-risk questions
- deterioration questions
- improvement questions
- data-quality questions
- suggested baseline or snapshot need
- confidence and limitations
- advisory note

## CLI And MCP Plan

PI-3 can extend the existing PI-2 history surface or add narrow new commands and
tools. Exact names are planned, not fixed.

Possible CLI commands:

```text
portfolio-history trend --days 7
portfolio-history weekly-summary
portfolio-history recurring-risks --days 30
portfolio-history health
portfolio-history review --baseline last-review
```

Possible MCP tools:

```text
portfolio_trend_briefing(...)
portfolio_weekly_summary(...)
portfolio_health_briefing(...)
portfolio_review_briefing(...)
```

Routing rules:

- Current-state portfolio prompts remain PI-1.
- Snapshot capture and two-snapshot comparison remain PI-2.
- Multi-snapshot trend, recurrence, weekly summary, health movement, and review
  workflows use PI-3.
- PI-3 tools must not capture snapshots implicitly.
- If history is insufficient, return a history-unavailable or trend-unavailable
  result instead of falling back silently to current-state analysis.

## Test Plan

Tests should be deterministic and use mock snapshots or temporary SQLite
databases.

### Recurring Risk Tests

- no snapshots returns unavailable
- one snapshot returns recurrence unavailable
- two comparable snapshots can mark recurring but not persistent
- three snapshots can mark persistent when the signal appears in most snapshots
- two comparable snapshots below recurrence severity thresholds return
  no active recurrence
- repeated top-rank labels with rank-score margin below 5 points are reported as
  rank churn, not recurrence
- persistence requires severity in at least 70% of counted independent snapshots
  and severity in the latest comparable snapshot
- near-duplicate captures cap confidence
- near-duplicate captures are excluded from recurrence and persistence counts
- stale top recurring item caps confidence
- ranking version mismatch blocks affected recurring-rank claim
- data-quality recurrence is labeled as data-quality recurrence, not market risk

### Trend Tests

- two snapshots produce delta language only
- three snapshots allow trend language
- three snapshots below materiality thresholds produce `flat` or
  `no_material_change`, not improving or deteriorating
- end-to-end material movement with inconsistent interval direction produces
  `mixed` or `volatile`, not improving or deteriorating
- a single spike that retraces more than 50% is not reported as a trend
- missing PnL does not become zero trend
- broker-reported and estimated PnL source mismatch is disclosed
- support-distance trend requires comparable support-distance fields
- technical-score trend requires comparable technical-score fields
- rank trend uses named stored rankings only
- rank movement below rank-distance or score-margin thresholds is reported as
  rank churn
- gaps in snapshot dates appear in limitations
- duplicate captures appear in limitations
- duplicate and near-duplicate captures are excluded from independent trend
  counts
- trend confidence caps apply

### Materiality And Noise Control Tests

- each `portfolio_materiality_v1` threshold has below-threshold,
  at-threshold, and above-threshold fixtures
- raw stored values are classified before display rounding
- insignificant movement returns `no_material_change`, `flat`, `unchanged`,
  `rank_churn`, or `no_material_movers`
- broad improvement or deterioration requires
  `meaningful_interpretive_movement`
- single material metrics produce metric-specific wording only unless the strong
  single-metric rule passes
- exact duplicate snapshots are excluded from trend, recurrence, persistence,
  weekly summary, and health movement counts
- near-duplicate snapshots inside 60 minutes with no material movement are
  excluded from independent counts
- daily and weekly windows use at most one independent snapshot per
  market-date/session bucket unless intraday analysis is explicitly requested
- no-material-change weekly summaries do not output top improvements or top
  deteriorations
- coverage-driven movement is labeled coverage-driven and does not produce
  market improvement, market deterioration, stronger health, or weaker health
- trend significance requires material end-to-end movement, interval direction
  agreement, median direction agreement, and no dominating retraced spike
- recurrence requires both repeated occurrence and severity thresholds

### Weekly Summary Tests

- one snapshot produces current weekly status only
- two snapshots produce low-confidence start-to-end summary
- three or more snapshots can produce weekly trend
- weekly summary reports no material movers when all changes are below
  thresholds
- duplicate captures do not create artificial weekly trend or recurrence
- incomplete current week is labeled week-to-date
- prior completed week is selected for "last week"
- U.S. market-date week is used rather than Israel calendar week
- holidays and no-capture days are disclosed
- required weekly sections appear

### Deterioration And Improvement Tests

- metric-specific explanation appears for PnL-only change
- mixed explanation appears when PnL improves but technical score weakens
- source mismatch prevents strong PnL explanation
- data-quality-only change is not called market improvement
- "getting worse" wording requires multiple comparable deterioration signals
- below-threshold metric movement cannot produce improvement or deterioration
  wording
- no-material-change explanations use explicit threshold wording
- unavailable explanation appears when comparable fields are missing

### Health Score Tests

- health score is deterministic for fixture snapshots
- component scores sum to the final score according to versioned weights
- health score movement below 5 raw points is unchanged or flat
- health band changes require 3-point hysteresis beyond the crossed boundary or
  maintenance for two independent snapshots
- rounding does not create health movement
- stronger or weaker health requires non-coverage component materiality
- missing critical inputs cap confidence
- missing risk inputs are not treated as healthy
- health score movement is unavailable across score-version mismatch
- coverage-driven health score movement is labeled coverage-driven and does not
  report stronger or weaker health by itself
- health direction is mixed when components conflict
- score output includes components and limitations
- output contains no trading language

### Review Assistant Tests

- review queue orders by risk-review priority, not trade action priority
- review queue item includes evidence snapshots and limitations
- last-review workflow requires a review snapshot
- fresh-snapshot suggestion does not capture a snapshot
- review-note workflow stores no secrets in planned fields
- data-quality review separates data gaps from market weakness

### Formatter And Safety Tests

- snapshot ids and Israel timestamps appear in history claims
- confidence and caps appear
- advisory note appears
- forbidden trading and action-plan words are absent
- rank movement names the exact stored ranking
- recurring and persistent wording follows snapshot-count rules
- health score is not framed as a recommendation

## Phased Implementation

### Phase 1: PI-3 Models And Compatibility

- Define PI-3 request and result models.
- Define trend window and weekly window policies.
- Define health-score method version metadata.
- Extend compatibility checks for health-score and trend semantics.
- Add fixture builders for multi-snapshot tests.

### Phase 2: Health Scoring

- Implement deterministic position and portfolio health scoring.
- Store or derive component scores from PI-2 snapshot fields.
- Version the scoring method.
- Add confidence caps for missing or incompatible inputs.
- Add health-score formatter sections.

### Phase 3: Trend Engine

- Implement snapshot-window selection.
- Implement metric trends and rank trends.
- Implement duplicate, gap, and stale-data limitations.
- Implement conservative trend confidence.
- Add tests for previous, lookback, and weekly windows.

### Phase 4: Recurring Risk Engine

- Implement recurring, persistent, newly recurring, and resolved classifications.
- Support named ranking lenses and metric-based recurrence.
- Keep data-quality recurrence separate from market-risk recurrence.
- Add explanation and confidence tests.

### Phase 5: Deterioration And Improvement Explanations

- Build evidence-chain explanations from trend and comparison outputs.
- Add mixed-signal explanations.
- Enforce metric-specific language.
- Add truthfulness tests for source mismatch, missing fields, and one-metric
  conclusions.

### Phase 6: Weekly Summary And Review Assistant

- Implement U.S. market-week window selection.
- Build weekly summary sections.
- Build review queue and review questions.
- Keep review queue advisory-only and non-executable.
- Add tests for last-review, week-to-date, incomplete coverage, and holidays.

### Phase 7: CLI, MCP, And Interaction Routing

- Add explicit CLI commands or extend PI-2 commands.
- Add MCP tools only after engine and formatter tests pass.
- Route trend, recurrence, weekly summary, health movement, and review prompts to
  PI-3.
- Keep current-state, raw position, and single-symbol routes unchanged.
- Update Codex skill routing after MCP tools are stable.

### Phase 8: Configured Validation

- Capture several explicit snapshots over a real review period.
- Run weekly summary, recurring-risk, health, and review assistant outputs.
- Verify no trend claims appear without stored evidence.
- Verify no action-plan or trading wording appears.
- Add regression tests for any real-use defects found.

## Risks And Guardrails

Risk: false persistence from too little history.

Guardrail: require at least three comparable snapshots for persistent language
and cap confidence when captures are near-duplicates.

Risk: current market data contaminates stored trend claims.

Guardrail: PI-3 trend claims use stored snapshots only. Current-state context
must be separate and labeled.

Risk: health score is interpreted as a trade signal.

Guardrail: output names score as portfolio review health only and includes an
advisory note.

Risk: data gaps make a portfolio look healthier than it is.

Guardrail: missing risk inputs become limitations and confidence caps, not zero
risk.

Risk: ranking versions change.

Guardrail: rank trends and recurring rank claims require matching ranking
method and version.

Risk: health score version changes.

Guardrail: health movement is unavailable across incompatible health-score
versions unless an explicit compatibility rule exists.

Risk: weekly summary hides poor coverage.

Guardrail: list snapshots used, missing market dates, duplicate captures, and
week-to-date status.

Risk: review assistant becomes an action planner.

Guardrail: review output uses questions, evidence, and risk-review priority only.
It must not produce order, allocation, or stop instructions.

Risk: agent bypasses engine truth.

Guardrail: MCP tools return engine output. Codex skill instructions must require
stored snapshot evidence for trend, recurrence, and health movement claims.

## Acceptance Criteria

PI-3 is complete only when:

- Recurring risk detection uses stored comparable snapshots only.
- Persistent risk language requires enough comparable snapshots.
- Recurrence requires both repeated occurrence and deterministic severity
  thresholds; repeated rank labels alone are insufficient.
- Trend detection identifies snapshots used and does not extrapolate future
  movement.
- Trend detection reports improving or deteriorating only when material
  end-to-end movement and trend significance requirements pass.
- Below-threshold movement produces `no_material_change`, `flat`, `unchanged`,
  `rank_churn`, or `no_material_movers`, not improvement or deterioration.
- Duplicate and near-duplicate snapshots are excluded from independent trend,
  recurrence, persistence, weekly summary, and health movement counts.
- Weekly summaries use U.S. market-date weeks and disclose incomplete coverage.
- Weekly summaries do not force top improvements or top deteriorations when no
  material movers exist.
- Deterioration and improvement explanations name the exact metrics and
  snapshots supporting the claim.
- Deterioration and improvement explanations are blocked or narrowed to
  metric-specific wording when movement is not meaningfully interpretive.
- Portfolio health scoring is deterministic, componentized, versioned, and
  confidence-capped when inputs are missing.
- Portfolio health movement applies hysteresis before reporting stronger or
  weaker health.
- Health band changes require the configured hysteresis margin or confirmation
  across independent snapshots.
- Coverage-driven health movement is labeled as coverage-driven and does not
  produce stronger or weaker health by itself.
- Health score movement is blocked or capped across incompatible score versions.
- Review assistant output is advisory-only and organized around evidence and
  questions.
- PI-3 never captures snapshots implicitly.
- PI-3 never calls providers directly.
- Missing values are never treated as zero.
- PnL source mismatches are disclosed and confidence-capped.
- Schema, ranking, health-score, engine, confidence, and PI version mismatches
  block affected claims or cap confidence.
- Snapshot ids, Israel timestamps, market dates, and snapshot counts appear in
  trend and recurrence outputs.
- Data-quality changes are separated from market or technical changes.
- Materiality thresholds are versioned and tested with below-threshold,
  at-threshold, and above-threshold fixtures.
- Raw stored values are classified before display rounding.
- Trend, recurrence, persistence, improvement, deterioration, stronger health,
  and weaker health claims cannot be emitted unless the materiality model passes.
- No output contains buy/sell/hold/add/trim/stop/action-plan wording.
- Deterministic unit tests cover recurrence, trends, weekly summaries,
  explanations, health scoring, materiality and noise controls, review
  workflows, confidence caps, and safety wording before CLI or MCP routing is
  enabled.
