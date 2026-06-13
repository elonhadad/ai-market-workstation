# Portfolio Intelligence PI-1 Plan

This document plans PI-1 only. It does not implement runtime behavior.

PI-1 moves portfolio-level reasoning from agent-side orchestration into the
engine. The current conversational workflow can call `check_positions`, analyze
each held symbol, and let Codex synthesize a portfolio answer. That is useful,
but the synthesis is outside the tested engine boundary. PI-1 should make the
engine itself responsible for portfolio rankings, limitations, aggregate
confidence, and advisory-only wording.

## Goals

PI-1 should let the workstation answer portfolio-level questions such as:

- What is my biggest risk right now?
- What changed since yesterday?
- Should I worry about my positions?
- Which position deserves attention first?
- What is the strongest position in my portfolio?
- Which holding is closest to support?
- What is hurting my portfolio?
- What is carrying my portfolio?
- Rank my holdings by risk.
- Rank my holdings by strength.

The output must be practical but conservative. It should rank risks and evidence,
not actions.

## Non-Goals

PI-1 must not include:

- TA-2 or new technical-analysis pattern intelligence.
- New market data providers.
- Direct provider calls outside `DataRouter`.
- Trading, order, allocation, rebalancing, or stop-loss logic.
- Autonomous monitoring, alerts, background jobs, or scheduled refreshes.
- Portfolio optimization.
- Agent-side synthesis as the source of truth.
- A new confidence philosophy separate from the existing conservative model.
- A new MCP tool during the planning phase.

## Current State

Current interaction behavior:

```text
Portfolio prompt
  -> interaction.route_query
  -> InteractionIntent.POSITIONS
  -> DataRouter.get_positions
  -> _format_positions
  -> safety validation
```

If a richer answer is needed today, Codex must manually orchestrate:

```text
check_positions()
ask_market("Analyze <held symbol>")
ask_market("Analyze <held symbol>")
...
Codex summarizes outside the engine
```

Problem:

- Ranking logic lives in the agent, not in tested deterministic code.
- Aggregate confidence is improvised instead of computed.
- Portfolio limitations can be dropped during agent summarization.
- Future agents could produce inconsistent answers for the same portfolio state.

## Proposed Architecture

Add a portfolio analyzer engine that sits beside symbol analysis and reuses the
existing engine path.

Planned module:

```text
src/ai_market_workstation/portfolio.py
```

Primary entry points:

```text
analyze_portfolio_with_router(request, router, memory_store=None)
analyze_portfolio_with_mocks(request)
analyze_portfolio_with_configured_providers(request, config_path="config/providers.yaml")
```

High-level flow:

```text
Portfolio question
  -> future interaction route or CLI command
  -> PortfolioAnalysisRequest
  -> build_configured_router/build_mock_router
  -> DataRouter.get_positions
  -> fail closed if unavailable
  -> analyze each held symbol with analyze_with_router
  -> derive portfolio metrics and rankings
  -> aggregate confidence and limitations
  -> build PortfolioAnalysisResult sections
  -> safety.assert_safe_response
  -> format_portfolio_analysis
```

The analyzer may call `analyze_with_router` for each held symbol. That keeps
quote, candle, news, position context, technical analysis, sector context,
narratives, confidence, explainability, and safety-aligned sections inside the
existing engine.

The analyzer must not call IBKR, Finnhub, Yahoo, cache, or provider adapters
directly.

## Data Flow

1. Read portfolio rows:

```text
positions_result = router.get_positions()
```

2. Fail closed when portfolio is unavailable:

```text
if not positions_result.available or positions_result.data is None:
    return unavailable portfolio result with limitations
```

3. Handle no positions:

```text
if positions_result.data == []:
    return no-positions result with no invented risk ranking
```

4. Analyze each held symbol:

```text
for position in positions:
    analysis = analyze_with_router(
        AnalysisRequest(symbol=position.symbol, mode=PortfolioAnalysisRequest.mode),
        router,
        memory_store=shared_memory_store,
    )
```

5. Convert each `AnalysisResult` plus broker `Position` into a compact
`PortfolioPositionAssessment`.

