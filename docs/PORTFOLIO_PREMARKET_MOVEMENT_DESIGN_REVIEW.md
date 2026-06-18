# Portfolio Premarket Movement Design Review

## Status

Design review only. Do not implement or commit until this design is reviewed.

This document defines Phase B portfolio premarket movement reporting. It
supersedes any earlier proposal to model the baseline as an exact raw
`previous_regular_close`.

The design extends
[`OVERNIGHT_GAP_ACCURACY_DESIGN_REVIEW.md`](OVERNIGHT_GAP_ACCURACY_DESIGN_REVIEW.md)
but narrows Phase B to current premarket movement. Historical daily baseline
lookup and after-hours movement remain future work.

## Goal

Answer:

```text
How does the premarket look for my portfolio?
```

with actual movement information:

- latest timestamp-classified premarket price;
- best available prior-session comparison close;
- premarket percentage change versus that comparison close;
- biggest covered premarket gainer;
- biggest covered premarket loser;
- covered portfolio-weighted premarket move;
- explicit baseline semantics, coverage, freshness, and provider limitations.

Activity detection, overnight levels, and abnormal-move flags remain secondary
context. They are not substitutes for movement.

## Non-Goals

Phase B does not add:

- historical daily lookup when a quote baseline is unavailable;
- a guarantee of the literal raw final trade from the previous RTH session;
- after-hours movement;
- a new provider or provider call path;
- persistence or snapshot-history changes;
- autonomous monitoring;
- portfolio optimization;
- trading or order behavior;
- an opaque abnormal-move score.

## Baseline Contract

Add the normalized field:

```python
prior_session_comparison_close: float | None
```

Meaning:

> Best available prior-session comparison close for calculating premarket
> percentage movement.

This field is intentionally not named `previous_regular_close`. Depending on
provider and market-data mode, it may be corporate-action adjusted. It is not
guaranteed to be the literal raw final trade of the previous regular session.

Every available value must carry:

- a stable source identifier;
- documented or uncertain adjustment semantics;
- normal provider provenance and freshness;
- actual IBKR market-data type when it is available.

## Metric Definitions

### Current Premarket Change

```text
premarket_change_pct =
    (premarket_price - prior_session_comparison_close)
    / prior_session_comparison_close
    * 100
```

Where:

- `premarket_price` is the close of the newest timestamp-classified premarket
  candle for the target U.S. market date;
- `prior_session_comparison_close` is the normalized provider baseline defined
  above.

The required user-facing label is:

```text
Premarket change vs prior-session comparison close
```

Do not shorten this to “change vs previous close” or “gap from exact close.”

### Premarket Opening Gap

Opening gap remains conceptually separate:

```text
premarket_open_gap_pct =
    (first_premarket_open - prior_session_comparison_close)
    / prior_session_comparison_close
    * 100
```

It is not required for the Phase B portfolio answer. The existing
`overnight_gap_pct` must not be presented as current premarket movement.

## Design Decision

Phase B adds one normalized baseline value and its provenance to `Quote`, then
derives premarket movement from existing candles.

```text
provider quote baseline
  -> Quote.prior_session_comparison_close and provenance
  -> DataStatus.price.data
  -> analyze_with_router
  -> analyze_extended_hours(prior_session_comparison_close=...)
  -> ExtendedHoursSummary
  -> AnalysisResult.extended_hours
  -> PortfolioPositionAssessment
  -> PortfolioSessionItem / PortfolioSessionSummary
  -> portfolio session formatter
```

Do not add a duplicate top-level baseline field to `AnalysisResult`.
`ExtendedHoursSummary` is already exposed through `AnalysisResult`, while
provider provenance remains available through `AnalysisResult.data_status`.

## 1. Minimal Model Changes

### Prior-Session Baseline Source

Use a small typed provenance value so IBKR's actual mode can be preserved
without encoding metadata into display strings:

```python
@dataclass(frozen=True)
class PriorSessionComparisonCloseSource:
    source: str
    actual_market_data_type: int | None = None
```

Stable `source` values for Phase B:

```text
ibkr_tick_close
yahoo_previous_close
yahoo_chart_previous_close
mock_prior_session_comparison_close
```

For IBKR, preserve `actual_market_data_type` when the API callback supplied it:

