# Explainability Engine

## Purpose

Explainability is a first-class module, not just response formatting.

Every analysis must explain:

- Why the system believes the current interpretation
- Why the system may be wrong
- What contradicts the current interpretation
- What data is missing
- How freshness affects confidence

## Explainability Output

The Explainability Engine should produce structured fields:

- `primary_interpretation`
- `supporting_evidence`
- `why_it_may_be_wrong`
- `contradictions`
- `missing_data`
- `freshness_impact`
- `confidence_effects`

## Supporting Evidence

Evidence may include:

- Price action
- Volume
- Sector movement
- Peer movement
- Company news
- Broker news
- SEC filings
- Earnings/events
- Extended-hours movement
- Provider reliability
- Prior memory observations

## Contradictions

Contradictions should be explicitly surfaced.

Examples:

- Price is breaking down but sector ETFs are stable.
- News is positive but volume does not confirm.
- Premarket gap is large but volume is thin.
- Providers disagree on the latest quote.
- A company-specific explanation is weak because no company-specific catalyst was found.

## Missing Data

The response must say what is missing when it affects confidence.

Examples:

- No fresh volume data.
- No realtime quote.
- No extended-hours data.
- No fresh news.
- No current portfolio snapshot.

## Freshness Impact

The engine must explain how data freshness changes confidence.

Examples:

    Confidence is capped because price data is delayed.
    Overnight interpretation is weaker because extended-hours volume is unavailable.
    News confidence is lower because no fresh company-specific catalyst was found.

## Held Vs Non-Held Context

For held symbols, explain how the position changes the risk framing.

For non-held symbols, explain setup quality and confirmation/invalidation levels
without requiring portfolio context.

## Phase 5 V1 Behavior

Deep Mode now includes a structured explainability section covering:

- Primary interpretation
- Supporting evidence
- Why the read may be wrong
- Explicit contradictions
- Missing or limited data
- Freshness impact
- Confidence caps and penalties

Narrative and market-memory context may support the explanation, but they remain
contextual evidence rather than predictions.