6. Compute conservative rankings.

7. Build a structured `PortfolioAnalysisResult`.

8. Run safety validation on all sections before formatting.

## Proposed Models

Add models to `models.py` during implementation. Names are planned, not fixed.

```python
class PortfolioQuestionKind(str, Enum):
    BRIEFING = "briefing"
    BIGGEST_RISK = "biggest_risk"
    CHANGES = "changes"
    ATTENTION = "attention"
    STRONGEST = "strongest"
    CLOSEST_TO_SUPPORT = "closest_to_support"
    HURTING = "hurting"
    CARRYING = "carrying"
    RANK_RISK = "rank_risk"
    RANK_STRENGTH = "rank_strength"
```

```python
@dataclass(frozen=True)
class PortfolioAnalysisRequest:
    question: str = ""
    kind: PortfolioQuestionKind = PortfolioQuestionKind.BRIEFING
    mode: AnalysisMode = AnalysisMode.DEEP
    degraded: bool = False
```

```python
@dataclass(frozen=True)
class PortfolioPositionAssessment:
    symbol: str
    quantity: float
    market_value: float | None
    pnl: float | None
    pnl_pct: float | None
    pnl_source: str
    concentration_pct: float | None
    correlation_cluster: str | None
    latest_price: float | None
    support: float | None
    resistance: float | None
    distance_to_support_pct: float | None
    technical_score: int | None
    technical_trend: str | None
    confidence_score: int
    confidence_band: str
    freshness: Freshness
    data_quality_flags: tuple[str, ...]
    limitations: tuple[str, ...]
    analysis: AnalysisResult
```

```python
@dataclass(frozen=True)
class PortfolioRankingItem:
    symbol: str
    score: float
    label: str
    explanation: str
    evidence: tuple[str, ...]
    method: str
    limitations: tuple[str, ...] = ()
```

```python
@dataclass(frozen=True)
class PortfolioRankingExplanation:
    ranking_name: str
    symbol: str
    rank: int
    score: float
    formula: str
    included_components: tuple[str, ...]
    omitted_components: tuple[str, ...]
    evidence: tuple[str, ...]
    limitations: tuple[str, ...]
    plain_english: str
```

```python
@dataclass(frozen=True)
class PortfolioRankings:
    biggest_loss: tuple[PortfolioRankingItem, ...]
    largest_position: tuple[PortfolioRankingItem, ...]
    closest_to_support: tuple[PortfolioRankingItem, ...]
    weakest_technical: tuple[PortfolioRankingItem, ...]
    strongest_technical: tuple[PortfolioRankingItem, ...]
    biggest_positive_contributor: tuple[PortfolioRankingItem, ...]
    biggest_negative_contributor: tuple[PortfolioRankingItem, ...]
    highest_data_quality_risk: tuple[PortfolioRankingItem, ...]
    stale_data_risk: tuple[PortfolioRankingItem, ...]
```

```python
@dataclass(frozen=True)
class PortfolioConfidenceBreakdown:
    final_score: int
    band: str
    data: int
    portfolio: int
    technical: int
    freshness: int
    coverage: int
    caps_applied: tuple[str, ...]
    penalties_applied: tuple[str, ...]
    reason: str
```

```python
@dataclass(frozen=True)
class PortfolioAnalysisResult:
    request: PortfolioAnalysisRequest
    positions_provider: str
    positions_freshness: Freshness
    positions_timestamp: str | None
    positions_available: bool
    assessments: tuple[PortfolioPositionAssessment, ...]
    rankings: PortfolioRankings | None
    confidence: PortfolioConfidenceBreakdown
    summary: str
    biggest_risk: PortfolioRankingItem | None
    strongest_current_read: PortfolioRankingItem | None
    attention_first: PortfolioRankingItem | None
    changed_latest_session: str
    limitations: tuple[str, ...]
    sections: dict[str, str]
```

## Ranking Design

All rankings should be deterministic and explainable. Each item must include
evidence and limitations.

Every ranking must produce an explanation that answers:

- what metric or score was used
- which components were included
- which components were unavailable or omitted
- what evidence moved the symbol up the ranking
- what limitations reduce confidence in the rank
- why the ranking is a risk/readout and not a trade instruction

### Deterministic Explanation Model

Ranking explanations should be generated from structured fields, not free-form
agent synthesis. Formatter text can be natural language, but it must be derived
from deterministic score components.

Required explanation fields:

```text
rank
ranking_name
symbol
score
formula
included_components
omitted_components
evidence
limitations
plain_english
```

Example wording pattern:

```text
<SYMBOL> ranks #<N> for <ranking_name> because <top evidence>. The score used
<included components>. <omitted components or limitations>. This is an
evidence ranking, not an instruction to trade.
```

Rules:

- The explanation must name the dominant factor, not only the final score.
- If the top two symbols are close, disclose that the ranking is close.
- If a required metric is unavailable, state that the rank is partial.
- If data is stale, delayed, fallback, or historical-only, state that in the
  ranking explanation.
- Do not use agent-only language such as "I chose" or "I recommend".
- Do not imply a portfolio action from rank order.

### Biggest Risk

Purpose:

- Identify the holding where current evidence suggests the most urgent
  portfolio risk to understand.
- This is not the same as "sell first" or "worst stock".

Initial formula:

```text
biggest_risk_score =
  0.30 * support_proximity_risk
  0.25 * negative_contribution_risk
  0.20 * technical_weakness_risk
  0.15 * data_quality_risk
  0.10 * concentration_risk
```

Explanation requirements:

- Say which component was the main driver.
- Say whether the risk is market damage, support proximity, weak technicals,
  data-quality uncertainty, or concentration.
- Include broker-reported PnL source when PnL contributes to the score.
- Include support distance only when support and price are available.
- Include missing concentration/cluster as a limitation, not as assumed risk.

Allowed wording:

```text
DRAM ranks #1 for biggest risk because it is closest to support and has weaker
technical confirmation than the other holdings. Broker-reported PnL is positive,
so the risk is profit-at-risk rather than current reported damage. Concentration
data is unavailable, so the ranking does not include concentration exposure.
This is a risk ranking, not a trading instruction.
```

Avoid:

- "sell candidate"
- "should be reduced"
- "exit risk"
- "stop should be"

### Biggest Loss / Damage

Primary sort:

1. Lowest broker-reported PnL.
2. Lowest broker-reported PnL percent.
3. Missing PnL goes below known loss data and carries a limitation.

Use broker-reported values when available. If PI-1 later allows quote-derived
estimates, the output must label them `Estimated PnL`.

### Largest Position By Market Value

Primary sort:

1. Highest broker-reported market value.
2. If market value is missing, do not estimate silently.
3. Missing market value gets a limitation and is excluded from this ranking
   unless all values are missing.

### Closest To Support

Distance:

```text
distance_to_support_pct = (latest_price - support) / latest_price * 100
```

Rules:

- Only compute when latest price and support are both available and positive.
- A symbol below support should rank first with an explicit "below support"
  label.
- Missing support must not produce fake distance.
- If all support levels are missing, this ranking is unavailable.

Explanation requirements:

- Show latest price, support, and rounded distance when available.
- If a symbol is below support, say "below the latest modeled support" rather
  than implying a confirmed breakdown beyond the available data.
- State stale/delayed/fallback status when the price or support comes from
  limited data.

Allowed wording:

```text
MNTS ranks #1 for closest to support because the latest available price is 1.2%
above modeled support. Price data is delayed, so this support distance may have
changed. This is a proximity warning, not an instruction to place or change an
order.
```

### Weakest Technical Picture

Inputs from existing `AnalysisResult`:

- `technical.trend`
- `technical_analysis.technical_confidence_score` if exposed through result in
  implementation
- confidence penalties and contradictions
- support proximity
- stale/fallback data limitations

Initial conservative scoring:

```text
weakness_score =
  downside_pnl_component
  + support_proximity_component
  + trend_component
  + low_technical_score_component
  + contradiction_component
  + data_quality_component
```

No single component should dominate without explanation. Weakness must remain a
risk ranking, not a sell recommendation.

