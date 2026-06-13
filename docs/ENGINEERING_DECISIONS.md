# Engineering Decisions

This document captures the engineering intent behind the project. It is not an
architecture inventory. It explains why the workstation evolved toward its
current boundaries, constraints, and quality gates.

Source material reviewed: repository docs, configs, source, tests, and recent
git history through `fc9c975 docs: add project handoff summary`, plus current
working-tree behavior visible in source and tests.

## Original Project Goal

Decision: build a personal, CLI-first market intelligence workstation, not a
trading system.

Rationale:

- The user wanted short natural-language market answers about held positions,
  watchlist symbols, news, candles, risk, and scenarios.
- The tool needed to improve decision quality without assuming authority over
  the final decision.
- Brokerage connectivity was useful for portfolio context and data access, but
  dangerous if it allowed trading behavior.

Benefits:

- Keeps scope small enough to validate in real market sessions.
- Allows useful risk-aware language without crossing into execution.
- Makes provider, confidence, and safety concerns first-class from the start.

Tradeoffs:

- The system can feel less decisive than a trading assistant.
- It cannot automate actions even when a rule appears obvious.
- Responses must carry caveats when data is delayed or incomplete.

What would break if changed:

- If the project became an order-capable bot, the safety model, provider
  interfaces, tests, docs, and response contract would all be insufficient.
- The trust boundary around IBKR would be invalid because read-only assumptions
  are embedded across docs, code, and tests.

## Documentation-First And Phased Implementation

Decision: start with docs/config and add runtime behavior in phases.

Rationale:

- The project touches financial data, brokerage APIs, and user portfolio
  context, so boundaries had to be established before implementation pressure
  created shortcuts.
- The first implementation needed enough shape to support future providers and
  agents without prematurely adding autonomous behavior.

Benefits:

- Made safety and provider boundaries explicit before IBKR integration.
- Created a stable evaluation checklist for later phases.
- Reduced accidental coupling between CLI, providers, analysis, and response
  formatting.

Tradeoffs:

- Slower initial delivery.
- Some planned modules exist as contracts or schema before they are fully used.
- Docs may temporarily describe future capability beyond current runtime.

What would break if changed:

- Adding features before boundaries would invite direct provider calls, hidden
  trading capability, or confidence claims without provenance.
- Later Codex integration would lack a clear source-of-truth engine to call.

## Blocker-Driven Hardening

Decision: convert review blockers and live failure modes into permanent
architecture invariants.

Rationale:

- The architecture did not evolve only from upfront design; several boundaries
  were introduced after review cycles exposed concrete ways the system could
  mislead the user.
- Session and freshness handling were hardened after it became clear that a
  plausible answer could be based on stale active-session candles.
- Degraded portfolio behavior was tightened after configured mode could
  otherwise confuse unavailable account data with mock or non-held state.
- Provider noise sanitization was added because raw transport errors, request
  identifiers, and provider-specific payloads made user-facing answers harder to
  trust.
- Engine-layer safety enforcement and confidence caps were added because
  formatter-only or wrapper-only safeguards were too easy to bypass.
- TA-1 level and candlestick logic was tightened after false positives showed
  that useful technical analysis still needed conservative thresholds.

Benefits:

- Review findings become regression-protected design rules instead of one-off
  fixes.
- Future contributors can trace strict behavior back to real failure modes.
- The workstation favors explicit degraded output over smooth but unsafe
  continuity.

Tradeoffs:

- Some behavior is stricter than a quick market-analysis script would be.
- Fixes can add metadata, warnings, or caps that make responses less concise.
- New features must be checked against previous blocker classes, not only their
  own happy path.

What would break if changed:

- Previously fixed failure modes could return as confident but misleading
  answers.
- Codex or CLI paths could bypass safety and confidence constraints that were
  added after review.
- Provider failures, stale data, and noisy technical patterns could again look
  like reliable market conclusions.

## DataRouter As The Only Provider Boundary

Decision: all provider access must go through `DataRouter`.

Rationale:

- Quotes, candles, news, portfolio data, fallback chains, freshness, and
  provenance have to be handled consistently.
