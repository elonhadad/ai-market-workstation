# Codex Start Prompt

Read README.md and every file under docs and config.

Do not write implementation code immediately.

First produce:

1. A concise implementation plan.
2. Proposed module boundaries.
3. Provider interface design.
4. SQLite schema proposal.
5. Safety guardrail plan.
6. Test plan.

Important constraints:

- This is an advisory AI Market Intelligence Workstation.
- This is not a trading bot.
- Never add order placement support.
- Never call IBKR order APIs.
- IBKR must be read-only.
- The user should ask short natural-language questions.
- The system should use internal skills/tools to gather data and analyze.
- The first MVP should be CLI-based.
- Local git should track all changes.
- The system must support both held positions and non-held symbols.
- Non-held symbols must not require portfolio context.
- Every answer must disclose data quality and freshness limitations.
- Practical risk-aware guidance is allowed; executable trading instructions are forbidden.

## Approval Gate

Before runtime implementation begins, complete the docs/config-only commit and
stop for explicit approval.

Do not add runtime implementation code until approval is given.

## MVP Implementation Order

### Phase 1

- Update README/docs/config.
- Add project scaffolding.
- Add safety guardrails.
- Add provider interfaces.
- Add SQLite schema/migrations.
- Add mocked providers.
- Add CLI skeleton.

### Phase 2

- Add IBKR read-only provider.
- Add positions/account summary.
- Add historical candles.
- Add delayed quote.
- Add provider freshness/provenance.

### Phase 3

- Add Finnhub news.
- Add Yahoo fallback.
- Add basic technical analysis.
- Add basic confidence scoring.
- Add response formatter.

### Phase 4

- Add extended-hours analysis.
- Add sector/peer context.
- Add watchlist intelligence.
- Add deeper confidence penalties.

### Phase 5

- Add narrative intelligence.
- Add market memory.
- Add outcome tracking.
- Add explainability improvements.