Explanation requirements:

- Name the main technical drivers: trend, support proximity, confirmation score,
  contradictions, stale/fallback flags.
- If weak technical rank is driven mostly by data quality, say so explicitly.
- Do not label the holding as "bad" or "uninvestable".

Allowed wording:

```text
RGTI ranks #1 for weakest technical picture because the trend is down, technical
confirmation is lower than the other holdings, and price is near support. The
ranking is capped by delayed price data. This describes current technical
evidence, not a recommendation to sell.
```

### Strongest Technical Picture

Inputs:

- uptrend or constructive trend
- higher technical confirmation score
- positive PnL contribution
- distance above support
- no major stale/fallback flags
- supportive sector/narrative context when available

Strength should be capped when data quality is weak. A stale symbol cannot be
ranked as strongly as a fresh symbol without a limitation.

Explanation requirements:

- Name the constructive evidence: trend, confirmation score, distance above
  support, sector/narrative support, and data quality.
- Use "strongest current technical read" or "best-supported current evidence"
  instead of language that sounds like a buy/hold recommendation.
- Disclose whether strength is mostly technical, PnL-based, or data-quality
  based.

Allowed wording:

```text
MRVL ranks #1 for strongest current technical read because it has the highest
technical confirmation score, an uptrend, and more room above modeled support
than the other holdings. This means the current evidence is strongest; it is not
a recommendation to buy, add, or hold.
```

### Biggest Positive Contributor

Primary sort:

1. Highest broker-reported PnL.
2. Highest broker-reported PnL percent as tie-breaker.

If PnL is unavailable, disclose that contribution cannot be confirmed.

### Biggest Negative Contributor

Primary sort:

1. Lowest broker-reported PnL.
2. Lowest broker-reported PnL percent as tie-breaker.

Do not use wording like "sell" or "cut". Use "largest negative contributor" or
"most damaging reported PnL".

### Highest Data-Quality Risk

Score based on:

- portfolio provider unavailable or degraded
- stale price
- stale candles
- fallback price
- fallback candles
- historical-only candles
- missing news
- missing volume confirmation
- missing extended-hours data when relevant
- provider disagreement
- missing market value or missing PnL

This ranking can make a symbol deserve attention first even if the market setup
is not the weakest, because the user should know where the evidence is least
reliable.

### Stale-Data Risk

Subset of data-quality risk:

- price freshness is `stale_cache`
- candle staleness warning exists
- timestamp parse failed
- active-session data freshness is uncertain
- delayed data is materially stale for the current session

On weekends and closed sessions, avoid active-session wording. Use closed-market
language consistent with current session handling.

## Position Needing Attention First

This should be a combined ranking, not a trading action. User-facing wording
should prefer "attention first", "review first", or "watch first" and must not
imply "act first".

Initial formula:

```text
attention_score =
  0.30 * support_proximity_risk
  0.25 * negative_contribution_risk
  0.20 * technical_weakness_risk
  0.15 * data_quality_risk
  0.10 * concentration_risk
```

Rules:

- If concentration is unavailable, add a limitation and omit the concentration
  component from the denominator.
- If PnL is unavailable, omit PnL contribution and add a limitation.
- If support is unavailable, omit support proximity and add a limitation.
- Normalize by available components only.
- Cap attention confidence when two or more major components are unavailable.

Explanation requirements:

- Show the top three score components in rank order.
- State omitted components and why they were omitted.
- If the top score is driven by data quality rather than market weakness, say
  "attention is needed because evidence is incomplete."
- End with an advisory-only boundary.

Allowed wording:

```text
MNTS deserves attention first because it combines the largest broker-reported
negative contribution, close support proximity, and weak technical confirmation.
Concentration data is unavailable, so concentration was omitted from the score.
This identifies where to review risk first; it is not an instruction to trade.
```

## What Changed Since Yesterday / Latest Session

PI-1 should not invent yesterday comparison.

Allowed sources for "changed":

- current position PnL and current symbol analysis versus previous persisted
  analysis results, when persistence is implemented and available
