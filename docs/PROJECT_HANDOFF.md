# Project Handoff

Last updated: 2026-05-13

This document is for future Codex/Claude sessions that need to regain project
context quickly without replaying the full implementation history.

## Current Project Goal

AI Market Intelligence Workstation is a personal, CLI-first market intelligence
tool. It helps answer short natural-language questions about held positions,
watchlist symbols, market moves, news, candles, extended-hours behavior,
technical structure, confidence, and risk.

It is not an automated trading bot. It must never place, modify, cancel, or
recommend executable orders.

The current near-term goal is a conservative workstation v1:

- engine remains the source of truth
- responses are practical but advisory-only
- data freshness and limitations are explicit
- confidence remains conservative
- held and non-held symbols are handled correctly
- live configured providers work without hiding degraded/fallback states

## Current Architecture

High-level flow:

```text
User prompt / CLI command
  -> thin interaction layer or direct CLI command
  -> AnalysisRequest
  -> analyze_with_mocks or analyze_with_configured_providers
  -> analyze_with_router
  -> DataRouter
  -> providers and cache/fallbacks
  -> analysis engines
  -> confidence engine
  -> explainability engine
  -> response.format_analysis
  -> safety.assert_safe_response
```

Primary modules:

- `cli.py`: command entrypoint for `analyze`, `watchlist`, `ibkr`, and `ask`.
- `interaction.py`: thin natural-language routing layer. It parses intent,
  symbols, and Fast/Deep mode only.
- `analysis.py`: orchestrates provider data, technicals, news, sector context,
  extended-hours, narratives, memory, confidence, explainability, and sections.
- `router.py`: single data access boundary for quotes, candles, news, positions,
  account summary, health, fallback, freshness, and provenance.
- `providers/`: read-only provider implementations and mocks.
- `technical/`: TA-1 technical analysis package.
- `confidence.py`: conservative confidence scoring and caps.
- `response.py`: formatted response output with safety validation.
- `safety.py`: advisory-only guardrails and forbidden API/name checks.
- `market_session.py`: America/New_York session and freshness handling.
- `news.py`, `sector.py`, `taxonomy.py`, `narratives.py`, `memory.py`,
  `explainability.py`, `contradictions.py`: deterministic context engines.

Important boundary: provider access must go through `DataRouter`. Natural
language, CLI, Codex, and future wrappers must not call providers directly.

## Latest Stable State

Latest stable commit at this handoff:

```text
d57319d feat: add thin natural-language interaction layer
```

Most recent full regression result before this handoff:

```text
Ran 184 tests
OK
```

Live configured validation has been run with IBKR/Finnhub/Yahoo configured for:

- `Analyze DRAM`
- `Should I worry about IREN?`
- `What happened to INTC today?`
- `Quick read on MU`
- `Check my positions`

The interaction layer preserved the engine path and did not add independent
market reasoning.

## Key Commits

Recent important commits:

- `d57319d feat: add thin natural-language interaction layer`
  - Added `docs/CODEX_USAGE.md`, `docs/CODEX_INTERACTION_LAYER.md`,
    `interaction.py`, `ask` CLI command, and interaction tests.
  - Natural-language usage now routes to the existing engine.

- `11307a6 fix: harden TA-1 levels and engulfing`
  - Added volatility-aware level filtering and support/resistance
    reclassification relative to latest close.
  - Capped noisy levels.
  - Added meaningful body-size guard for engulfing patterns.

- `6bdb6d6 feat: add multi-timeframe technical analysis engine (TA-1)`
  - Added the `technical/` package, indicators, patterns, levels,
    confirmation logic, multi-timeframe analysis, and tests.

- `7d3a86b fix: enforce safety gate at engine layer and add combined confidence cap`
  - Strengthened safety validation and confidence cap behavior.

- `d44a7d0 fix: harden session and freshness handling`
  - Added first-class market session logic, timestamp normalization, and
    age-aware freshness.

- `d4b15f1 fix: harden degraded portfolio and diagnostics`
  - Prevented configured degraded mode from using mock portfolio data.
  - Improved diagnostic error handling.

- `a7a3b25 fix: suppress provider noise and tighten narratives`
  - Prevented raw provider errors from leaking into user-facing output.
  - Tightened secondary narrative thresholds.

- `7070f63 feat: add phase 5 narrative memory intelligence`
  - Added narrative detection v1, market memory v1, outcome context, taxonomy
    improvements, and news-quality scoring.

- `4a34ad4 feat: add phase 4 market context intelligence`
  - Added sector/peer context, watchlist intelligence, extended-hours
    intelligence, better news relevance, and contradiction detection.

## What Is Implemented

Implemented capabilities:

- Project scaffolding, typed contracts, provider interfaces, and mocks.
- Read-only IBKR provider through local IB Gateway.
- Finnhub company/news provider.
- Yahoo quote/candle fallback.
- Router-managed fallback, freshness, provenance, and degraded modes.
- Held and non-held symbol branching.
- Position context with quantity, average cost, estimated PnL when available,
  profit-at-risk framing, concentration, and cluster fields.
