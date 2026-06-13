# Confidence Model

## Goal

Confidence must be computed, not invented.

Confidence should reflect data quality, source reliability, technical and news
alignment, portfolio context when relevant, contradictions, and missing data.

## Components

- Data freshness: 0-20
- Technical alignment: 0-20
- Volume confirmation: 0-15
- News quality: 0-15
- Sector confirmation: 0-10
- Position context: 0-10 for held symbols only
- Narrative alignment: 0-10
- Memory support: 0-10
- Provider reliability: 0-10
- Contradiction penalty: 0 to -20
- Volatility/emotional risk penalty: 0 to -10
- Missing data penalty: 0 to -20
- Provider disagreement penalty: 0 to -20
- Missing volume confirmation penalty: 0 to -10
- No company-specific catalyst penalty: 0 to -10

For non-held symbols, position context is omitted rather than treated as missing
data.

## Confidence Bands

- 0-39: Low confidence
- 40-64: Medium confidence
- 65-79: Good confidence
- 80-100: High confidence

## Hard Caps

- Confidence must not exceed 85% if only delayed data exists.
- Confidence must not exceed 80% if providers disagree significantly.
- Confidence must not exceed 75% if no fresh volume data is available.
- Confidence must not exceed the selected risk profile cap when realtime data is unavailable.
- Confidence must not exceed 70% when both news and sector context are missing.
- Confidence must not exceed 65% when analysis relies primarily on stale cache.

## Required Penalties

Penalize confidence when:

- Volume does not confirm the move.
- No company-specific catalyst exists for a company-specific interpretation.
- Providers disagree materially.
- Data is delayed, cached, stale, or unavailable.
- News is missing or low reliability.
- Extended-hours data is missing for an overnight/pre-market question.
- Price action appears emotionally driven or unusually volatile.
- Technical and narrative signals conflict.

## Provider Reliability Impact

Provider reliability should adjust confidence based on:

- Latency
- Failure rate
- Stale data frequency
- Historical reliability for that capability
- Disagreement with other providers

## Position Context Impact

Held positions may increase or decrease confidence in the response framing, but
not in market prediction itself.

For held symbols, include:

- Quantity
- Average cost
- Estimated PnL
- Distance from key levels
- Profit-at-risk framing
- Concentration/correlation exposure

For non-held symbols, omit position scoring and frame the response as
watchlist/opportunity/risk review.

## Required Output

Every analysis should include:

- Final confidence percentage
- Short reason
- Technical confidence
- News confidence
- Data confidence
- Sector confidence
- Provider reliability impact when material
- Caps and penalties applied when material

## Example

    Confidence: 74%
    Technical confidence: 82%
    News confidence: 68%
    Data confidence: 61%
    Sector confidence: 77%

    Reason:
    The technical structure and sector weakness confirm risk, but realtime data is delayed and no strong company-specific news was found.
