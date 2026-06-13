# Skills And Agent Design

## Goal

The user should ask short natural-language questions.

Codex and future agents should use internal skills/tools that perform the
complex work while preserving data routing, provenance, confidence scoring, and
safety guardrails.

## Required Skills

### Market Data Skill

Responsibilities:

- Get quote
- Get candles
- Get extended-hours data
- Report data freshness
- Report data provenance
- Use fallback providers

### Portfolio Skill

Responsibilities:

- Load IBKR positions
- Load average cost
- Load unrealized PnL
- Detect whether a symbol is held
- Fall back to cached portfolio snapshot
- Provide concentration and correlation exposure when available

### News Intelligence Skill

Responsibilities:

- Fetch news
- Fetch IBKR news if available
- Fetch filings
- Fetch events
- Deduplicate headlines
- Rank relevance
- Score impact
- Score reliability

### Technical Analysis Skill

Responsibilities:

- Analyze trend
- Analyze support and resistance
- Analyze volume
- Detect candlestick patterns
- Detect reversal attempts
- Detect failed breakouts

### Extended-Hours Skill

Responsibilities:

- Analyze premarket movement
- Analyze after-hours movement
- Detect overnight gaps
- Analyze overnight volume
- Identify overnight support/resistance
- Score gap and overnight move significance
- Detect earnings reactions and overnight narrative shifts

### Sector Context Skill

Responsibilities:

- Analyze ETFs
- Analyze peers
- Detect sector-wide moves
- Separate company-specific movement from sector movement

### Watchlist Intelligence Skill

Responsibilities:

- Identify strongest movers
- Identify weakest movers
- Detect unusual volume
- Detect potential reversals
- Detect sector divergence
- Identify highest portfolio risk
- Identify correlated risk clusters

### Narrative Intelligence Skill

Responsibilities:

- Detect active market narratives
- Track narrative strength
- Connect news, sector movement, price action, volatility, and volume
- Mark narratives as active, fading, contradicted, or stale

### Market Memory Skill

Responsibilities:

- Retrieve previous analyses
- Retrieve previous confidence scores
- Retrieve post-analysis outcomes
- Retrieve recurring narratives
- Retrieve earnings reactions
- Retrieve pattern success/failure observations
- Persist new memory entries after analysis

### Emotional/Risk Awareness Skill

Responsibilities:

- Detect panic selling
- Detect emotionally driven volatility
- Detect exaggerated intraday fear
- Detect weak bounce behavior
- Detect overextended momentum

### Scenario Skill

Responsibilities:

- Build bullish scenario
- Build bearish scenario
- Build base case
- Explain what would change the view
- Avoid executable trading instructions

### Explainability Skill

Responsibilities:

- Explain why the current interpretation fits
- Explain why the system may be wrong
- Identify contradictions
- Identify missing data
- Explain freshness impact on confidence

### Confidence Skill

Responsibilities:

- Compute confidence percentage
- Explain score
- Apply hard caps
- Apply penalties
- Penalize stale data
- Penalize contradictions
- Penalize missing data
- Penalize provider disagreement

### Provider Reliability Skill

Responsibilities:

- Track provider latency
- Track provider failure rate
- Track provider reliability
- Track provider disagreement
- Track stale data frequency

### Response Skill

Responsibilities:

- Produce concise Fast Mode answer
- Produce richer Deep Mode answer
- Include confidence
- Include data status
- Include key levels
- Include portfolio context when held
- Include non-held watchlist/opportunity framing when not held
- Include risk notes
- Avoid fake certainty

### Safety Skill

Responsibilities:

- Prevent trading actions
- Block forbidden functions
- Validate output wording
- Ensure advisory-only behavior
- Preserve useful risk-aware guidance without becoming generic

## Agent Workflow

For a simple held-position request like:

    Analyze INTC today

The agent should:

1. Resolve symbol.
2. Determine whether the symbol is held.
3. Load portfolio context if held.
4. Fetch quote.
5. Fetch candles.
6. Fetch news.
7. Fetch sector context.
8. Analyze technicals.
9. Analyze news.
10. Detect contradictions.
11. Retrieve relevant memory when mode requires it.
12. Build scenarios.
13. Compute confidence.
14. Format response.
15. Run safety check.
16. Persist analysis and provenance.

For a non-held symbol, the agent should skip required portfolio context and
frame the output as a watchlist/opportunity/risk review.
