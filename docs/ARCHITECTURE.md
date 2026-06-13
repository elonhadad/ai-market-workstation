# Architecture

## Main Components

- CLI interaction layer
- Future Codex agent and internal tool layer
- Intent Parser
- Symbol and Watchlist Resolver
- Analysis Mode Selector
- Portfolio Context Loader
- Data Router
- Provider Layer
- SQLite Cache and Market Memory
- Technical Analysis Engine
- Extended-Hours Intelligence Engine
- News Intelligence Engine
- Narrative Intelligence Engine
- Watchlist Intelligence Engine
- Market Memory Engine
- Emotional/Risk Awareness Engine
- Portfolio Risk Engine
- Scenario Engine
- Explainability Engine
- Confidence Engine
- Response Formatter
- Safety Guardrails
- Persistence

## Key Rule

The agent, CLI, analysis engines, and response formatter must never call raw
provider APIs directly.

All data must flow through the Data Router.

## Core Flow

    User question
        -> CLI or future agent tool
        -> Intent parser
        -> Symbol/watchlist resolver
        -> Mode selector
        -> Portfolio context loader when symbol is held
        -> Data router
        -> Providers and cache
        -> Analysis engines
        -> Explainability engine
        -> Confidence engine
        -> Response formatter
        -> Safety validator
        -> Persistence

## Held And Non-Held Symbols

The system supports both held positions and non-held symbols.

Held symbols use portfolio personalization:

- Quantity
- Average cost
- Estimated PnL
- Distance from key levels
- Profit-at-risk framing
- Concentration and correlation exposure

Non-held symbols do not require portfolio context. They are analyzed as
watchlist, opportunity, setup quality, or risk reviews.

## Module Map

### CLI

Accepts short natural-language prompts, optional analysis mode, and optional
risk profile. Prints Fast Mode or Deep Mode responses.

The implemented Codex/CLI interaction layer is intentionally thin:

    prompt
        -> interaction.route_query
        -> AnalysisRequest or DataRouter.get_positions
        -> existing engine/formatter/safety path

It must not add independent market reasoning, confidence scoring, strategy
logic, autonomous monitoring, or provider access outside the router.

### Intent

Detects:

- Symbol analysis
- Watchlist scan
- Why-move request
- Premarket or after-hours check
- Portfolio risk check
- Market prep
- Unknown intent

### Symbols

Resolves:

- Tickers
- Groups
- Watchlists
- Peer sets
- Sector ETFs
- Market context symbols
- Correlated risk clusters

Phase 5 introduces a more precise taxonomy layer. Symbols are grouped by
business and market narrative exposure, not broad labels alone. Examples:

- Bitcoin infrastructure / HPC compute
- Memory semiconductors
- AI compute semiconductors
- Consumer payments
- Cloud software

Sector and peer intelligence should use this taxonomy before falling back to
generic market context.

### Portfolio

Loads held-position context when available. If a symbol is not held, marks it
as non-held without failing analysis.

### Router

The only module allowed to access providers and cache. It handles:

- Fallback routing
- Cost-aware routing
- Provider reliability-aware routing
- Freshness metadata
- Provenance capture
- Provider disagreement tracking
- Degraded mode

### Providers

Expected providers:

- IBKR Provider
- Finnhub Provider
- Yahoo Provider
- SEC Provider
- Cache Provider
- Mock Provider for tests and local smoke runs

IBKR must be read-only and expose no order API wrappers.

### Storage

Owns SQLite migrations and repositories for:

- Market data cache
- Provider health
- Data provenance
- Portfolio snapshots
- Market memory
- Analysis outcomes
- Narrative history

### Analysis

Includes:

- Technical analysis
- Volume analysis
- Extended-hours intelligence
- News intelligence
- Sector and peer context
- Watchlist intelligence
- Emotional/risk awareness
- Narrative intelligence
- Market memory retrieval
- Scenario generation

Phase 5 v1 adds deterministic narrative detection, market memory retrieval, and
outcome context. These are used for explanation and confidence calibration, not
for autonomous prediction or trading actions.

### Explainability

First-class module that explains:

- Why the current interpretation fits
- Why the system may be wrong
- What contradicts the interpretation
- What data is missing
- How freshness affects confidence

### Confidence

Computes confidence from data freshness, technical alignment, volume, news,
sector context, position context when held, narrative alignment, market memory,
provider reliability, contradictions, and hard caps.

### Response

Formats Fast Mode and Deep Mode responses with explicit data quality disclosure.

### Safety

Blocks forbidden actions, scans for forbidden API usage, validates output
wording, and enforces advisory-only behavior.

### Agent Tools

Future Codex agents and internal skills/tools must call approved tool
interfaces only. They must not bypass the router, confidence engine,
provenance capture, persistence, or safety validator.

## Provider Layer

Providers should implement shared read-only interfaces and return a common
result envelope containing:

- Data
- Provider name
- Timestamp
- Freshness
- Latency
- Cost tier
- Cached vs live source
- Fallback chain
- Confidence impact
- Reliability score
- Provider disagreements
- Errors
- Raw payload reference

## Degraded Mode

The system must support degraded mode.

Examples:

- IBKR unavailable, use Yahoo, Finnhub, and cache.
- Realtime unavailable, use delayed data.
- News unavailable, continue with technical analysis but lower confidence.
- Portfolio unavailable, use last known snapshot for held symbols.
- Portfolio unavailable for non-held symbols, continue without portfolio context.

Degraded mode must be disclosed in the response.

## Data Status

Every response should know and disclose:

- Source
- Timestamp
- Freshness
- Whether price data is realtime, delayed, cached, stale, historical only, or unavailable
- Whether news is fresh
- Whether volume is reliable
- Whether extended-hours data is available
- Confidence impact

Never hide delayed, cached, stale, or incomplete data.

## Cost-Aware Routing

The router should prefer:

- Cache
- Delayed data
- Cheaper providers

when confidence impact is acceptable.

Premium or realtime providers should be used when freshness materially affects
answer quality, risk interpretation, or confidence.

## Future Agent Architecture

CLI is the first interaction layer. The architecture must also support:

- Codex agents
- Internal skills/tools
- Conversational workflows
- Future orchestration
- Future autonomous data gathering

Autonomous data gathering may refresh cache and memory. It must not trade or
generate executable order instructions.
