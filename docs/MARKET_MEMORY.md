# Market Memory Engine

## Purpose

The Market Memory Engine gives the workstation historical context awareness and
better explainability over time.

It is not an automated prediction engine. It should not turn prior outcomes
into trading instructions.

## Persisted Memory

The system should persist:

- Previous analyses
- Previous confidence scores
- Post-analysis outcomes
- Recurring market narratives
- Earnings reactions
- Pattern success/failure observations

## Memory Tables

Planned SQLite tables:

- `market_memory_entries`
- `analysis_outcomes`
- `narrative_history`
- `earnings_reactions`
- `pattern_observations`

## Memory Retrieval Strategy

Fast Mode may retrieve:

- Recent high-confidence symbol memories
- Active narratives directly tied to the symbol or group

Deep Mode should retrieve:

- Recent symbol analyses
- Prior confidence scores
- Prior outcomes for comparable setups
- Recurring narratives for the symbol, group, and sector
- Comparable earnings reactions
- Pattern success/failure observations

## Narrative Persistence Rules

Persist a narrative only when supported by at least two evidence types:

- News
- Sector movement
- Price action
- Volatility
- Volume
- Filings
- Earnings/events

Narrative status values:

- active
- fading
- contradicted
- stale

## Outcome Tracking

Outcomes should be stored after enough time has passed to evaluate the prior
analysis horizon. Outcomes should be used for context and calibration, not for
automated trading.

## Phase 5 V1 Behavior

The first implementation uses a small market-memory store with deterministic
retrieval by symbol, taxonomy group, and explicitly global narrative tags.

The analysis response may show:

- Previous context
- Prior outcomes
- Recurring behavior
- Whether prior outcomes were confirmed, mixed, or partly confirmed

Memory is deliberately framed as historical context. It must not be presented
as a forecast or executable instruction.

## Explainability Use

Memory may support explanations like:

    A similar post-earnings gap faded last quarter when volume weakened, so the current rebound needs confirmation.

It must not produce commands like:

    Sell because this pattern failed last time.