- Analysis engines and interaction wrappers should not know provider-specific
  behavior.
- Provider failure must be represented as data, not as crashes or silent gaps.

Benefits:

- Centralizes fallback and degraded-mode behavior.
- Makes provenance and confidence inputs available everywhere.
- Keeps future agents from bypassing data-quality disclosures.

Tradeoffs:

- Router changes can affect many workflows.
- Capability-specific provider behavior sometimes needs extra router plumbing.
- Simple one-off data checks require more structure than direct API calls.

What would break if changed:

- Confidence would lose reliable freshness and fallback context.
- The interaction layer could accidentally create separate market reasoning
  paths.
- Provider outages could produce inconsistent user-facing behavior.

## ProviderResult Envelope

Decision: every provider returns a structured result envelope with data,
provider name, capability, timestamp, freshness, latency, cost tier, cache flag,
fallback chain, confidence impact, reliability, and errors.

Rationale:

- Market data has different reliability depending on source, time, session, and
  subscriptions.
- The answer must know not only the value but how trustworthy the value is.
- Fallback and degraded states must be visible to confidence scoring and
  response formatting.

Benefits:

- Avoids mixing "missing", "stale", "delayed", and "unavailable" into one
  ambiguous state.
- Lets confidence caps and disclosures be computed instead of invented.
- Makes provider substitution possible without changing analysis code.

Tradeoffs:

- Provider implementations are more verbose.
- Tests must create full envelopes even for simple scenarios.
- Some provider-specific fields are normalized away unless explicitly modeled.

What would break if changed:

- Data truthfulness would depend on ad hoc response text.
- Fallback data could look primary.
- Delayed or stale data could be treated as current.

## Provider Noise Sanitization

Decision: user-facing output should disclose useful diagnostics without leaking
raw provider internals.

Rationale:

- Provider errors often contain transport details, request identifiers, contract
  dumps, stack-like phrasing, or vendor-specific codes that are useful for
  debugging but distracting or misleading in market answers.
- A user needs to know that IBKR, Yahoo, Finnhub, cache, or another provider was
  unavailable, stale, delayed, or degraded; the user usually does not need the
  raw `reqId`, contract object, or socket-level detail.
- Sanitized diagnostics preserve the operational truth while keeping the
  response focused on data quality and decision relevance.

Benefits:

- Keeps market answers readable under provider failure.
- Prevents low-level API details from looking like market evidence.
- Still leaves enough provider state for troubleshooting configuration,
  subscription, or connectivity problems.

Tradeoffs:

- Some debugging detail is hidden from normal output.
- Provider adapters need explicit mapping from internal failures to user-facing
  diagnostics.
- Developers may need logs or tests to inspect the exact raw failure.

What would break if changed:

- User-facing answers could be cluttered with raw IBKR request details instead
  of clear degraded-mode explanations.
- Provider-specific implementation details could leak through the abstraction.
- Codex summaries could accidentally treat transport noise as meaningful market
  context.

## Read-Only IBKR Integration

Decision: IBKR is local, read-only, and exposes account, positions, quotes, and
candles, but no order APIs.

Rationale:

- IBKR is the best source for actual holdings and average cost, but it is also
  the highest-risk integration.
- The workstation only needs broker data for context and analysis.
- The safest API user is local, read-only, and limited to localhost.

Benefits:

- Provides real portfolio personalization.
- Allows live or delayed market data depending on subscriptions.
- Keeps the brokerage connection inside a narrow provider adapter.

Tradeoffs:

- The tool depends on local IB Gateway availability.
- Real-time quality depends on IBKR market-data subscriptions.
- Some fields, such as PnL, require the correct IBKR data path and can be
  inconsistent if provider semantics are misunderstood.

What would break if changed:

- Adding order wrappers would violate hard project constraints and tests.
- Allowing non-local hosts would widen the threat surface.
- Bypassing the read-only provider would undermine the safety model.

## Broker Portfolio And PnL Truth

Decision: broker portfolio rows are the preferred source for held-position
quantity, market value, average cost, unrealized PnL, and realized PnL.

Rationale:

- Held-position truth is account state, not only quote math.
- Quote-derived estimates can be useful when broker fields are unavailable, but
  they do not carry the same authority as broker portfolio rows.