- Data truthfulness disclosures:
  - provider names
  - delayed/realtime/cached/stale/fallback labels
  - quote vs candle consistency
  - current market session
  - extended-hours quote/candle availability separation
- Basic and multi-timeframe technical analysis.
- Extended-hours analysis.
- News relevance and quality scoring.
- Sector, peer, taxonomy, and watchlist context.
- Narrative intelligence v1.
- Market memory and outcome context v1.
- Confidence scoring with caps and penalties.
- Explainability sections:
  - why the interpretation fits
  - why it may be wrong
  - contradictions
  - missing data
  - freshness impact
  - confidence effects
- Thin natural-language `ask` command.
- Safety tests and forbidden output/API checks.

## What Is Intentionally Deferred

Deferred by design:

- Autonomous agents.
- Background jobs.
- Autonomous monitoring.
- Trading/order actions.
- Strategy engines.
- Portfolio optimization.
- Web UI.
- TA-2 advanced pattern intelligence.
- New providers beyond current IBKR/Finnhub/Yahoo/cached/mock paths.
- Alternative confidence systems.
- Independent Codex/LLM market reasoning outside the engine.
- Direct provider access from Codex or interaction wrappers.

## TA-1 Included Scope

TA-1 is implemented as a conservative technical-analysis foundation.

Package:

```text
src/ai_market_workstation/technical/
  __init__.py
  models.py
  indicators.py
  patterns.py
  levels.py
  confirmation.py
  mtf.py
```

TA-1 includes:

- Backward-compatible `analyze_candles()`.
- `analyze_multi_timeframe()`.
- Frozen dataclasses for indicators, patterns, levels, timeframe analysis,
  alignment, confirmation, and technical result.
- Indicators:
  - SMA 20/50/200
  - EMA 9/21
  - RSI 14
  - ATR 14
  - VWAP
  - relative volume
  - volatility state
- Timeframes:
  - daily
  - 1H
  - 15m
  - 5m
- Alignment:
  - aligned
  - mixed
  - contradictory
- Patterns:
  - bullish engulfing
  - bearish engulfing
  - hammer
  - shooting star
  - doji
  - long upper wick rejection
  - long lower wick rejection
  - gap up/down reversal
  - failed breakout
  - failed breakdown
- Support/resistance v1:
  - swing highs/lows
  - repeated touches
  - overnight levels
  - premarket levels
  - ATR/volatility-aware distance filtering
  - support/resistance reclassification relative to latest close
  - useful level count cap
- Confirmation scoring:
  - volume-confirmed signal boost
  - multiple-signal boost
  - multi-timeframe alignment boost
  - low-volume reversal penalty
  - single-candle pattern penalty
  - contradiction penalty

TA-1 was validated against live configured outputs for DRAM, IREN, INTC, and MU,
plus deterministic false-positive fixtures.

## What TA-2 Means

TA-2 means advanced technical pattern intelligence beyond the TA-1 foundation.

Deferred TA-2 examples:

- morning/evening star
- hanging man and spinning top context
- climactic volume reversal
- exhaustion candles
- bull/bear flags
- volatility squeeze/compression
- higher-low/lower-high sequences
- trend pullback continuation
- reclaim after breakdown / rejection from resistance
- volume-aware levels
- advanced pattern reliability weighting
- volatility-regime branching
- complex TA/narrative coupling
- 4H timeframe

## Why TA-2 Was Deferred

TA-2 was deferred to protect the workstation from false positives and unstable
confidence behavior.

The main reasons:

- advanced patterns require threshold calibration against real outputs
- continuation patterns overfire in choppy markets
- volume-aware levels require reliable volume distributions
- 4H provider reliability is not yet validated
- narrative/TA coupling should wait until both systems are stable separately
- confidence should remain conservative until TA-1 has real usage history

TA-2 entry criteria from the original plan:

- TA-1 runs for at least one week with stable outputs
- repeated live checks do not show false-positive pattern overfiring
- confidence remains stable under multi-timeframe contradictions
- deterministic fixtures remain reproducible

Some early planning notes lived outside this repository. Do not commit local
scratchpad paths or private planning files into the project history.

## Current Usage Commands

