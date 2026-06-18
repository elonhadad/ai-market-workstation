# Overnight-Gap Accuracy Design Review

## Status

Design review only. Phase A intentionally leaves `ExtendedHoursSummary` and
`analyze_extended_hours()` unchanged.

## Problem

The current `overnight_gap_pct` calculation does not consistently compare an
extended-hours price with the correct prior regular-session close.

Current behavior:

- When premarket and regular-session candles are both present, the first
  premarket open is compared with the first regular-session open.
- When only extended-hours candles are present, the first overnight candle can
  be compared with `candles[0]`, which may be the same candle and produce
  `+0.00%`.
- Premarket and after-hours movement are represented by one shared field.
- Candle lists spanning multiple market dates are not explicitly grouped by
  U.S. market date before selecting a baseline.

Phase A exposes these existing values without using them to rank holdings or
derive a directional portfolio conclusion.

## Accuracy Requirement

An overnight-gap value should only be produced when both sides of the
comparison are explicit and comparable:

```text
premarket gap = first current-market-date premarket price
                versus previous U.S. regular-session close
```

After-hours movement should be treated separately:

```text
after-hours move = latest same-market-date after-hours price
                   versus same-day U.S. regular-session close
```

If the required baseline is unavailable, the result should be unavailable
rather than zero.

## Proposed Data Selection

1. Parse every candle timestamp into America/New_York.
2. Group candles by U.S. market date and session.
3. Determine the target market date from the latest relevant extended-hours
   candle.
4. For premarket:
   - select the first or latest target-date premarket price according to a
     documented metric name;
   - select the final regular-session close from the previous available U.S.
     market date.
5. For after-hours:
   - select the latest target-date after-hours close;
   - select the final regular-session close from the same market date.
6. Return unavailable when timestamps cannot be parsed or either side is
   missing.

Weekend and holiday handling should rely on the previous available
regular-session market date in the returned candles, not calendar-day
subtraction.

## Model Options

Preferred future model:

```python
premarket_gap_pct: float | None
premarket_change_pct: float | None
after_hours_change_pct: float | None
reference_regular_close: float | None
reference_market_date: str | None
```

`overnight_gap_pct` can remain temporarily as a compatibility alias to the
documented premarket-gap definition.

Do not infer an after-hours move through `overnight_gap_pct`; its baseline and
meaning differ.

## Provider and Routing Impact

No new provider or API is required.

The existing extended-hours intraday candle request can provide the active
session. A trustworthy prior regular close may require using an existing
regular-session or multi-day candle result already fetched by symbol analysis.
The implementation should avoid an additional provider call if the required
baseline is already present in existing candle sets.

Provider-specific candle timestamps must be normalized before grouping.

## Availability Semantics

`Candle.extended_hours=True` currently means extended hours were requested, not
that the individual candle occurred outside regular hours. Availability should
be determined from timestamp-classified premarket or after-hours bars.

This should be corrected independently from the numerical gap calculation so
tests can distinguish:

- extended hours requested;
- actual extended-hours bars detected;
- valid comparison baseline available;
- valid gap or move calculated.

## Test Plan

- Premarket bars plus previous regular close produce the expected gap.
- Premarket-only bars without a prior close return unavailable.
- After-hours bars use the same-day regular close.
- A regular-only dataset never produces an overnight move.
- A candle marked `extended_hours=True` but timestamped during regular hours is
  not treated as extended-hours activity.
- Friday close to Monday premarket selects Friday, not Sunday.
- Holiday gaps select the previous available market session.
- Multi-date candle lists select the correct target date.
- Unparseable timestamps fail closed.
- Unsorted provider candles produce deterministic results after ordering.
- Existing symbol and portfolio disclosures preserve provider, freshness, and
  limitation labels.

## Decision Needed Before Implementation

Define whether “premarket move” means:

- first premarket open versus previous close;
- latest premarket close versus previous close; or
- expose both as separate metrics.

Recommendation: expose both opening gap and current premarket change. They
answer different questions and should not share one ambiguous field.