- provider timestamps and latest session candle changes
- latest quote/candle session change visible in existing technical output
- new news items if timestamps are available

PI-1 implementation rule:

- If no prior portfolio snapshot or previous analysis exists, answer with
  "I do not have a stored yesterday comparison."
- It may still say "latest available session context shows..." when supported by
  current candles.
- It must not phrase this as a true yesterday comparison unless the old baseline
  exists.

PI-1 can include a placeholder field:

```text
changed_latest_session
```

This field should be conservative until persistence can provide real
before/after comparison.

## Future Portfolio History PI-2

PI-2 can add true portfolio history after PI-1 rankings are stable. PI-1 should
leave model names and result fields compatible with future history, but it must
not implement history storage or yesterday comparison.

Future PI-2 capabilities:

- Yesterday vs today comparisons:
  - Store a portfolio snapshot with positions, market value, PnL, timestamps,
    freshness, and provider provenance.
  - Compare the latest snapshot to a prior snapshot from the previous market
    session or explicit date.
  - Distinguish true snapshot comparison from latest-session candle movement.

- Rank movement:
  - Persist PI-1 ranking outputs by timestamp.
  - Report movement such as "moved from #3 to #1 risk rank" only when both
    ranking snapshots were computed with comparable data quality.
  - Disclose if rank movement is caused by missing data, stale data, or changed
    provider coverage.

- Portfolio snapshots:
  - Persist broker-reported position rows, normalized unavailable fields,
    portfolio confidence, ranking explanations, and limitations.
  - Keep raw provider payloads out of user-facing output unless a safe diagnostic
    reference is needed.
  - Never store secrets, broker credentials, or account identifiers in a
    shareable export.

- Recurring portfolio risks:
  - Detect repeated themes such as one holding repeatedly closest to support,
    repeated stale data in a provider path, repeated concentration gaps, or
    repeated sector/theme cluster exposure.
  - Treat recurring risks as explainability context, not prediction.
  - Keep recurrence evidence timestamped and source-labeled.

PI-2 guardrail:

- If history is missing, incomplete, stale, or not comparable, output must say
  so directly and fall back to PI-1 current-state rankings.

## Confidence Design

Portfolio confidence should be an aggregate, not a simple average.

Inputs:

- portfolio provider availability and freshness
- number of positions successfully analyzed
- per-symbol confidence scores
- worst-position data-quality risks
- stale/fallback/delayed flags
- missing broker PnL or market value
- missing support levels
- missing concentration or cluster data
- provider disagreement

Initial approach:

```text
base = median(per_symbol_confidence)
coverage_penalty = positions_failed / total_positions
worst_data_cap = min(per_symbol_data_caps)
portfolio_cap = cap from portfolio provider freshness
final = min(base - penalties, caps)
```

Hard caps:

- portfolio unavailable: unavailable result, no portfolio confidence above low
- no positions returned: cap at 70, because there is no held risk to rank
- any stale primary price in top-risk candidates: cap at 75
- all PnL unavailable: cap at 65 for contribution rankings
- all support unavailable: cap at 65 for closest-support and attention rankings
- configured degraded portfolio: fail closed, no mock substitution

Penalties:

- missing concentration: small penalty and explicit limitation
- missing cluster: small penalty and explicit limitation
- fallback data in any top-ranked item
- delayed price during active session
- missing fresh news for top-ranked risk
- missing volume confirmation for top-ranked technical risk

Output must explain why confidence is not higher.

## Truthfulness Requirements

PI-1 must preserve existing truthfulness rules:

- Broker-reported PnL must be labeled `Broker-reported PnL`.
- Quote-derived PnL must be labeled `Estimated PnL`.
- Missing PnL must be `unavailable`, not zero.
- Missing market value must be `unavailable`, not zero.
- Portfolio unavailable must not be treated as "no positions".
- Missing concentration or cluster data must be disclosed.
- Stale, delayed, fallback, cached, and historical-only data must be disclosed.
- Historical memory must support explanation only, not prediction.
- Israel-time timestamps must remain visible in user-facing output.
- Weekend and closed-market outputs must not imply active trading.

## Output Shape

