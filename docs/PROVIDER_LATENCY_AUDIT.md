# Provider Latency Audit (measurement-only)

This document captures the first pass of the provider-latency audit. It
introduces only measurement; no caching, fallback, or call-ordering
behavior changed. The instrumentation lives behind `RouterMetrics.enabled`
and is opt-in.

## Instrumentation

`DataRouter` now optionally records every provider call into
`RouterMetrics.records` with:

- capability (`quote`, `candles`, `news`, `position`, `portfolio`,
  `account_summary`)
- symbol, timeframe, duration, extended_hours flag
- wall-clock elapsed milliseconds and the provider's reported `latency_ms`
- `cached` and `is_fallback` flags

Default behavior is unchanged: `RouterMetrics()` defaults to
`enabled=False`, so the recorder short-circuits and adds no overhead in
production code paths. The collector is enabled only by the audit script
and tests that explicitly opt in.

A small CLI exercises the four target flows:

```
python scripts/audit_provider_latency.py
```

It runs:

- `single_symbol`     — `analyze_with_router` for one held symbol (DEEP)
- `check_positions`   — `router.get_positions` plus per-symbol FAST analysis
- `portfolio_briefing`— `analyze_portfolio_with_router` (BRIEFING / DEEP)
- `premarket`         — `analyze_portfolio_with_router` (PREMARKET / DEEP)

Mock providers are used so the wall-clock numbers reflect *call counts and
ordering*, not real network latency.

## Findings

Across every flow, the dominant pattern is **the same `5 mins / 1 D /
extended_hours=True` candle window being fetched multiple times for the
same symbol within a single user-visible action**. The measurement
collector keys calls by
`(capability, symbol, timeframe, duration, extended_hours)`, so duplicates
are exact-match repeats with the same parameters.

### Single-symbol DEEP analysis (16 calls, 13 of them candles)

```
3x ('candles', '<SYMBOL>', '5 mins', '1 D', True)
2x ('candles', '<peer-1>', '5 mins', '1 D', True)
2x ('candles', '<peer-2>', '5 mins', '1 D', True)
```

Reading the call graph confirms the source of each duplicate:

1. `analyze_with_router` calls `router.get_candles(symbol, "5 mins", …)`
   directly to seed `data_status` (analysis.py:104).
2. The same call shape is then re-issued inside the multi-timeframe loop
   (analysis.py:117) for the `5m` timeframe alongside `15m`/`1H`/`daily`.
3. `analyze_sector_context` (analysis.py:123) calls
   `_symbol_move(symbol, router)` for the analyzed symbol itself plus
   each peer; `_symbol_move` issues yet another
   `router.get_candles(<sym>, "5 mins", extended_hours=True)`
   (sector.py:91), so the analyzed symbol's primary 5-min window is hit
   a third time, and each peer's primary 5-min window is hit twice (once
   as a peer, once as a sector member when the symbol overlaps).

### Portfolio / premarket / check_positions flows (24 candle calls each)

The portfolio flows iterate `analyze_with_router` per held position. Each
held symbol therefore triggers the three duplicates above. When a held
symbol is also a peer/sector member of another held symbol (e.g. INTC
and MU both live in the `semiconductors_and_ai` cluster), peer-side calls
hit the same `(symbol, "5 mins", "1 D", True)` shape **once per held
position that lists the symbol as a peer**, so the actual repetition rises
to 4× for those symbols:

```
4x ('candles', 'INTC', '5 mins', '1 D', True)
4x ('candles', 'MU',   '5 mins', '1 D', True)
3x ('candles', 'SMH',  '5 mins', '1 D', True)
3x ('candles', 'SOXX', '5 mins', '1 D', True)
```

`get_positions` is correctly called once per portfolio flow. `get_news`
and `get_position` are not duplicated in any flow. `get_quote` is also
not duplicated within a single-symbol analysis (the `quote` provider is
called once per `analyze_with_router` invocation), but it is called once
per peer inside `_watchlist_item` (sector.py:82) — that path is exercised
by `analyze_watchlist`, not by the four target flows, so we leave it for
a later pass.

### Other observations

- `analyze_with_router` calls `analyze_candles(candles.data)` and then
  `analyze_multi_timeframe(candle_sets)` — the second already contains a
  re-fetched `5m` candle set, so the 5-min candle data is also redundantly
  parsed (this is computation, not a provider call, but it is the same
  redundancy at the next layer).
- Sector context fetches peers and sector members separately, but both
  arrive at `_symbol_move` and both re-key into the same 5-min window.
  Within a sector context build, every distinct peer/sector entry causes
  exactly one candle call; the duplicate count comes from the sector
  context being rebuilt per held symbol in the portfolio flows.

## Proposed minimal fix (not yet applied)

The smallest, lowest-risk change that removes the dominant duplication:

1. **Per-analysis 5-min candle reuse.** In `analyze_with_router`, drop
   the standalone `router.get_candles(symbol, "5 mins", extended_hours=True)`
   on line 104 and instead reuse `candle_sets["5m"]` (which the
   multi-timeframe loop already fetches). This removes one duplicate per
   analyzed symbol in every flow without changing any output, because the
   request parameters are identical.

2. **Optional per-flow request cache.** Wrap the router with a short-lived
   in-memory cache keyed by
   `(capability, symbol, timeframe, duration, extended_hours)`, scoped to
   one user-visible action. The portfolio flows would build it once per
   `analyze_portfolio_with_router` call so peer/sector lookups across
   different held symbols reuse the same `(symbol, "5 mins", "1 D", True)`
   ProviderResult. Implementation can be a thin `CachingDataRouter`
   decorator that holds a dict, defers to the wrapped router on miss,
   and is dropped at the end of the action so freshness semantics stay
   per-action and we never serve stale data across user requests.

Step 1 alone removes the 3× → 2× collapse for the analyzed symbol in
single-symbol analysis. Step 2 collapses the remaining peer/sector
duplicates and would bring `portfolio_briefing` from 31 calls down to
roughly 17 (1 portfolio + 2×{quote,position,news} + 12 distinct candle
shapes across the held set). Both are mechanically safe because the
duplicated call shapes are byte-identical: the cached value would be
indistinguishable from a re-fetched value within the same action.

Behavior changes (caching, request coalescing) are deferred; this commit
only adds measurement and the audit script so the proposal can be
validated against real configured-provider runs before any code path
caches results.
