# Implementation Phases

## Approval Gate

The first commit is documentation/config only. After that commit, stop for
approval before writing runtime implementation code.

Do not add provider code, migrations, CLI code, runtime scaffolding, or tests in
the first commit.

## Phase 1

Create the small MVP foundation:

- Update README/docs/config.
- Add project scaffolding.
- Add safety guardrails.
- Add provider interfaces.
- Add SQLite schema/migrations.
- Add mocked providers.
- Add CLI skeleton.

Phase 1 runtime work starts only after the docs/config-only approval gate.

## Phase 2

Add IBKR read-only support:

- IBKR read-only provider
- Positions/account summary
- Historical candles
- Delayed quote
- Provider freshness/provenance

## Phase 3

Add first real market intelligence behavior:

- Finnhub news
- Yahoo fallback
- Basic technical analysis
- Basic confidence scoring
- Response formatter

## Phase 4

Expand context:

- Extended-hours analysis
- Sector/peer context
- Watchlist intelligence
- Deeper confidence penalties

## Phase 5

Add advanced intelligence:

- Narrative intelligence
- Market memory
- Outcome tracking
- Explainability improvements

## MVP Scope

MVP scope:

- CLI skeleton
- Advisory-only safety layer
- Typed provider interfaces
- Mock providers
- SQLite schema/migrations
- Provenance model
- Held vs non-held analysis branching
- Fast/Deep mode placeholders
- Basic response contract with explicit data quality disclosure

## Later Scope

Later scope:

- Real IBKR/Finnhub/Yahoo integrations
- Full technical analysis
- Extended-hours intelligence
- Watchlist intelligence
- Narrative intelligence
- Market memory
- Outcome tracking
- Rich explainability
- Future agent orchestration

## First Commit Contents

The first commit contains only documentation and config:

- `README.md`
- Existing `docs/*.md`
- Existing `config/*.yaml`
- `docs/MARKET_MEMORY.md`
- `docs/EXPLAINABILITY.md`
- `docs/IMPLEMENTATION_PHASES.md`
- `docs/EXAMPLE_RESPONSES.md`
- `config/analysis_modes.yaml`
- `config/confidence_caps.yaml`
- `config/narratives.yaml`

Commit message:

    docs: finalize workstation architecture and phased implementation plan