`format_portfolio_analysis(result)` should produce sections similar to symbol
analysis but compact.

Required sections:

```text
Portfolio summary
Biggest risk
Attention first
Strongest current read
What changed / latest session context
Rankings
Ranking explanations
Per-position table
Data quality and limitations
Confidence
Advisory note
```

Example compact table shape:

```text
Symbol | PnL | PnL source | Market value | Support distance | Technical | Data quality | Note
```

The table should remain readable in plain text because MCP returns text.

## Advisory Wording Review

Portfolio rankings must read as evidence ordering, not recommendations.

Approved user-facing labels:

- biggest risk
- largest reported damage
- largest reported positive contributor
- attention first
- review first
- closest to modeled support
- weakest current technical picture
- strongest current technical read
- highest data-quality risk

Avoid user-facing labels:

- sell candidate
- buy candidate
- hold candidate
- trim first
- add first
- exit risk
- stop level
- action priority
- trade priority

Formatter rule:

- Each top ranking section should clearly include an advisory boundary:
  "This is an evidence ranking, not an instruction to trade."
- Use "current read", "current evidence", "modeled support", and "reported PnL"
  to avoid overstating certainty.
- Do not use "should buy", "should sell", "should hold", "must act", "enter",
  "exit", "trim", "add", or "stop" in PI-1 output.
- The word "attention" means review priority, not action priority.

## Routing Plan

Implementation should add a new interaction intent later:

```python
class InteractionIntent(str, Enum):
    ANALYSIS = "analysis"
    POSITIONS = "positions"
    PORTFOLIO = "portfolio"
    UNKNOWN = "unknown"
```

Portfolio prompt hints:

- biggest risk
- should I worry about my positions
- position deserves attention
- strongest position
- strongest holding
- strongest current read
- closest to support
- hurting my portfolio
- carrying my portfolio
- rank my holdings
- rank my positions
- rank by risk
- rank by strength
- what changed since yesterday

Routing rule:

- If a prompt is portfolio-level and has no explicit symbol, route to the
  portfolio analyzer.
- If a prompt asks "my positions" without a ranking/briefing/risk question,
  `check_positions` can remain a raw position list.
- If the prompt contains explicit symbols, keep using symbol analysis unless it
  clearly asks for a portfolio ranking.
- Unknown prompts must still fail closed.

`ask_market` should route portfolio-level prompts to PI-1 only after PI-1 is
implemented and tested.

## MCP Plan

Future MCP tool:

```text
portfolio_briefing(question?)
```

Purpose:

- Handle portfolio-level natural-language questions.
- Call the existing ask/interaction flow, not providers directly.
- Return engine-produced portfolio output.

Tool boundaries:

- Read-only.
- No trading/order tool.
- No direct IBKR/Finnhub/Yahoo calls.
- No agent-side ranking.
- Engine output remains the source of truth.

Possible implementation path:

```text
portfolio_briefing(question?)
  -> .venv/bin/python -m ai_market_workstation.cli ask "<question or default portfolio briefing>"
  -> interaction routes to PortfolioIntent
  -> portfolio analyzer
```

MCP tests should prove:

- tool is listed only after implementation
- tool builds an existing ask command
- invalid question fails closed
- process failure returns tool error
- no direct `ibkr` command is used
- no trading/order words in tool names or descriptions

## CLI Plan

The first implementation can expose PI-1 through the existing `ask` command
only:

```bash
python -m ai_market_workstation.cli ask "What is my biggest risk right now?" --providers configured
python -m ai_market_workstation.cli ask "Rank my holdings by risk" --providers configured
```

An explicit CLI command may be added later if repeated validation needs it:

```bash
python -m ai_market_workstation.cli portfolio --providers configured
```

Do not add this explicit command in PI-1 unless the ask route becomes hard to
test or operate.

## Test Plan

Tests should be deterministic and mostly mock-based. Configured-provider tests
should remain manual or narrowly mocked unless a local IBKR dependency is
explicitly required.

### Portfolio Analyzer Tests