- Missing fields, zero placeholders, stale account rows, and unavailable PnL
  must be treated as data-quality states, not silently normalized into real
  values.
- A value calculated from last price, average cost, and quantity must be labeled
  as an estimate when it is not directly supplied by the broker.

Benefits:

- Reduces the chance of reporting incorrect real PnL or market value.
- Keeps held-position answers honest about account-permission and provider-path
  limitations.
- Preserves a clear distinction between broker truth, calculated estimates, and
  unavailable fields.

Tradeoffs:

- Answers can expose IBKR account or subscription limitations instead of giving a
  clean number.
- The IBKR adapter needs provider-specific logic to read the correct portfolio
  source.
- Some estimates require extra wording even when they are directionally useful.

What would break if changed:

- Placeholder zeroes could be reported as real PnL.
- Missing broker data could be hidden behind quote-derived calculations.
- The user could rely on an account number that the broker never actually
  supplied.

## Degraded Mode Is A First-Class Mode

Decision: provider outages, missing news, stale cache, delayed quotes, and
unavailable portfolio context are expected states, not exceptional states.

Rationale:

- Market providers fail, rate-limit, lag, or disagree.
- A useful workstation should still answer when a source is unavailable, but
  should lower confidence and disclose what is missing.
- Mock data must never be substituted for real portfolio data in configured
  degraded mode.

Benefits:

- The system keeps working during IBKR or news outages.
- User-facing output remains honest about gaps.
- Tests can validate fallback paths deterministically.

Tradeoffs:

- Answers can be longer because limitations are explicit.
- Confidence is capped more often.
- Degraded outputs can be less satisfying during urgent market moves.

What would break if changed:

- The user could mistake fallback or stale data for primary current data.
- Configured degraded mode might infer held positions from mock data.
- Confidence would become too optimistic during provider failures.

## Fail-Closed Behavior

Decision: unavailable, degraded, unsupported, or low-confidence states are
preferred over fabricated continuity.

Rationale:

- Financial software fails dangerously when it keeps producing smooth answers
  after its source of truth has disappeared.
- Unknown prompts, unavailable providers, missing portfolio rows, unsupported
  analysis paths, and ambiguous confidence inputs should stop at an explicit
  limitation instead of being guessed through.
- A direct "I cannot confirm that" is safer than a plausible answer assembled
  from unrelated fallback state.

Benefits:

- Prevents hidden mock/live confusion.
- Makes provider, account, subscription, and prompt-scope problems visible.
- Gives future agents a clear rule: route through supported capabilities or
  report the unsupported state.

Tradeoffs:

- Some user prompts receive less complete answers.
- The system may decline to synthesize where a human could make a tentative
  inference.
- More tests are required for unsupported and degraded branches.

What would break if changed:

- The workstation could appear healthy while relying on missing, stale, or
  unrelated data.
- Unsupported prompts could create untested analysis paths.
- Confidence and safety disclosures could be bypassed by optimistic fallback
  wording.

## Mock Data Is Not Fallback Truth

Decision: mock providers are deterministic fixtures for tests and development,
not substitutes for configured broker or account truth.

Rationale:

- Mock data validates code paths, response formatting, and regression behavior,
  but it cannot represent the user's live holdings, account values, or PnL.
- Configured mode must distinguish "broker unavailable" from "not held" and from
  "mock fixture has an answer".
- Silent substitution of mock data would create the most dangerous kind of
  failure: a confident answer that looks personal but is fabricated.

Benefits:

- Keeps degraded portfolio output honest.
- Preserves trust in held-position answers.
- Lets tests remain deterministic without contaminating live workflows.

Tradeoffs:

- Configured mode may return less information during provider outages.
- Some demos require explicit mock mode instead of automatic fallback.
- Tests must verify both mock behavior and configured degraded behavior.

What would break if changed:

- Fake positions or PnL could appear in real-account answers.
- Provider outages could be hidden instead of disclosed.
- Future Codex workflows could treat fixture data as live account context.

## Truthfulness Over Smoothness

Decision: every answer must disclose freshness, provider source, fallback state,
extended-hours availability, volume reliability, and material limitations.

