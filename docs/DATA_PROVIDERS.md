# Data Providers

## Provider Contract

All providers are accessed through the Data Router. No agent, analysis engine,
response formatter, or CLI code may call provider APIs directly.

Provider responses must include:

- Data
- Provider name
- Timestamp
- Freshness
- Latency in milliseconds
- Cost tier
- Cached vs live source
- Fallback chain
- Confidence impact
- Reliability score
- Provider disagreements
- Errors
- Raw payload reference

Allowed freshness states:

- realtime
- delayed
- recent_cache
- stale_cache
- historical_only
- unavailable

## IBKR

Use for:

- Account summary
- Positions
- Average cost
- PnL
- Historical candles
- Delayed quote
- Realtime quote if subscription exists
- Optional broker news

Requirements:

- IB Gateway
- Read-only API
- Port 4001 for live
- No trading permissions for API user
- No order placement wrappers
- No order modification wrappers
- No cancellation wrappers

## Finnhub

Use for:

- Company news
- Market news
- Earnings calendar
- Recommendation trends
- SEC metadata
- Fundamentals
- Optional websocket quote feed

Finnhub is not the only source of candle data.

## Yahoo

Use for:

- Fallback quote
- Fallback candles
- Sector ETF fallback
- Emergency news fallback

Yahoo must be labeled as fallback or unofficial.

## SEC

Use for:

- Official filings
- Filing metadata
- Company-specific official disclosures

## Cache

Use for:

- Last known data
- Degraded mode
- Provider outage protection
- Historical memory
- Previously observed provider health
- Prior analyses and outcomes

## Provider Reliability Engine

Track:

- Provider latency
- Provider failure rate
- Provider reliability score
- Provider disagreement
- Stale data frequency

Provider reliability affects both routing and confidence.

## Provider Disagreement

When providers disagree materially, the system should:

- Record the disagreement.
- Prefer the more reliable provider for the capability.
- Lower confidence.
- Disclose the disagreement if it affects the answer.

## Cost-Aware Routing

The router should prefer:

- Cache
- Delayed data
- Cheaper providers

when the confidence impact is acceptable.

Premium or realtime providers should be used when:

- The user asks an urgent current-market question.
- Fast-moving price action changes the risk interpretation.
- Extended-hours movement is central to the request.
- Provider disagreement requires higher-quality confirmation.
- A held position has meaningful profit-at-risk or concentration risk.

## Degraded Mode

The system must continue when a provider is down.

Examples:

- IBKR unavailable: use Finnhub, Yahoo, and cache.
- Realtime unavailable: use delayed data and cap confidence.
- News unavailable: continue with technical and sector analysis.
- Portfolio unavailable: use last known snapshot for held symbols if available.
- Symbol is not held: continue without portfolio context.

Every degraded answer must clearly disclose the data limitation.