```text
1 = live
2 = frozen
3 = delayed
4 = delayed frozen
```

Do not infer an actual mode from the requested mode when the callback value is
unavailable. Store `None` and disclose that the actual mode was unavailable.

### `Quote`

Add optional fields at the end of the dataclass:

```python
prior_session_comparison_close: float | None = None
prior_session_comparison_close_source: PriorSessionComparisonCloseSource | None = None
prior_session_comparison_close_semantics: str | None = None
```

Stable semantics values for Phase B:

```text
adjusted_for_splits_and_dividends
delayed_close_adjustment_semantics_uncertain
provider_previous_close_adjustment_semantics_unspecified
fixture_semantics
```

The source and semantics fields must be `None` whenever the baseline is `None`.

Do not infer the baseline from:

- `Quote.last`;
- `ticker.marketPrice()`;
- bid or ask;
- open;
- position market value;
- average cost;
- the first current-day candle.

### `ExtendedHoursSummary`

Add optional fields at the end of the dataclass:

```python
prior_session_comparison_close: float | None = None
premarket_price: float | None = None
premarket_price_timestamp: str | None = None
premarket_change_pct: float | None = None
```

Responsibilities:

- select the latest valid premarket candle;
- retain its close and timestamp;
- calculate change only when the comparison close and premarket price are
  finite and positive;
- return `None`, not zero, when either side is unavailable.

Baseline source and semantics remain owned by the normalized quote. They are
available through `AnalysisResult.data_status.price.data` and should not be
duplicated inside `ExtendedHoursSummary`.

### `AnalysisResult`

No new direct fields are required.

Movement:

```python
analysis_result.extended_hours.prior_session_comparison_close
analysis_result.extended_hours.premarket_price
analysis_result.extended_hours.premarket_price_timestamp
analysis_result.extended_hours.premarket_change_pct
```

Baseline provenance:

```python
analysis_result.data_status.price.data.prior_session_comparison_close_source
analysis_result.data_status.price.data.prior_session_comparison_close_semantics
```

### `PortfolioPositionAssessment`

Add typed copies used by portfolio aggregation:

```python
prior_session_comparison_close: float | None = None
prior_session_comparison_close_source: PriorSessionComparisonCloseSource | None = None
prior_session_comparison_close_semantics: str | None = None
premarket_price: float | None = None
premarket_price_timestamp: str | None = None
premarket_change_pct: float | None = None
```

`_assessment_from_analysis` copies movement from `ExtendedHoursSummary` and
baseline provenance from the normalized `Quote`.

`latest_price` remains generic. It must not be relabeled as a premarket price.

### `PortfolioSessionItem`

Add the same optional baseline, provenance, and movement fields:

```python
prior_session_comparison_close: float | None = None
prior_session_comparison_close_source: PriorSessionComparisonCloseSource | None = None
prior_session_comparison_close_semantics: str | None = None
premarket_price: float | None = None
premarket_price_timestamp: str | None = None
premarket_change_pct: float | None = None
```

The formatter must consume session items, not inspect provider payloads.

### `PortfolioSessionSummary`

Add:

```python
biggest_premarket_gainer: PortfolioSessionItem | None = None
biggest_premarket_loser: PortfolioSessionItem | None = None
weighted_premarket_move_pct: float | None = None
weighted_positions_count: int = 0
weighted_market_value_coverage_pct: float | None = None
```

The existing `holdings_total` remains the count denominator.

## 2. Minimal Provider Changes

No provider interface method or new provider capability is required. Extend the
existing normalized `Quote`.

### IBKR

#### Accepted baseline

Use `ticker.close` as the primary Phase B comparison-close candidate only when
it is finite and positive.

Do not use the current quote fallback hierarchy for this field. Specifically,
do not substitute:

- `ticker.last`;
- `ticker.marketPrice()`;
- bid;
- ask;
- open;
- position market value;
- the first current-day candle.

If `ticker.close` is absent or invalid, return:

```python
prior_session_comparison_close = None
prior_session_comparison_close_source = None
prior_session_comparison_close_semantics = None
```

Phase B performs no historical daily fallback.

#### Provenance

When the candidate is accepted:

```python
prior_session_comparison_close_source = PriorSessionComparisonCloseSource(
    source="ibkr_tick_close",
    actual_market_data_type=actual_market_data_type_or_none,
)
```

Semantics depend on the actual market-data type:

| Actual type | IBKR close tick | Semantics |
|---|---:|---|
| Live `1` | Tick 9 | `adjusted_for_splits_and_dividends` |
| Frozen `2` | Tick 9 | `adjusted_for_splits_and_dividends` |
| Delayed `3` | Tick 75 | `delayed_close_adjustment_semantics_uncertain` |
| Delayed frozen `4` | Tick 75 | `delayed_close_adjustment_semantics_uncertain` |
| Unknown | Unknown | `delayed_close_adjustment_semantics_uncertain` |

The unknown case is conservative because the installed adapter collapses live
tick 9 and delayed tick 75 into `ticker.close`. If the actual market-data type
was not observed, Phase B must not claim documented live-tick adjustment
semantics.

Requested mode is not sufficient provenance. IBKR may return live data for a
delayed request when permissions permit it. Preserve the actual callback mode
when available.

The adapter must track whether the IBKR `marketDataType` callback was actually
observed. `ib_insync.Ticker.marketDataType` has a default value, so merely
reading the attribute does not prove that IBKR reported that mode. If no
callback was observed, store `actual_market_data_type=None` and use uncertain
semantics.

The quote's normal provider freshness remains authoritative:

- actual live mode: realtime subject to age-aware freshness;
- actual delayed or delayed-frozen mode: delayed subject to age-aware
  freshness;
- frozen mode: recent-cache/frozen semantics subject to existing freshness
  rules.

#### Current price remains independent

The existing `Quote.last` selection may continue to use its separate quote
fallback hierarchy. That hierarchy must not populate
`prior_session_comparison_close`.

### Yahoo

Use this Phase B hierarchy:

1. finite, positive `meta.previousClose`;
2. otherwise finite, positive `meta.chartPreviousClose`;
3. otherwise unavailable.

Mappings:

```text
previousClose
  -> source = yahoo_previous_close

chartPreviousClose
  -> source = yahoo_chart_previous_close
```

Use:

```text
prior_session_comparison_close_semantics =
    provider_previous_close_adjustment_semantics_unspecified
```

Preserve Yahoo's fallback/unofficial provider labeling. Do not use
`regularMarketPrice` as the comparison close.

### Mock Provider

Add deterministic baseline values and provenance for positive, negative, flat,
and unavailable cases:

```text
source = mock_prior_session_comparison_close
semantics = fixture_semantics
```

### Router

No routing change is required.

If quote and candle providers differ, movement may be calculated, but the
result must carry a mixed-source limitation and confidence penalty. It must not
be presented as a single-source measurement.

If Yahoo supplied the quote baseline, the existing fallback/unofficial
limitation remains visible.

## 3. Data Flow

### Symbol Analysis

1. Fetch quote and extended-hours candles through `DataRouter`.
2. Read `prior_session_comparison_close` from the normalized quote.
3. Preserve baseline source, actual IBKR mode when available, semantics,
   provider, freshness, and fallback status.
4. Parse candle timestamps into `America/New_York`.
5. Select candles classified as premarket for the target U.S. market date.
6. Sort by parsed timestamp; do not trust provider list order.
7. Select the newest premarket candle close and timestamp.
8. Calculate `premarket_change_pct` only when both prices are finite and
   positive.
9. Build `ExtendedHoursSummary`.
10. Attach the summary to `AnalysisResult`.

`Candle.extended_hours=True` means extended hours were requested. It does not
prove that an individual candle occurred during premarket.

### Portfolio Assessment

`_assessment_from_analysis` copies:

- baseline and movement values from `analysis.extended_hours`;
- source and semantics from `analysis.data_status.price.data`;
- provider, freshness, fallback, and mixed-source limitations from existing
  analysis status.

Missing values remain `None`. They are never converted to zero.

### Portfolio Session Aggregation

`build_portfolio_session_summary` copies the typed assessment fields into
`PortfolioSessionItem`, then calculates covered movers and weighted movement.

The aggregation layer must not:

- inspect raw provider payloads;
- reclassify candles;
- invent a comparison close;
- remove source or freshness limitations.

### Formatting