Rationale:

- In market analysis, stale information can be worse than no information.
- Extended-hours and delayed feeds are especially easy to overstate.
- The user needs to know whether the answer is based on current data, delayed
  data, historical candles, fallback data, or missing data.

Benefits:

- Prevents false precision.
- Makes confidence reductions explainable.
- Encourages operational debugging when subscriptions or provider settings are
  wrong.

Tradeoffs:

- Responses can sound cautious even when the directional read is useful.
- Some output is repetitive because data status appears in every answer.
- The formatter must preserve limitations instead of optimizing for brevity.

What would break if changed:

- Delayed data could be presented as real-time.
- Quote/candle mismatches could be ignored.
- The user could make urgent decisions without knowing the data clock.

## Confidence Is Computed, Capped, And Penalized

Decision: confidence is deterministic and conservative. It comes from data
freshness, technicals, volume, news, sector context, position context,
narratives, memory, contradictions, and hard caps.

Rationale:

- A single confidence number is dangerous unless the reasons behind it are
  visible.
- Missing or stale data should cap confidence even when the chart looks clear.
- Non-held symbols should not be penalized for lacking portfolio context.
- Confidence caps exist because review showed that independent positive signals
  can combine into an answer that sounds stronger than the underlying data
  quality supports.
- Conservative confidence is intentional: the cost of overstating certainty is
  higher than the cost of sounding cautious.

Benefits:

- Prevents high confidence on delayed-only, stale-cache, or unsupported reads.
- Makes "why confidence is not higher" explainable.
- Separates market prediction confidence from held-position framing.

Tradeoffs:

- The system may understate confidence in some real opportunities.
- Deterministic caps require ongoing calibration from live usage.
- Some confidence penalties depend on rough heuristics rather than learned
  history.

What would break if changed:

- The tool could overstate weak or incomplete setups.
- Missing news, stale candles, and provider disagreement could disappear from
  risk framing.
- Codex or future agents could produce more confident summaries than the engine
  supports.

## User-Facing Time And Freshness

Decision: market answers must show user-facing time and data freshness clearly,
with Israel time as the user's operating clock.

Rationale:

- Market data becomes unsafe when the user cannot tell whether it is live,
  delayed, historical, stale, premarket, regular-session, or extended-hours
  state.
- UTC timestamps and provider-native times are useful internally, but urgent
  user decisions need the information clock in the user's local operating
  context.
- Session awareness matters because a price from premarket, regular trading,
  after-hours, a delayed feed, or a stale candle can imply different risk.
- Timestamp transparency lets the user challenge the system when a fast move has
  happened more recently than the latest available data.

Benefits:

- Reduces confusion during fast premarket or after-hours moves.
- Makes stale and delayed data visible instead of buried in provider metadata.
- Supports diagnosis of real-time subscription gaps versus analysis errors.

Tradeoffs:

- Responses include more operational metadata.
- Timezone conversion must be handled consistently across providers and cached
  data.
- Some answers will explicitly state that the current market may have moved
  beyond the available snapshot.

What would break if changed:

- A delayed or stale quote could be mistaken for the current market.
- The user could anchor decisions to UTC or provider time instead of Israel
  time.
- Session-specific limitations could disappear from confidence and risk
  language.

## Safety Philosophy

Decision: allow practical advisory risk language, but block executable trading
instructions and forbidden IBKR order APIs.

Rationale:

- The system must be useful, not generic, but the decision and execution remain
  with the user.
- Forbidden output and forbidden API names must be blocked by tests, not only by
  convention.
- Safety must run at the engine boundary and formatter boundary so wrappers
  cannot bypass it.

Benefits:

- Preserves useful statements like "risk is elevated below support".
- Blocks language like "buy now", "sell the position", and "stop loss at".
- Keeps future provider or interaction changes inside advisory-only constraints.

Tradeoffs:

- Some common trading phrases are unavailable even when the user asks directly.
- The language may be less concise than an order-oriented trading plan.
- Safety validation can require wording changes in otherwise helpful sections.

What would break if changed:

- The project could cross from analysis into execution advice.
- IBKR integration could become unsafe by accidental API exposure.
- Tests proving no order functions are used would no longer protect the system.

## Provider Abstraction Rationale

Decision: IBKR, Finnhub, Yahoo, unavailable providers, and mocks all implement
shared read-only interfaces.

Rationale:

- Each provider is good at different capabilities and weak in others.
- The workstation needs fallback and cost-aware routing without tying analysis
  logic to vendor APIs.
- Tests need deterministic providers that preserve the same contracts as live
  providers.

Benefits:

- Providers can be replaced or extended without changing the analysis engine.
- Mock mode can test behavior without network or broker access.
- Yahoo can be labeled as unofficial fallback rather than hidden behind a quote
  abstraction.

Tradeoffs:

- The common model sometimes omits provider-specific richness.
- New provider capabilities require contract changes.
- Some live behaviors only appear in integration tests or manual validation.

What would break if changed:

- Analysis modules would start encoding vendor assumptions.
- Fallback chains would become inconsistent.
- Mock tests would no longer prove live-provider behavior boundaries.

## Thin Interaction Layer

Decision: the natural-language `ask` path only parses intent, symbols, and
Fast/Deep mode, then calls the existing engine.

Rationale:

- Conversational ergonomics were needed without creating a second analysis
  system.
- Codex or CLI wrappers must not independently interpret price action, news, or
  confidence.
- The engine must remain the source of truth for safety, freshness, and
  explanation.
- Thinness is a safety boundary, not only an implementation shortcut: the layer
  may translate user language into supported engine calls, but it must not
  invent conclusions, repair missing data, or strengthen confidence.

Benefits:

- Short user prompts work without long commands.
- Engine disclosures are preserved.
- Multi-symbol and position requests route predictably.

Tradeoffs:

- The interaction layer has limited memory; follow-ups need explicit context.
- Intent detection is keyword-based.
- It cannot synthesize portfolio-wide conclusions beyond supported routes.
- Advanced continuation, orchestration, and autonomous workflows remain outside
  this layer until the deterministic engine can expose those capabilities
  directly.

What would break if changed:

- Codex could strengthen conclusions beyond the engine.
- Freshness and confidence limitations could be dropped in summaries.
- Alternative confidence or strategy logic could emerge outside tests.
- Unsupported follow-ups could become improvised market analysis instead of
  fail-closed routing.

## Deterministic Engines Before Agent Reasoning

Decision: core analysis is implemented in deterministic modules before any
autonomous agent behavior.

Rationale:

- Financial analysis needs reproducible behavior and testable failure modes.
- Provider, confidence, and safety boundaries should not depend on prompt
  discipline alone.
- LLM reasoning is useful at the interface, but unsafe as the unbounded source
  of truth for market decisions.

Benefits:

- Regression tests can pin behavior.
- Confidence and explanation remain inspectable.
- Future agents can call tools without owning the analysis logic.

Tradeoffs:

- The system is less flexible than a free-form analyst agent.
- Some nuanced reasoning requires explicit code or configuration.
- New behavior requires tests and implementation work.

What would break if changed:

- Outputs would become harder to reproduce.
- Safety and confidence could vary by prompt phrasing.
- Provider provenance could be lost in conversational synthesis.

## Deferred Agent Orchestration And Monitoring

Decision: autonomous monitoring, agent orchestration, advanced continuation
engines, and autonomous workflows were deferred.

Rationale:

- Autonomous loops amplify small data-quality mistakes, especially stale prices,
  delayed feeds, missing portfolio rows, and weak technical signals.
- Multi-agent orchestration would require a stronger task contract, state model,
  alerting policy, and audit trail than the workstation currently needs.
- Advanced continuation engines need deterministic inputs and calibrated TA
  behavior before an agent can safely act on them.
- The project first needed stable provider provenance, confidence caps, safety
  gates, degraded-mode behavior, and explanation quality.

Benefits:

- Keeps Codex integration advisory, bounded, and inspectable.
- Prevents agents from repeatedly acting on stale, partial, or low-confidence
  data.
- Preserves the engine as the source of truth for future automation.

Tradeoffs:

- The user must ask for checks instead of receiving autonomous surveillance.
- Follow-up behavior is less fluid than a fully conversational agent.
- Future automation will require new tests and state-management design.

What would break if changed:

- Autonomous workflows could trigger on stale or degraded data without adequate
  disclosure.
- Agents could create parallel confidence, safety, or routing logic.
- Monitoring output could look authoritative before the system has earned that
  level of reliability.

## TA-1 Conservative Foundation

Decision: implement a bounded TA-1 package before attempting advanced TA-2.

Rationale:

- Basic indicators, levels, patterns, confirmation, and multi-timeframe
  alignment were needed for useful answers.
- Pattern detection can overfire badly in noisy intraday data.
- The first technical engine needed strict thresholds, simple geometry, and
  regression fixtures.

Benefits:

- Provides useful support/resistance, trend, and confirmation context.
- Keeps false positives visible and testable.
- Gives later TA-2 work a stable baseline.

Tradeoffs:

- Some real patterns are not recognized.
- Advanced continuation and exhaustion logic is missing.
- The engine can appear conservative during fast-moving setups.

What would break if changed:

- Adding broad pattern detection without calibration would destabilize
  confidence.
- Levels could become too dense or misleading.
- Reversal signals could appear in ordinary chop.

## TA-2 Was Deferred

Decision: defer advanced patterns such as flags, squeezes, exhaustion candles,
4H analysis, volume-aware levels, and TA/narrative coupling.

Rationale:

- Advanced patterns need live calibration and can produce false certainty.
- Continuation patterns overfire in choppy names.
- Volume-aware levels require reliable volume distributions.
- 4H provider reliability had not been validated.
- Narrative and TA coupling should wait until each subsystem is stable alone.
- TA-1 false positives had to be controlled first; adding TA-2 on top of noisy
  levels or overactive candle patterns would multiply bad signals rather than
  improve analysis.

Benefits:

- Protects the confidence model from unstable inputs.
- Keeps the system useful but not overfit.
- Establishes entry criteria: TA-1 stability across real sessions and fixtures.

Tradeoffs:

- Some sophisticated reads remain manual.
- The system may miss early continuation or exhaustion clues.
- Users may ask for patterns the engine intentionally cannot confirm yet.

What would break if changed:

- Confidence could become sensitive to unvalidated signals.
- False-positive prevention tests would lag behind behavior.
- Explanations could imply technical certainty the system has not earned.

## False-Positive Prevention

Decision: prefer no signal over weak or noisy signals.

Rationale:

- Weak technical and news signals are worse than silence if they cause false
  confidence.
- Finance headlines often contain generic, clickbait, or provider-tagged noise.
- Candle patterns must require meaningful body and wick thresholds.

Benefits:

- Reduces misleading catalysts and pattern calls.
- Keeps confidence conservative when evidence is weak.
- Encourages disclosure of "no strong company-specific catalyst".

Tradeoffs:

- The system may miss subtle early signals.
- Some outputs say "no durable narrative" even when a human sees a weak theme.
- More tests are needed as new patterns and sources are added.

What would break if changed:

- Generic market headlines could become false catalysts.
- Single-candle noise could produce reversal claims.
- Narrative and confidence sections could overstate weak evidence.

## Explanation-First Philosophy

Decision: explainability is a first-class engine output, not response decoration.

Rationale:

- The user needs to know why the system believes an interpretation and why it
  might be wrong.
- Contradictions, missing data, and freshness limitations are core to the
  decision quality, not footnotes.
- Market memory should support explanation, not prediction.

Benefits:

- Makes confidence auditable.
- Reduces overreliance on a single summary line.
- Helps distinguish company-specific moves from sector or data artifacts.

Tradeoffs:

- Deep responses are longer.
- Some sections repeat data-quality caveats from other sections.
- The system requires structured intermediate summaries.

What would break if changed:

- Confidence would become opaque.
- Contradictions could be hidden behind a clean conclusion.
- Market memory could be mistaken for a predictive signal.

## Held And Non-Held Branching

Decision: held symbols receive portfolio-aware risk framing; non-held symbols
are treated as watchlist or setup-quality reviews.

Rationale:

- A current holding has risk that depends on average cost, unrealized PnL, and
  support distance.
- A non-held symbol should not pretend to know portfolio context.
- Portfolio unavailability is different from "not held".

Benefits:

- Produces materially different answers for the same symbol depending on actual
  exposure.
- Avoids inferring held-position fields when portfolio data is unavailable.
- Keeps position context from polluting non-held confidence.

Tradeoffs:

- Portfolio provider reliability directly affects personalization.
- The system needs careful degraded-mode wording.
- Some analyses are less personal when IBKR is down.

What would break if changed:

- Non-held symbols could get fake profit-at-risk framing.
- Unavailable portfolio data could be reported as "not held".
- Mock portfolio data could leak into configured degraded mode.

## Quality Gates Before Codex Integration

Decision: add Codex interaction only after engine, router, safety, confidence,
freshness, and response disclosures had regression coverage.

Rationale:

- Codex should be an ergonomic caller, not a replacement analyst.
- The engine had to pass live configured examples and unit tests before a
  conversational wrapper could safely expose it.
- The wrapper needed tests proving it preserves disclosures and safety.

Benefits:

- `ask` can route natural language while retaining engine provenance.
- Multi-symbol and positions requests have deterministic behavior.
- Unsupported prompts fail closed instead of guessing.

Tradeoffs:

- The interaction layer is intentionally limited.
- Some conversational follow-ups require explicit context.
- More complex agent workflows remain deferred.

What would break if changed:

- Codex could bypass safety or provider routing.
- User-facing answers could lose confidence caps and data limitations.
- Natural-language convenience could become an untested analysis path.

Quality gates that were passed or encoded before/with Codex integration:

- Provider interface tests.
- Router fallback and non-held lookup tests.
- Configured degraded mode does not use mock portfolio data.
- Engine-level and formatter-level safety tests.
- Confidence cap and penalty tests.
- Session and age-aware freshness tests.
- Quote/candle consistency disclosure tests.
- Held and non-held response tests.
- News relevance and clickbait filtering tests.
- Extended-hours, sector, contradiction, narrative, and memory tests.
- TA-1 indicator, pattern, level, confirmation, and multi-timeframe tests.
- Live configured validation for representative prompts before handoff.

## Cost-Aware And Subscription-Aware Data Use

Decision: prefer cheaper or cached data when acceptable, but expose when delayed
or fallback data materially limits the answer.

Rationale:

- Not every question requires premium real-time data.
- Some urgent or held-position questions do require better freshness.
- IBKR real-time availability depends on subscriptions, so the system must
  distinguish requested mode from actual data quality.

Benefits:

- Keeps the workstation usable without assuming every subscription exists.
- Makes delayed-data limitations explicit.
- Supports future routing escalation when confidence would change.

Tradeoffs:

- More routing logic is required.
- Delayed data may still be too slow for fast premarket moves.
- Provider capabilities must be verified continuously in real usage.

What would break if changed:

- The system could either overspend on premium data or understate urgent risk.
- Subscription gaps could look like analysis errors.
- Delayed snapshots could be treated as live market state.

## Current Operational Refinements

Decision: recent working-tree changes refine existing intent rather than alter
the architecture: IBKR portfolio rows are used for real PnL where available,
quote market-data mode is explicit, stale active-session candles are disclosed,
and user-visible timestamps prefer Israel time.

Rationale:

- Live usage showed real issues: position PnL was available through a different
  IBKR path, delayed data could lag urgent premarket moves, and timestamps
  needed to match the user's operating timezone.
- These changes preserve the router/provider/freshness model instead of adding
  separate shortcuts.

Benefits:

- Better held-position context.
- Better diagnosis of real-time subscription gaps.
- More honest active-session analysis when candles are stale.
- Timestamps are easier for the user to interpret.

Tradeoffs:

- More provider-specific logic exists inside the IBKR adapter.
- Outputs include more freshness warnings.
- Timezone formatting requires care when parsing provider timestamps.

What would break if changed:

- The system could again hide stale data or placeholder PnL.
- User decisions could be anchored to UTC rather than local operating time.
- Real-time subscription problems could be misread as market analysis problems.