Set up the environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[ibkr]"
source ~/.zshrc
```

Natural-language interaction:

```bash
.venv/bin/python -m ai_market_workstation.cli ask "Analyze DRAM" --providers configured
.venv/bin/python -m ai_market_workstation.cli ask "Should I worry about IREN?" --providers configured
.venv/bin/python -m ai_market_workstation.cli ask "What happened to INTC today?" --providers configured
.venv/bin/python -m ai_market_workstation.cli ask "Quick read on MU" --providers configured
.venv/bin/python -m ai_market_workstation.cli ask "Check my positions" --providers configured
```

Show internal routing:

```bash
.venv/bin/python -m ai_market_workstation.cli ask "Analyze DRAM" --providers configured --show-engine-path
```

Follow-up prompt with explicit context:

```bash
.venv/bin/python -m ai_market_workstation.cli ask "Is this breakdown dangerous or noise?" --context-symbol INTC --providers configured
```

Mock mode:

```bash
.venv/bin/python -m ai_market_workstation.cli ask "Analyze DRAM" --providers mock
.venv/bin/python -m ai_market_workstation.cli ask "Check my positions" --providers mock
```

Direct analysis still works:

```bash
.venv/bin/python -m ai_market_workstation.cli analyze INTC --providers configured --mode deep
.venv/bin/python -m ai_market_workstation.cli watchlist INTC MU DRAM IREN --providers configured
```

IBKR read-only checks:

```bash
.venv/bin/python -m ai_market_workstation.cli ibkr health
.venv/bin/python -m ai_market_workstation.cli ibkr positions
.venv/bin/python -m ai_market_workstation.cli ibkr snapshot INTC
.venv/bin/python -m ai_market_workstation.cli ibkr candles INTC --timeframe "5 mins" --duration "1 D"
```

Tests:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## Safety Rules

Hard rules:

- No order placement.
- No order modification.
- No order cancellation.
- No automated trading.
- No withdrawals, transfers, or funding actions.
- No `placeOrder`.
- No `cancelOrder`.
- No `reqGlobalCancel`.
- No `exerciseOptions`.
- No executable trading instructions in output.

Allowed advisory language:

- risk is elevated below a level
- concern would increase if support breaks with volume
- recovery above a level would reduce concern
- the current setup favors caution because of incomplete confirmation
- for a profitable held position, the main risk is giving back open gains

Forbidden output examples:

- buy now
- sell now
- buy shares
- sell the position
- enter here
- exit here
- stop loss at
- place an order

Safety validation occurs at the engine and response formatter boundary. The
interaction layer must not bypass it.

## Provider Setup Assumptions

IBKR:

- IB Gateway is local.
- Host should be `127.0.0.1` or another localhost alias.
- Live port is expected to be `4001` unless config overrides it.
- Read-only API should be enabled.
- `ib_insync` is an optional project dependency: `pip install -e ".[ibkr]"`.
- The provider must not expose order APIs.

Finnhub:

- `FINNHUB_API_KEY` should be available in the shell environment or configured
  through `config/providers.yaml`.
- Current implementation uses Finnhub for company/news endpoints.

Yahoo:

- Used as fallback/unofficial quote/candle data.
- Output must label Yahoo fallback/unofficial data and confidence penalties.

Mock:

- Used for deterministic tests and smoke checks.
- Mock portfolio must never be used in configured degraded mode.

## Validation Status

Recent validation passed:

- full unit suite: 184 tests passing
- live configured `ask` examples worked
- held-position context preserved for configured portfolio examples
- non-held watchlist framing preserved for configured symbol examples
- IBKR positions endpoint returned broker portfolio rows in local validation
- placeholder zero market value/PnL from IBKR positions is labeled unavailable
- data freshness and quote/candle consistency disclosures are visible
- confidence caps and "why confidence is not higher" are visible
- raw provider errors are sanitized
- safety tests block forbidden advisory and order language
- TA-1 support/resistance and engulfing blockers remain fixed

## Known Alpha Limitations

Known limitations:

- Fast/Deep inference is keyword-based.
- The interaction layer does not maintain conversation memory; follow-up prompts
  need explicit `--context-symbol`.
- Positions output reports provider fields only; if IBKR returns placeholder
  zero market value/PnL, it labels them unavailable rather than estimating them.
- Some live provider fields can be delayed or historical-only depending on
  subscriptions and session timing.
- TA-1 is intentionally conservative and does not include TA-2 advanced
  continuation or exhaustion patterns.
- News quality is deterministic and can still require tuning from real headlines.
- Market memory v1 is explanatory context, not prediction.
- No autonomous monitoring, scheduling, alerting, or background data gathering.
- No web UI.

## Recommended Next Steps After Real Usage

After several real market sessions:

1. Review saved or copied live outputs for false positives, especially TA
   reversal signals and narrative detection.
2. Track whether TA-1 support/resistance levels remain useful and not too dense.
3. Review news relevance on real Finnhub headlines and tighten source/clickbait
   weights if needed.
4. Validate held-position PnL behavior when IBKR provides actual market value
   and unrealized PnL fields.
5. Add a small operator-facing validation command if repeated checks become
   tedious.
6. Consider TA-2 only after TA-1 remains stable across at least one week of
   live use.
7. If adding Codex/Claude wrappers later, keep them thin and require them to
   call the existing `ask` or engine path without independent market reasoning.
8. Add persistence/outcome review workflows only after manual usage clarifies
   which outcomes are worth tracking.