For a premarket request, the primary table should become:

```text
Symbol | Prior-session comparison close | Premarket price |
Premarket change vs prior-session comparison close | Premarket as of |
Baseline source/semantics | Premarket range | abnormal_move
```

Example summary shape:

```text
Premarket movement versus a prior-session comparison close is available for
4/5 holdings.
Biggest covered gainer: AAA +2.10%.
Biggest covered loser: BBB -1.35%.
Covered portfolio premarket move vs prior-session comparison close:
+0.42% across 4/5 holdings (91% of available broker market value).
```

If any baseline uses delayed, frozen, fallback, unofficial, mixed-provider, or
uncertain-adjustment data, summarize that limitation directly below the
movement result.

Activity detection may remain in notes, but the first paragraph must lead with
movement and coverage.

## 4. Portfolio Calculations

### Biggest Premarket Gainer

Eligible items require:

- detected premarket activity;
- finite `premarket_change_pct`.

```python
positive = [item for item in eligible if item.premarket_change_pct > 0]
biggest_gainer = max(positive, key=lambda item: item.premarket_change_pct)
```

If no eligible holding is positive:

```text
No covered holding is positive premarket versus its prior-session comparison
close.
```

Do not label the least-negative holding as a gainer.

### Biggest Premarket Loser

```python
negative = [item for item in eligible if item.premarket_change_pct < 0]
biggest_loser = min(negative, key=lambda item: item.premarket_change_pct)
```

If no eligible holding is negative:

```text
No covered holding is negative premarket versus its prior-session comparison
close.
```

Do not label the smallest positive holding as a loser.

Gainer and loser describe security price movement. They do not imply trade
priority and do not reverse labels for short positions.

### Portfolio-Weighted Premarket Move

Use comparison-close notional as the weighting base:

```text
comparison_notional_i =
    abs(quantity_i) * prior_session_comparison_close_i

position_direction_i =
    +1 for a long position
    -1 for a short position

weighted_premarket_move_pct =
    sum(
        comparison_notional_i
        * position_direction_i
        * premarket_change_pct_i
    )
    / sum(comparison_notional_i)
```

This is a portfolio movement estimate versus provider-supplied prior-session
comparison closes. It is not a reconstruction of exact prior-RTH portfolio
market value.

Eligible positions require:

- non-zero quantity;
- finite, positive comparison close;
- finite, positive premarket price;
- finite premarket change.

Do not treat an ineligible position as a zero return.

### Coverage

Always report:

- eligible position count;
- total held-position count.

When broker market values are available, also report:

```text
weighted_market_value_coverage_pct =
    sum(abs(market_value_i) for eligible positions)
    / sum(abs(market_value_i) for all positions with market value)
    * 100
```

This is a coverage disclosure only. It is not the weighting formula.

If all market values are unavailable, omit market-value coverage and retain
count coverage.

## 5. Truthfulness Rules

### Naming

- Always call the baseline “prior-session comparison close.”
- Always call the percentage “premarket change vs prior-session comparison
  close.”
- Never call the baseline the exact previous close, raw previous close, or
  literal final RTH trade.
- Never describe the weighted result as exact prior-close portfolio
  performance.

### Missing Data

- Missing comparison close means `premarket_change_pct=None`.
- Missing premarket candles means `premarket_price=None`.
- Missing movement renders as `unavailable`, never `0.00%`.
- Rankings exclude unavailable changes.
- Weighted calculations exclude unavailable positions and disclose coverage.
- Phase B does not fetch historical daily data to fill a missing baseline.

### Baseline Semantics

- IBKR live/frozen tick 9 may be labeled adjusted for splits and dividends.
- IBKR delayed/delayed-frozen tick 75 must be labeled adjustment semantics
  uncertain.
- Unknown actual IBKR mode must not inherit documented live semantics.
- Yahoo adjustment semantics remain unspecified.
- Different semantics may coexist within one portfolio and must remain
  disclosed.

### Price Semantics

- `Quote.last` must not be labeled premarket unless explicitly supported by the
  provider.
- `PortfolioPositionAssessment.latest_price` remains generic.
- The latest timestamp-classified premarket candle close is the premarket
  price.
