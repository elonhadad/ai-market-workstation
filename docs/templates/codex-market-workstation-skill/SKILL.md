---
name: market-workstation
description: Use automatically for stock, ticker, market, portfolio, position, PnL, IBKR, quote, candle, premarket, after-hours, and held-position risk questions that should use the local AI Market Workstation MCP tools.
---

# Market Workstation

Use this skill when the user asks about stocks, tickers, market moves, current
price action, premarket or after-hours activity, portfolio holdings, positions,
PnL, average cost, market value, IBKR data, quotes, candles, catalysts, or risk.

The local MCP server is the execution boundary. Do not answer these questions
from model memory.

## Tool Routing

Use the `ai_market_workstation` MCP server tools:

- `ask_market(question, context_symbol?)` and `portfolio_briefing(question?)`
  both delegate natural-language questions to the same completed
  question-aware workstation flow. It routes symbol setup/invalidation,
  comparison, PI-1 current state, PI-2 historical change, PI-3
  trend/review/health/recurrence/weekly, and session questions automatically.
  Prefer `portfolio_briefing` for portfolio-oriented wording and `ask_market`
  for symbol-oriented wording; either must preserve the engine-selected route.
- `portfolio_briefing(question?)` for portfolio-level risk, ranking, strength,
  weakness, attention-first, support-proximity, premarket, after-hours,
  extended-hours activity, and latest-session questions.
  Use this tool for portfolio risk/ranking/change/support prompts even when the
  prompt mentions one or more ticker symbols, unless the user is asking for
  stored history or rank movement across snapshots.
- `portfolio_change_briefing(baseline?)` for stored portfolio history questions
  such as what changed since yesterday, what changed since last review, rank
  movement, improvement, or deterioration. Use `baseline="yesterday"` for
  "What changed since yesterday?" and `baseline="last-review"` for "What
  changed since last review?". Keep "What changed since yesterday?" on this
  PI-2 tool unless the user asks for trend, weekly, or multi-snapshot analysis.
- `portfolio_trend_briefing(days?)` for multi-snapshot stored portfolio trend
  questions such as "What got riskier this week?". Defaults to 7 days.
- `portfolio_weekly_summary()` for a stored-snapshot PI-3 weekly summary.
- `portfolio_recurring_risks(days?)` for recurring or persistent stored risk
  questions such as "What risks keep recurring?". Defaults to 30 days.
- `portfolio_health_briefing()` for current portfolio health calculated from
  the latest stored snapshot.
- `portfolio_review_briefing(baseline?)` for PI-3 risk-review queues such as
  "What should I review first?". Defaults to `baseline="last-review"`.
- `capture_portfolio_snapshot(snapshot_kind?, review_note?)` only when the user
  explicitly asks to capture a local portfolio snapshot. This writes only to the
  local SQLite history DB; it is not a broker write.
- `portfolio_history_status(limit?, verbose?)` for showing stored local
  portfolio snapshot metadata.
- `check_positions()` for raw portfolio position rows, holdings, market value,
  average cost, and PnL inventory questions.
- `market_health()` when the user asks whether the workstation/tool connection
  is available.

If the user asks a follow-up with "this" or "it" and a ticker is clear from the
conversation, pass that ticker as `context_symbol`.

## Required Behavior

- Preserve the workstation output as the source of truth.
- Preserve Israel time, freshness, delayed/stale/fallback labels, confidence,
  confidence caps, missing-data limitations, and advisory-only language.
- Do not strengthen or simplify the conclusion into a more decisive claim.
- Do not convert rankings into ordered trade/action plans. Treat "attention
  first" as risk-review priority, not action priority.
- Do not assert rank movement, improvement, or deterioration without snapshot
  evidence from the tool output. If no prior portfolio snapshot is available,
  say rank movement is unavailable.
- Do not force stored change-over-time questions into PI-1. Preserve the
  question-aware route selected by `portfolio_briefing` or use the dedicated
  PI-2/PI-3 tool when explicit baseline/lookback parameters are needed.
- Do not capture a portfolio snapshot unless the user explicitly asks for it.
- Treat `capture_portfolio_snapshot` as a local SQLite history write only, not a
  broker-side write.
- Do not call IBKR, Finnhub, Yahoo, or providers directly.
- Do not use web search or model memory as a replacement for the workstation
  unless the user explicitly asks for external research.
- Do not create trade plans or executable order instructions.
- Do not expose or invent trading/order tools.

If the MCP tool is unavailable, say that you cannot access the market
workstation right now and do not fabricate a market answer.

## Examples

User: `What about DRAM today?`

Action: call `ask_market` with `question="What about DRAM today?"`.

User: `Should I worry about my positions?`

Action: call `portfolio_briefing` with `question="Should I worry about my positions?"`.

User: `How does the premarket look for my portfolio?`

Action: call `portfolio_briefing` with the user's question.

User: `Which holdings have after-hours activity?`

Action: call `portfolio_briefing` with the user's question.

User: `Check my positions`

Action: call `check_positions`.

User: `Which holding is closest to support?`

Action: call `portfolio_briefing` with `question="Which holding is closest to support?"`.

User: `Has RGTI moved up in risk ranking?`

Action: call `portfolio_change_briefing` with `baseline="previous"`.

User: `What changed since yesterday?`

Action: call `portfolio_change_briefing` with `baseline="yesterday"`.

User: `What changed since last review?`

Action: call `portfolio_change_briefing` with `baseline="last-review"`.

User: `What got riskier this week?`

Action: call `portfolio_weekly_summary`. Use `portfolio_trend_briefing` when the
user asks for a specific multi-snapshot lookback.

User: `What risks keep recurring?`

Action: call `portfolio_recurring_risks`.

User: `How healthy is my portfolio?`

Action: call `portfolio_health_briefing`.

User: `What should I review first?`

Action: call `portfolio_review_briefing`.

User: `Capture portfolio snapshot`

Action: call `capture_portfolio_snapshot`.

User: `Show portfolio history`

Action: call `portfolio_history_status`.

User: `MNTS is dropping premarket, check it`

Action: call `ask_market` with the user's question.

User: `Is this breakdown dangerous or noise?` after discussing INTC.

Action: call `ask_market` with the user's question and `context_symbol="INTC"`.
