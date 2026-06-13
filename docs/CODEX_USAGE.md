# Codex Usage

This workstation can be used from Codex through a thin natural-language layer.
Codex should treat the engine as the source of truth and should not create a
separate market analysis path.

## Basic Commands

Use mock providers for deterministic local checks:

```bash
python -m ai_market_workstation.cli ask "Analyze DRAM" --providers mock
python -m ai_market_workstation.cli ask "Quick summary for MU" --providers mock
python -m ai_market_workstation.cli ask "Check my positions" --providers mock
```

Use configured providers for live local validation:

```bash
source ~/.zshrc
python -m ai_market_workstation.cli ask "Analyze DRAM" --providers configured
python -m ai_market_workstation.cli ask "Should I worry about IREN?" --providers configured
python -m ai_market_workstation.cli ask "What happened to INTC today?" --providers configured
python -m ai_market_workstation.cli ask "Quick read on MU" --providers configured
python -m ai_market_workstation.cli ask "Check my positions" --providers configured
```

To inspect the internal path selected by the interaction layer:

```bash
python -m ai_market_workstation.cli ask "Analyze DRAM" --providers mock --show-engine-path
```

## Supported Prompt Shapes

Examples:

- `Analyze DRAM`
- `Should I worry about IREN?`
- `What happened to INTC today?`
- `Give me the deep read on MU`
- `Quick summary for DRAM`
- `Check my positions`
- `Analyze INTC and MU`

Follow-up prompts that use words like `this` or `it` need explicit context from
the caller. The CLI supports this with `--context-symbol`:

```bash
python -m ai_market_workstation.cli ask "Is this breakdown dangerous or noise?" --context-symbol INTC
```

## How Prompts Map To Engine Calls

The interaction layer only decides:

- requested intent: symbol analysis, positions, or unknown
- symbol or symbols
- Fast Mode or Deep Mode
- provider set: mock or configured
- degraded-mode flag

It then calls the existing engine:

```text
natural-language prompt
  -> interaction.route_query
  -> AnalysisRequest
  -> analyze_with_mocks or analyze_with_configured_providers
  -> analyze_with_router
  -> DataRouter
  -> analysis engines
  -> response.format_analysis
  -> safety.assert_safe_response
```

Positions requests use the router portfolio provider:

```text
natural-language prompt
  -> interaction.route_query
  -> DataRouter.get_positions
  -> advisory positions formatter
  -> safety.assert_safe_response
```

## Mode Selection

Fast Mode is selected for quick, brief, summary-style prompts.

Deep Mode is selected for prompts that ask for a full analysis, concern, why a
move happened, breakdown/noise interpretation, today context, premarket, or
after-hours context.

`Analyze SYMBOL` defaults to Deep Mode because the user asked for analysis
rather than a quick summary.

## Codex Rules

Codex may:

- pass the user's natural-language prompt to the interaction layer
- show the engine output directly
- ask for `--show-engine-path` during validation
- pass prior symbol context with `--context-symbol`
- choose mock or configured providers based on the user's request

Codex must not:

- call IBKR, Finnhub, Yahoo, or other providers directly
- infer confidence independently
- suppress freshness, fallback, cached, delayed, or stale-data limitations
- rewrite the engine conclusion into a stronger claim
- create trade plans or executable order instructions
- turn this layer into autonomous monitoring or background execution

## Truthfulness Requirements

Every response must preserve the engine's disclosures:

- current market session
- quote and candle providers
- delayed, cached, stale, fallback, or unavailable data labels
- confidence score and caps
- why confidence is not higher
- held or non-held portfolio framing
- degraded-mode limitations

If the engine cannot identify a symbol or supported portfolio request, Codex
should not invent an answer. It should ask for a symbol or route a supported
request.