- The regular-session open is never a comparison-close substitute.
- Last, market price, bid, ask, open, market value, average cost, and the first
  current-day candle are never comparison-close fallbacks.

### Session and Date Semantics

- Normalize candle timestamps to `America/New_York`.
- Select the target U.S. market date explicitly.
- Sort candles before selecting the latest value.
- Do not infer the prior trading date through calendar-day subtraction.
- The quote baseline is provider-defined; Phase B does not independently prove
  its market date through historical candles.
- Do not combine after-hours movement into the premarket metric.

### Freshness and Provenance

- Preserve quote and candle provider names, timestamps, freshness, fallback,
  and stale-data limitations.
- Preserve baseline source and semantics.
- Preserve actual IBKR market-data type when available.
- Display the selected premarket candle timestamp in Israel time.
- If the selected candle is stale during active premarket, state that movement
  may have changed.
- Mixed quote/candle providers require an explicit limitation.
- Delayed, delayed-frozen, frozen, fallback, or unofficial inputs require an
  explicit limitation.

### Aggregate Claims

- Use “portfolio premarket move” only at complete coverage.
- Use “covered portfolio premarket move” when any holding is excluded.
- Attach “vs prior-session comparison close” to either phrase.
- Never infer the direction of uncovered holdings.
- Do not report a gainer or loser when no positive or negative eligible holding
  exists.
- Do not convert movement rankings into trade or action rankings.

### Abnormal Movement

For premarket reporting:

```text
abnormal_move = abs(premarket_change_pct) >= 2.0
```

If movement is unavailable, do not infer abnormality from activity detection.
The threshold remains deterministic; no separate abnormal-move score is
required.

### Confidence

Premarket movement confidence must decrease when:

- the comparison close is missing;
- baseline adjustment semantics are uncertain or unspecified;
- actual IBKR market-data type is unavailable;
- premarket candles are missing or stale;
- quote and candle providers differ;
- quote or candles are delayed, frozen, fallback, or unofficial;
- portfolio movement coverage is partial.

Confidence cannot make an unavailable movement available.

## 6. Test Plan

### IBKR Provider Tests

- Finite, positive `ticker.close` maps to
  `Quote.prior_session_comparison_close`.
- Source is `ibkr_tick_close`.
- Actual market-data types `1`, `2`, `3`, and `4` are preserved.
- Type `1` and type `2` map to
  `adjusted_for_splits_and_dividends`.
- Type `3` and type `4` map to
  `delayed_close_adjustment_semantics_uncertain`.
- Missing actual mode uses conservative uncertain semantics.
- Missing, zero, negative, NaN, and infinite `ticker.close` values produce no
  baseline, source, or semantics.
- Missing `ticker.close` does not trigger historical daily retrieval.
- Last, `marketPrice()`, bid, ask, open, market value, and current-day candles
  are never used as the baseline.
- Current `Quote.last` selection remains independent.
- Requested delayed mode with actual live mode preserves actual type `1`.
- Requested live mode with actual delayed mode preserves actual type `3`.
- An unobserved market-data-type callback does not treat the `ib_insync`
  default value as actual mode `1`.

### Yahoo Provider Tests

- Finite, positive `meta.previousClose` is preferred.
- `meta.chartPreviousClose` is used only when `previousClose` is invalid or
  unavailable.
- `regularMarketPrice` is never used as the comparison close.
- Source identifies the selected Yahoo metadata field.
- Semantics are `provider_previous_close_adjustment_semantics_unspecified`.
- Existing fallback/unofficial provenance remains visible.
- Missing both fields produces no baseline, source, or semantics.

### Extended-Hours Unit Tests

- Comparison close plus one premarket candle produces the expected price and
  movement.
- Multiple premarket candles select the latest parsed timestamp.
- Unsorted candles produce deterministic output.
- Premarket candles without a comparison close return unavailable movement.
- A comparison close without premarket candles returns unavailable movement.
- Zero or negative comparison close returns unavailable movement.
- A regular-hours candle marked `extended_hours=True` is not classified as
  premarket.
- Exactly `+2.00%` and `-2.00%` set `abnormal_move=True`.
- Missing movement does not set `abnormal_move`.

### Analysis Tests

