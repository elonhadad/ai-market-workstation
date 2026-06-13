# Codex Interaction Layer

## Purpose

The Codex interaction layer is a thin adapter between short user prompts and the
existing workstation engine.

It exists to improve ergonomics, not to add a new reasoning system. The engine,
router, confidence model, freshness logic, explainability module, and safety
guardrails remain the source of truth.

## Non-Goals

This layer must not introduce:

- autonomous agents
- background jobs
- strategy engines
- portfolio optimization
- autonomous monitoring
- new technical-analysis intelligence
- TA-2 features
- alternative confidence scoring
- provider access outside the router
- trading or order behavior

## Module Boundary

The implementation lives in `ai_market_workstation.interaction`.

Allowed responsibilities:

- parse a short prompt
- identify a supported intent
- extract symbols
- choose Fast Mode or Deep Mode
- pass degraded/provider flags through
- call the existing engine or router portfolio provider
- return the existing formatted response

Forbidden responsibilities:

- independently interpret price action
- independently interpret news
- independently score confidence
- hide limitations or freshness status
- change held/non-held framing
- create trade instructions

## Routing Contract

### Symbol Analysis

Example prompt:

```text
Should I worry about IREN?
```

Route:

```text
InteractionPlan(intent=analysis, symbols=("IREN",), mode=deep)
  -> AnalysisRequest(symbol="IREN", mode=deep)
  -> analyze_with_configured_providers or analyze_with_mocks
  -> analyze_with_router
  -> DataRouter
  -> existing engines
  -> format_analysis
```

The response is the engine response. The interaction layer must not replace or
reinterpret it.

### Multi-Symbol Analysis

Example prompt:

```text
Analyze INTC and MU
```

Route one engine call per symbol and separate the formatted results. Do not
merge confidence scores or create a synthetic combined conclusion.

### Positions

Example prompt:

```text
Check my positions
```

Route:

```text
InteractionPlan(intent=positions)
  -> DataRouter.get_positions
  -> positions formatter
  -> safety validation
```

Configured degraded mode must not use mock portfolio data. If portfolio context
is unavailable, the output must say that no held-position fields were inferred.

### Unknown Prompt

If no symbol and no supported portfolio intent is found, return a short request
for a ticker or supported prompt. Do not guess.

## Symbol Extraction

The router resolves symbols from:

- uppercase ticker-like tokens
- known lowercase symbols from `config/symbols.yaml`
- explicit context symbols supplied by the caller for follow-up prompts

Stopwords such as `I`, `AI`, `WHAT`, and `TODAY` are ignored so normal English
does not become fake ticker input.

## Mode Inference

Fast Mode:

- quick
- fast
- brief
- summary

Deep Mode:

- analyze
- deep
- full
- detailed
- what happened
- why
- worry
- dangerous
- breakdown
- noise
- today
- premarket
- after-hours

Mode inference is only a latency/detail decision. It is not market reasoning.

## Safety Preservation

The interaction layer must preserve both engine-level and formatter-level safety
validation.

Responses must remain advisory only. Acceptable phrasing includes:

- risk is elevated below a level
- concern would increase if support breaks with volume
- recovery above a level would reduce concern
- an existing profitable position has profit-at-risk

Responses must not include executable order instructions.

## Freshness And Confidence Preservation

The interaction layer must not remove or weaken:

- provider names
- delayed/realtime/cached/stale/fallback labels
- quote/candle mismatch explanation
- current market-session disclosure
- confidence score
- confidence caps
- penalties
- why confidence is not higher
- missing-data disclosures

If Codex summarizes an answer outside this layer, it must preserve these
limitations and avoid strengthening the conclusion.

## Testing Requirements

The interaction layer requires tests for:

- intent routing
- symbol extraction
- Fast Mode and Deep Mode inference
- multi-symbol handling
- held and non-held output preservation
- configured degraded portfolio behavior
- fallback and confidence disclosure preservation
- safety violations propagating from the engine
- no unsupported prompt guessing

These tests protect the boundary between conversational ergonomics and the
engine's source-of-truth responsibilities.