- `test_unavailable_portfolio_fails_closed`
  - `router.get_positions()` unavailable returns unavailable portfolio result.
  - No per-symbol analysis is run.
  - Output says portfolio context is unavailable.

- `test_no_positions_returns_no_holdings_result`
  - Empty positions produce no rankings and no fake risk.

- `test_analyzes_each_held_symbol_through_existing_engine`
  - Each position creates one `AnalysisRequest`.
  - Uses `analyze_with_router`, not provider calls.

- `test_mixed_winners_and_losers_ranked_by_broker_reported_pnl`
  - Positive and negative broker PnL are ranked correctly.
  - Labels remain `Broker-reported PnL`.

- `test_missing_pnl_is_not_zero`
  - Missing or placeholder PnL is unavailable.
  - Contribution ranking excludes or limits missing PnL.

- `test_closest_to_support_ranking`
  - Correctly ranks closest support distance.
  - Below-support symbol ranks first.

- `test_closest_to_support_explanation_includes_price_support_distance`
  - Explanation includes latest available price, modeled support, rounded
    distance, and data freshness.

- `test_missing_support_level_disclosed`
  - No fake support distance.
  - Closest-support ranking unavailable or partial.

- `test_biggest_negative_contributor`
  - Lowest broker-reported PnL ranks first.

- `test_biggest_positive_contributor`
  - Highest broker-reported PnL ranks first.

- `test_biggest_risk_explanation_names_dominant_factor`
  - Explanation identifies whether risk rank was driven by support proximity,
    broker-reported damage, weak technicals, data quality, or concentration.

- `test_strongest_technical`
  - Highest technical score and constructive trend rank first.
  - Stale data caps strength ranking.

- `test_strongest_technical_explanation_is_not_buy_language`
  - Explanation uses "strongest current technical read" and never uses buy,
    add, or hold wording.

- `test_weakest_technical`
  - Weak trend, low technical score, support proximity, and contradictions rank
    correctly.

- `test_weakest_technical_explanation_is_not_sell_language`
  - Explanation uses current evidence language and never uses sell, trim, or
    exit wording.

- `test_largest_position_by_market_value`
  - Highest available market value ranks first.
  - Missing market value disclosed.

- `test_highest_data_quality_risk`
  - Stale/fallback/missing-news/missing-volume flags rank correctly.

- `test_aggregate_confidence_conservative`
  - Final confidence is capped by stale data, missing PnL, or missing support.

- `test_changed_since_yesterday_not_invented`
  - Without previous snapshot, output says no stored yesterday comparison.

- `test_attention_first_explanation_lists_components`
  - Explanation lists included and omitted scoring components.
  - Output says review priority, not action priority.

- `test_no_forbidden_language`
  - Output passes `validate_advisory_text`.

### Interaction Tests

- Portfolio-level prompts route to `InteractionIntent.PORTFOLIO`.
- Plain `Check my positions` can still route to raw positions.
- `What is my biggest risk right now?` does not route to ticker `NOW`.
- `Can I buy now?` remains unknown or safety-constrained, not portfolio.
- Explicit symbol prompts still route to symbol analysis.
- Unsupported prompts fail closed.

### MCP Tests

Only after the MCP tool is added:

- `portfolio_briefing` appears in `tools/list`.
- It calls the existing ask flow.
- It does not call `ibkr` directly.
- It rejects invalid/oversized input.
- It returns tool errors on process failure.
- Tool descriptions remain read-only and advisory-only.

### Formatter Tests

- Required sections appear.
- Ranking explanations appear for biggest risk, attention first, closest to
  support, strongest current technical read, and weakest current technical
  picture.
- Per-position table labels PnL source.
- Missing values render as `unavailable`.
- Israel timestamps appear for portfolio data.
- Limitations include stale/delayed/fallback/missing concentration.
- Weekend/closed-market wording is safe.

## Phased Implementation Steps

### Phase 1: Models And Pure Ranking Functions

- Add portfolio dataclasses.
- Add pure scoring/ranking helpers.
- Unit-test ranking helpers without provider access.
- No CLI or MCP changes yet.

### Phase 2: Portfolio Analyzer Engine

