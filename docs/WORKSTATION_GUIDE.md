# AI Market Intelligence Workstation

## Purpose

Build a personal AI market intelligence workstation.

This is not an automated trading bot. The system helps the user ask short
natural-language questions about stocks, held positions, non-held watchlist
symbols, market moves, news, candles, risk, and possible scenarios.

The system may analyze, warn, compare, explain, and give practical
risk-aware guidance. It must never place, modify, or cancel orders.

## Advisory-Only Disclaimer

This project is for personal market analysis and decision support only. It is
not financial advice, a trading system, or an order-execution bot.

The software must never place, modify, cancel, or recommend executable orders.
The final trading decision always remains with the user. Broker integrations
must stay read-only.

## Quick Start

Create a virtual environment and install the package:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

Install optional IBKR support when using Interactive Brokers Gateway:

```bash
pip install -e ".[ibkr]"
```

Run tests:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v
```

Try deterministic mock mode:

```bash
python -m ai_market_workstation.cli ask "Analyze DRAM" --providers mock
python -m ai_market_workstation.cli ask "Check my positions" --providers mock
```

Use configured providers after local provider setup:

```bash
python -m ai_market_workstation.cli ask "Analyze DRAM" --providers configured
python -m ai_market_workstation.cli ask "Should I worry about my positions?" --providers configured
```

## Provider Setup

### IBKR Gateway

IBKR usage is read-only and local. Configure IB Gateway or Trader Workstation
for API access before using configured providers:

- enable read-only API access
- keep the API host local, preferably `127.0.0.1`
- use the live or paper socket port configured in `config/providers.yaml`
- do not enable API trading permissions for this project
- do not add order-capable wrappers or tools

The default config expects local IBKR access and labels delayed/realtime quality
according to the provider result. If IBKR is unavailable, configured mode should
degrade explicitly instead of substituting mock account data.

### Finnhub

Finnhub is used for company/news data. Set `FINNHUB_API_KEY` in your shell,
secret manager, or local runtime environment. Do not commit API keys to this
repository. `config/providers.yaml` should contain environment variable names,
not secret values.

## MCP And Conversational Setup

The preferred conversational integration is the local MCP server:

```bash
python -m ai_market_workstation.mcp_server
```

Register the MCP server in Codex or another MCP client using the examples in
`docs/MCP_INTEGRATION.md`. Replace `<absolute-path-to-repo>` with your local
clone path in user-global client configuration, not in committed project files.

The repo also includes a Codex skill template at:

```text
docs/templates/codex-market-workstation-skill/SKILL.md
```

Install that template into your user-global Codex skills directory when you want
Codex to automatically route stock, portfolio, quote, premarket, after-hours,
PnL, and held-position risk questions to the MCP tools.

After MCP tools or the skill template change, run:

```bash
scripts/sync-codex-skill
```

The helper updates the installed skill and validates the
`ai_market_workstation` `enabled_tools` list in `~/.codex/config.toml`, so Codex
does not hide newly added tools. Restart Codex after the helper succeeds.

## Privacy And Security

This workstation can expose private financial information in local output,
including holdings, position size, average cost, market value, PnL, provider
limitations, and broker availability.

Do not commit:

- `.env` or `.env.*` files
- API keys or tokens
- broker credentials
- account numbers or account IDs
- local MCP client configs with private paths or environment values
- logs, SQLite databases, caches, or generated provider snapshots
- screenshots or copied outputs containing real portfolio data

Before publishing or sharing, run a privacy scan for local usernames, absolute
paths, work emails, broker account identifiers, and committed secrets.

## Core User Experience

The user should be able to ask short questions like:

    Analyze INTC today
    Should I be worried about MU?
    Check my semiconductor positions
    Why is SNDK dropping?
    Is this a real reversal or just noise?
    What changed in IREN today?
    What should I watch before market open?

The user should not need long prompts, complex flags, or technical commands.

The system should infer intent, gather data, analyze it, and return a clear
answer. CLI is the first interaction layer, but the architecture must also
support future Codex agents, internal tools, and conversational workflows.

Codex and CLI natural-language usage is intentionally thin. It routes short
prompts to the existing engine and preserves the engine's freshness,
confidence, explainability, and safety disclosures. See
`docs/CODEX_USAGE.md` and `docs/CODEX_INTERACTION_LAYER.md`.

## Held And Non-Held Symbols

The system must support both held positions and non-held symbols.

For held symbols, answers must adapt to the user's actual position context:

- Quantity
- Average cost
- Current estimated PnL
- Distance from key levels
- Profit-at-risk framing
- Concentration and correlation exposure

For non-held symbols, the system must not require portfolio context. It should
analyze the symbol as a watchlist, opportunity, setup quality, or risk review.

A user with a large unrealized gain should receive different analysis than a
user considering a new entry.

## Advisory Guidance

The system is allowed to give useful, practical, risk-aware guidance. It should
not be useless, vague, or overly generic.

Allowed language:

    Risk is elevated below X.
    I would be more concerned if X breaks with volume.
    The current setup favors caution because...
    A recovery above X would reduce concern.
    For an existing profitable position, the main risk is giving back gains.

Forbidden language:

    Buy now.
    Sell now.
    Place an order.
    Set this stop order.

The final trading decision always remains with the user.

## System Identity

The system is an AI Market Intelligence Workstation.

It combines:

- Portfolio context
- Watchlist and non-held symbol context
- Market price data
- Historical candles
- Extended-hours data
- News
- Broker news
- SEC filings
- Earnings and event calendar
- Analyst actions
- Sector and peer context
- Technical analysis
- Candlestick reversal patterns
- Volume analysis
- Market regime analysis
- Narrative intelligence
- Market memory
- Explainability
- Provider reliability tracking
- Confidence scoring
- Clear natural-language reasoning

## Safety Rules

Hard rules:

    NO order placement.
    NO order modification.
    NO order cancellation.
    NO automated trading.
    NO placeOrder.
    NO cancelOrder.
    NO reqGlobalCancel.
    NO exerciseOptions.
    NO withdrawals.
    NO transfers.
    NO funding actions.

The system may say:

    INTC is weakening below 116. A recovery above 120 with volume would reduce concern.

The system must not say:

    Sell INTC now.
    Buy MU now.
    Place a stop order at X.

## High-Level Architecture

    User question
        -> CLI or future agent tool
        -> Intent parser
        -> Symbol and watchlist resolver
        -> Analysis mode selector
        -> Portfolio context loader when symbol is held
        -> Data router
        -> Market data providers
        -> News and events providers
        -> Local cache
        -> Technical analysis engine
        -> Extended-hours intelligence engine
        -> News intelligence engine
        -> Narrative intelligence engine
        -> Watchlist intelligence engine
        -> Market memory engine
        -> Emotional/risk awareness engine
        -> Scenario engine
        -> Explainability engine
        -> Confidence engine
        -> Response formatter
        -> Safety guardrails
        -> Persistence

## Provider Strategy

The system must not depend on one data source.

Use a provider abstraction layer. The AI agent and analysis modules must not
call provider APIs directly. All access must go through the data router.

Primary provider roles:

| Area | Primary | Fallback |
|---|---|---|
| Portfolio | IBKR Gateway | SQLite snapshot / positions.yaml |
| Historical candles | IBKR Gateway | Yahoo / cache |
| Realtime quote | IBKR subscription if available | IBKR delayed / Finnhub / Yahoo |
| Delayed quote | IBKR | Yahoo |
| News | Finnhub | IBKR News / Yahoo / RSS |
| Broker news | IBKR News | Finnhub / Yahoo |
| SEC filings | Finnhub / SEC | cache |
| Sector ETFs | IBKR / Yahoo | cache |
| Fundamentals | Finnhub | Yahoo |
| Earnings calendar | Finnhub | Yahoo / cache |

The router should prefer cache, delayed data, and cheaper providers when the
confidence impact is acceptable. Premium or realtime providers should be used
intelligently and not unnecessarily.

## IBKR Integration

Use IB Gateway whenever possible.

IBKR is used for:

- Account summary
- Positions
- Average cost
- Unrealized PnL
- Historical candles
- Delayed or realtime quotes depending on subscriptions
- Optional IBKR news if available

Expected Gateway configuration:

    Read-Only API: enabled
    Socket port: 4001 for live
    Trusted connection: localhost only where possible
    Trading permissions: disabled for API user

The system must work even when IB Gateway is unavailable. If IBKR is
unavailable, use degraded mode and disclose the limitation clearly.

## Finnhub Integration

Finnhub should be used mainly for:

- Company news
- Market news
- Earnings calendar
- Recommendation trends
- SEC filings metadata
- Fundamentals
- Websocket quotes where useful

Finnhub Free is acceptable for the first version, especially for news and
fundamentals. Do not rely on Finnhub as the only source of candles.

## Yahoo Fallback

Yahoo is a fallback provider, not the main source.

Use it for:

- Emergency price data
- Candles when IBKR is unavailable
- Basic quote fallback
- Sector ETF fallback
- Backup news where available

The system must label Yahoo data as fallback or unofficial.

## Local Cache

Use SQLite as the system memory.

The cache should store:

- Quotes
- Candles
- News headlines
- News articles
- SEC filings metadata
- Earnings and events
- Portfolio snapshots
- Provider health status
- Provider disagreement observations
- Data provenance
- Analysis results
- Previous answers
- Previous confidence scores
- Post-analysis outcomes
- Recurring market narratives
- Earnings reactions
- Pattern success/failure observations

The system should never crash only because one provider is down.

## Data Truthfulness

Every answer must clearly show:

- Whether price data is realtime, delayed, cached, stale, historical only, or unavailable
- Whether news is fresh
- Whether volume is reliable
- Whether extended-hours data is available
- What data limitations reduced confidence

Never hide delayed, cached, stale, or incomplete data.

## Data Freshness Model

Every piece of data must include freshness metadata.

Allowed freshness states:

    realtime
    delayed
    recent_cache
    stale_cache
    historical_only
    unavailable

The final answer must mention freshness when it affects confidence.

Example:

    Price data: IBKR delayed, updated 15 minutes ago
    News data: Finnhub, updated 2 minutes ago
    Portfolio data: IBKR snapshot, updated 1 hour ago

## Unified Data Router

The AI agent and analysis engines must not call provider APIs directly.

All access must go through the data router.

Required logical functions:

    get_quote(symbol)
    get_candles(symbol, timeframe, extended_hours=True)
    get_news(symbol)
    get_ibkr_news(symbol)
    get_filings(symbol)
    get_events(symbol)
    get_sector_context(symbol)
    get_peer_context(symbol)
    get_position(symbol)
    get_portfolio()
    get_data_status(symbol)

The router must record provenance:

- Exact providers used
- Provider timestamps
- Freshness
- Fallback chain
- Cached vs live source
- Confidence impact per provider

## Symbol Context

The system must understand relationships between symbols.

For semiconductor analysis, include:

- INTC
- MU
- SNDK
- NVDA
- AMD
- IREN
- DRAM
- SOXX
- SMH
- SOXL
- QQQ
- SPY

When analyzing one stock, also analyze:

- Its sector
- Its peers
- Relevant ETFs
- Broad market direction
- Related narratives
- Correlated portfolio exposure when held

## Technical Analysis Engine

The technical engine should support:

Price structure:

- Higher highs
- Higher lows
- Lower highs
- Lower lows
- Breakout
- Failed breakout
- Breakdown
- Retest
- Support loss
- Resistance rejection

Indicators:

- ATR
- RSI
- MACD
- Moving averages
- VWAP where available
- Relative volume
- Volume trend
- Gap size

Candlestick patterns:

- Doji
- Hammer
- Inverted hammer
- Shooting star
- Engulfing candle
- Morning star
- Evening star
- Long upper wick
- Long lower wick
- Inside bar
- Outside bar
- Gap up
- Gap down

A reversal pattern is stronger when confirmed by:

- Location near support or resistance
- Volume
- Sector confirmation
- Multiple timeframe alignment
- News catalyst
- Failed continuation

## Multi-Timeframe Analysis

Analyze multiple timeframes:

    1D
    4H
    1H
    15m
    5m
    1m when needed

The system should detect alignment or contradiction.

Example:

    Daily trend is still bullish, but the 15m structure is weakening.

## News Intelligence Engine

The news engine should not just list headlines.

It must classify and score news.

Classifications:

    company_specific
    sector
    macro
    earnings
    analyst_action
    sec_filing
    product
    legal
    rumor
    low_relevance

Impact levels:

    high
    medium
    low
    unknown

Reliability levels:

    official
    high
    medium
    low
    speculative

The system must deduplicate repeated news across providers.

## Narrative Intelligence Engine

The system should detect and track narratives such as:

- AI infrastructure boom
- Memory recovery cycle
- Semiconductor weakness
- Risk-off rotation
- China export fears
- Rate-cut optimism
- Earnings panic

The narrative engine should connect:

- News
- Sector movement
- Price action
- Volatility
- Volume

The goal is contextual market reasoning, not only technical indicators.

## Extended-Hours Intelligence Engine

The system should support explicit premarket and after-hours analysis:

- Overnight gaps
- Premarket volume
- After-hours reactions
- Overnight support/resistance
- Earnings reactions
- Overnight narrative shifts
- Significance scoring for gaps and overnight moves

## Event Calendar

Track:

- Earnings dates
- Ex-dividend dates
- Investor days
- Analyst days
- CPI
- Fed decisions
- Fed speeches
- Major tech earnings
- Semiconductor-specific events
- Sector catalysts

Example:

    Confidence is lower because earnings are tomorrow after close.

## Market Regime And Emotional/Risk Awareness

Classify the market environment:

    risk_on
    risk_off
    broad_market_selloff
    sector_specific_selloff
    semiconductor_weakness
    earnings_reaction
    low_volume_noise
    panic_selling
    short_squeeze
    rotation_out_of_growth

Also detect:

- Panic selling
- Emotionally driven volatility
- Exaggerated intraday fear
- Weak bounce behavior
- Overextended momentum

The system should explain psychological market behavior where relevant.

## Portfolio Risk Engine

Detect:

- Concentration in one sector
- Correlated positions
- Exposure to leveraged ETFs
- Same-theme exposure
- Large unrealized profits
- Large unrealized losses
- Earnings clustering
- News clustering

Example:

    INTC, MU, SNDK, DRAM, and SOXL are not five independent risks. They are one large semiconductor exposure.

## Scenario Engine

Each analysis should include:

    Bullish scenario
    Bearish scenario
    Base case
    What would change the view

Example:

    Bullish scenario:
    The stock reclaims 120 with rising volume and SOXX stabilizes.

    Bearish scenario:
    The stock loses 116 and fails to recover while semiconductor ETFs keep falling.

    Base case:
    Volatile consolidation after a sharp drop.

    What would change the view:
    A strong reclaim of VWAP and sector recovery would reduce concern.

## Contradiction Detection

The system must actively search for contradictions.

Examples:

    Price is bearish, but news is neutral.
    Sector is weak, but the stock is holding support.
    Stock is rising, but volume is weak.
    Short-term chart is bullish, but daily trend is bearish.

Contradictions must reduce confidence.

## Analysis Modes

Fast Mode:

- Quick risk-oriented answer
- Minimal latency
- Concise response
- Uses cache, delayed data, and cheaper providers when acceptable

Deep Mode:

- Full multi-timeframe analysis
- Narrative intelligence
- Contradiction analysis
- Scenario expansion
- Market memory retrieval
- Richer explainability

## First Implementation Constraint

The first implementation must stay small.

Phase 1 creates architecture, interfaces, configs, documentation, stubs, mocked
providers, SQLite schema planning, safety guardrails, and CLI skeleton only.
Advanced engines are added in later phases.

The first commit is documentation/config only.

## MVP Scope

The first runtime MVP should support:

- CLI interaction
- Advisory-only safety guardrails
- Provider interfaces
- Mocked providers
- SQLite schema and provenance planning
- Held vs non-held branching
- Explicit data quality disclosure
- Fast/Deep mode placeholders

Real IBKR, Finnhub, Yahoo, extended-hours intelligence, watchlist intelligence,
narrative intelligence, market memory, and outcome tracking are added in later
phases.

## Development Instructions For Codex

Before writing runtime code:

1. Read this README fully.
2. Read all files under docs and config.
3. Confirm module boundaries.
4. Implement safety guardrails before IBKR integration.
5. Implement provider interfaces before concrete providers.
6. Implement IBKR in read-only mode only.
7. Implement SQLite cache early.
8. Add tests for fallback behavior.
9. Add tests proving no order functions are used.
10. Keep the system modular.

Never add order placement support.

Never add hidden trading capability.

Never call IBKR order APIs.

## Design Principle

This system is not trying to predict the future with certainty.

It is trying to improve decision quality by combining:

- Fresh data
- Market context
- News context
- Technical structure
- Portfolio exposure
- Watchlist context
- Risk scenarios
- Narrative context
- Market memory
- Confidence scoring
- Explainability

The system should be honest, useful, cautious, and explainable.