- `AnalysisResult.extended_hours` exposes the four movement fields.
- Quote comparison close is passed into extended-hours analysis.
- Source, actual market-data type, semantics, provider, freshness, and fallback
  provenance remain accessible through `AnalysisResult.data_status`.
- Mixed-provider inputs add a limitation and confidence penalty.
- Stale active-session candles retain the existing staleness warning.

### Portfolio Assessment Tests

- Assessment copies comparison close, source, semantics, premarket price,
  timestamp, and movement.
- Missing baseline provenance remains unavailable.
- Missing extended-hours summary leaves movement unavailable.
- Generic `latest_price` is not overwritten with premarket price.

### Portfolio Aggregation Tests

- Biggest gainer selects the highest positive covered movement.
- Biggest loser selects the lowest negative covered movement.
- All-positive portfolios report no loser.
- All-negative portfolios report no gainer.
- Flat holdings are neither gainer nor loser.
- Missing changes are excluded rather than treated as zero.
- Long-only weighted movement matches the expected comparison-notional result.
- Short positions invert directional contribution.
- Gross notional prevents long/short denominator cancellation.
- Zero-quantity positions are excluded.
- Partial coverage reports covered count.
- Mixed baseline semantics remain visible in aggregate limitations.

### Formatter Tests

- Premarket output leads with movement rather than activity detection.
- Table says “prior-session comparison close.”
- Percentage label says “premarket change vs prior-session comparison close.”
- Source and semantics are visible or summarized without claiming an exact
  close.
- Missing values render as `unavailable`.
- `+0.00%` appears only for a valid calculated flat move.
- Partial results say “covered portfolio premarket move.”
- Complete results may say “portfolio premarket move.”
- Both phrases include “vs prior-session comparison close.”
- Delayed, frozen, fallback, unofficial, mixed-source, uncertain-semantics, and
  coverage limitations remain visible.
- Israel-time formatting is preserved.
- Advisory-only safety validation still passes.

### Integration and Regression Tests

- The natural-language question continues routing to
  `PortfolioQuestionKind.PREMARKET`.
- MCP `portfolio_briefing` returns the enhanced engine output without
  reinterpreting it.
- Existing after-hours formatting remains unchanged.
- No historical daily request occurs when the quote baseline is missing.
- Existing portfolio risk rankings remain unchanged.
- Existing overnight support/resistance remains secondary context.
- No provider is called outside `DataRouter`.
- No broker write or order surface is introduced.

## 7. Future Enhancement: Historical Baseline Recovery

Historical daily fallback is explicitly outside Phase B.

A later phase may evaluate:

1. IBKR historical daily `ADJUSTED_LAST` with `useRTH=1`;
2. IBKR historical daily `TRADES` with explicit split-only semantics;
3. another router-approved provider baseline.

That work requires:

- explicit target and prior U.S. market dates;
- holiday and weekend handling;
- separate source and adjustment-semantics values;
- additional provider calls and provenance;
- tests preventing historical values from being represented as quote ticks.

Phase B must return unavailable rather than silently performing this fallback.

## Acceptance Criteria

The design is correctly implemented only when:

1. Every displayed percentage has an explicit finite comparison close and
   timestamp-classified premarket price.
2. The baseline is always named “prior-session comparison close.”
3. The output never claims an exact raw previous close.
4. Missing quote baselines remain unavailable in Phase B.
5. IBKR baseline source, actual market-data type when available, and adjustment
   semantics are preserved.
6. Yahoo baseline field, fallback/unofficial status, and unspecified adjustment
   semantics are preserved.
7. Movers and weighted movement exclude unavailable positions rather than
   treating them as flat.
8. Partial coverage, mixed providers, delayed/frozen data, fallback data, and
   uncertain semantics are disclosed with the result.
9. Activity detection is no longer presented as the answer to a movement
   question.
10. After-hours movement and historical daily fallback remain out of Phase B.

## Recommended Phase B Implementation Boundary

The smallest coherent future implementation unit is:

- normalize the quote-provided prior-session comparison close and provenance;
- derive current premarket movement in `ExtendedHoursSummary`;
- copy typed values and provenance into portfolio assessments and session
  items;
- aggregate covered movers and weighted movement;
- update only premarket formatting, confidence inputs, and tests.

Do not add historical daily lookup or after-hours movement in Phase B.