- Add `portfolio.py`.
- Use `DataRouter.get_positions`.
- Reuse `analyze_with_router` per held symbol.
- Build `PortfolioAnalysisResult`.
- Add safety validation on sections.
- Unit-test unavailable/no-position/mixed-position cases.

### Phase 3: Formatter

- Add `format_portfolio_analysis`.
- Keep plain-text MCP-friendly sections.
- Add formatter tests for labels, limitations, and forbidden language.

### Phase 4: Interaction Routing

- Add `InteractionIntent.PORTFOLIO`.
- Route portfolio-level prompts to PI-1.
- Preserve raw positions route for simple "check positions" prompts.
- Add interaction tests.

### Phase 5: MCP Tool

- Add `portfolio_briefing(question?)`.
- Keep MCP server thin.
- Tool calls existing ask flow only.
- Add MCP tests.
- Update MCP docs and skill template.

### Phase 6: Real-Use Validation

- Run mock tests.
- Run configured CLI checks.
- Run MCP-style prompts:
  - "What is my biggest risk right now?"
  - "Should I worry about my positions?"
  - "Which holding is closest to support?"
  - "Rank my holdings by risk."
  - "What changed since yesterday?"
- Review wording for truthfulness, stale data, and advisory-only behavior.

## Risks And Guardrails

### Risk: Agent Logic Reappears Outside The Engine

Guardrail:

- MCP and Codex instructions must say portfolio ranking comes from PI-1 output
  only.
- Agents may summarize but must not strengthen rankings or invent missing
  comparisons.

### Risk: Portfolio Unavailable Becomes "No Risk"

Guardrail:

- Portfolio unavailable is a fail-closed state.
- It must not be treated as empty positions or non-held context.

### Risk: Missing PnL Or Market Value Becomes Zero

Guardrail:

- Zero placeholders from provider rows must be normalized to unavailable where
  applicable.
- Rankings that depend on missing values must disclose partial coverage.

### Risk: Closest-To-Support Overstates Precision

Guardrail:

- Require price and support from existing analysis.
- Disclose missing or stale support.
- Keep distance rounded and label stale data.

### Risk: Strongest Holding Sounds Like Buy Advice

Guardrail:

- Use evidence language: "strongest current read", "best-supported setup", or
  "strongest technical picture".
- Do not say buy, sell, hold, add, trim, stop, or place an order.

### Risk: "Changed Since Yesterday" Is Fabricated

Guardrail:

- Require stored prior snapshot or prior analysis result.
- Otherwise explicitly say no stored comparison is available.

### Risk: Slow Portfolio Analysis

Guardrail:

- PI-1 can use `AnalysisMode.FAST` for broad rankings and `DEEP` only for
  question types that need it.
- Keep the first implementation synchronous and deterministic.
- Add timing observations before considering concurrency.

### Risk: Confidence Becomes Too Optimistic

Guardrail:

- Aggregate confidence should use median or lower-percentile confidence and hard
  caps, not best-position confidence.
- Data-quality issues in top-ranked risks should cap the portfolio answer.

### Risk: Provider Costs Or Rate Limits Increase

Guardrail:

- Reuse existing routing and cost-aware provider behavior.
- Do not add new provider calls outside normal per-symbol analysis.
- Consider a future cache/persistence layer only after PI-1 behavior is stable.

## Acceptance Criteria

PI-1 is ready only when:

- Portfolio analyzer fails closed when positions are unavailable.
- No mock portfolio data appears in configured degraded mode.
- All rankings are deterministic and tested.
- Each top ranking includes a deterministic explanation naming score components,
  omitted data, evidence, and limitations.
- PnL labels distinguish broker-reported, estimated, and unavailable.
- Closest-to-support handles missing levels safely.
- "Changed since yesterday" does not invent unavailable history.
- Aggregate confidence is conservative and explains caps/penalties.
- Ranking wording is clearly advisory and cannot be read as buy/sell/hold/add/
  trim/stop guidance.
- Output passes safety validation.
- Interaction routes target portfolio prompts to PI-1.
- MCP remains thin and calls the existing ask flow.
- Full unit suite passes.
