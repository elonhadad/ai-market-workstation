# MCP Integration

This document describes the conversational Codex integration for the AI Market
Workstation.

The goal is that the user can open Codex and ask natural questions such as:

```text
What about DRAM today?
Should I worry about my positions?
MNTS is dropping premarket, check it
```

Codex should use the workstation as a read-only tool instead of requiring the
user to remember shell commands or work from the repository directory.

## Architecture

The MCP server is intentionally thin:

```text
Codex prompt
  -> MCP tool call
  -> ai_market_workstation.mcp_server
  -> .venv/bin/python -m ai_market_workstation.cli ask ... OR portfolio ...
  -> existing CLI interaction/history flows
  -> existing engine/router/provider/safety/storage flow
```

The MCP server does not call IBKR, Finnhub, Yahoo, providers, the router, the
confidence model, TA modules, or safety logic directly. It only delegates to the
existing CLI paths and returns that output.

## Tools

### `ask_market(question, context_symbol?)`

Use for natural-language workstation questions. It delegates to the completed
question-aware `ask` path, which can route to general symbol analysis, MV-TIC,
multi-symbol comparison, PI-1 current-state portfolio analysis, PI-2 stored
change, PI-3 trend/review/health/recurrence/weekly workflows, or current-session
analysis.

Examples:

```text
What about DRAM today?
MNTS is dropping premarket, check it
Is this breakdown dangerous or noise? context_symbol=INTC
```

### `portfolio_briefing(question?)`

Use for portfolio-oriented natural-language questions. This tool delegates to
the same completed question-aware `ask` interaction flow as `ask_market`; it no
longer forces every question into PI-1. Current-state questions route to PI-1,
historical change to PI-2, trend/review/health/recurrence/weekly questions to
PI-3, and premarket/after-hours questions to the session workflow.

If `question` is omitted, the MCP server uses:

```text
What is my biggest risk right now?
```

Examples:

```text
What is my biggest risk right now?
Should I worry about my positions?
Which holding is closest to support?
Rank my holdings by risk
How does the premarket look for my portfolio?
Which holdings have after-hours activity?
What changed since yesterday?
```

The dedicated PI-2 and PI-3 MCP tools remain available for callers that already
know the exact workflow or need explicit baseline/lookback parameters. They do
not add separate routing ownership.

### `capture_portfolio_snapshot(snapshot_kind?, review_note?)`

Use when the user explicitly asks to capture a local portfolio history snapshot.
This tool delegates to:

```text
python -m ai_market_workstation.cli portfolio capture --providers configured
```

It may write to the local SQLite history DB only. It is not a broker write. It
returns the snapshot id, timestamps, ET market date, position count, ranking
count, and DB path.

Supported `snapshot_kind` values:

```text
capture
review
manual_validation
```

Examples:

```text
Capture portfolio snapshot
Capture a review snapshot with note: manual validation
```

### `portfolio_history_status(limit?, verbose?)`

Use for local snapshot inventory and history metadata. This tool delegates to:

```text
python -m ai_market_workstation.cli portfolio history
```

It is read-only local SQLite access. It does not capture a new snapshot and does
not compare snapshots.

Examples:

```text
Show portfolio history
List my last portfolio snapshots
```

### `portfolio_change_briefing(baseline?)`

Use for stored portfolio change-over-time questions. This tool delegates to:

```text
python -m ai_market_workstation.cli portfolio compare --baseline previous|yesterday|last-review
```

Default baseline is `previous`. It is read-only local SQLite access. It must
fail closed when no baseline snapshot exists, and it must not infer history from
current data.

Examples:

```text
What changed since yesterday? baseline=yesterday
What changed since last review? baseline=last-review
Has RGTI moved up in risk ranking?
```

### `portfolio_trend_briefing(days?)`

Use for PI-3 multi-snapshot trend questions over stored snapshots. Default
lookback is 7 days. This tool delegates to:

```text
python -m ai_market_workstation.cli portfolio trend --days N
```

It is read-only local SQLite access. It does not capture snapshots, call
brokers/providers, or produce trading, order, or action-plan output.

### `portfolio_weekly_summary()`

Use for PI-3 week-to-date portfolio summaries from stored snapshots. This tool
delegates to:

```text
python -m ai_market_workstation.cli portfolio weekly-summary
```

It is read-only and fails closed when independent weekly history is
insufficient.

### `portfolio_recurring_risks(days?)`

Use for recurring or persistent PI-3 risk questions from stored snapshots.
Default lookback is 30 days. This tool delegates to:

```text
python -m ai_market_workstation.cli portfolio recurring-risks --days N
```

Near-duplicate snapshots remain subject to the PI-3 exclusion rules.

### `portfolio_health_briefing()`

Use for PI-3 portfolio health from the latest stored snapshot. This tool
delegates to:

```text
python -m ai_market_workstation.cli portfolio health
```

It does not fetch current provider data or capture a new snapshot.

### `portfolio_review_briefing(baseline?)`

Use for PI-3 risk-review queues. Supported baselines are `last-review`,
`previous`, and `yesterday`; the default is `last-review`. This tool delegates
to:

```text
python -m ai_market_workstation.cli portfolio review --baseline BASELINE
```

The result is risk-review priority only, not an action plan.

### `check_positions()`

Use for raw broker position inventory: holdings, positions, market value,
average cost, and PnL fields. This remains a raw positions list, not a
portfolio ranking or risk briefing.

Examples:

```text
Check my holdings
What is my PnL?
Check my positions
```

### `market_health()`

Use to verify that Codex can reach the workstation tool path. This tool still
uses the existing `ask` path; it does not call `ibkr health` or providers
directly.

## Safety Boundaries

- Read-only tools only.
- No brokerage execution tools.
- No direct provider calls from MCP.
- Capture writes only to the local SQLite history DB after an explicit user
  request.
- No new market analysis logic.
- No independent confidence scoring.
- No TA changes.
- No engine changes.
- The engine output remains the source of truth.
- Codex must preserve Israel time, freshness, confidence, limitations, and
  advisory-only language from the tool output.
- If the MCP tool is unavailable, Codex should say it cannot access the
  workstation instead of answering from memory.

## Codex MCP Setup

Add this to `~/.codex/config.toml`:

```toml
[mcp_servers.ai_market_workstation]
command = "<absolute-path-to-repo>/.venv/bin/python"
args = ["-m", "ai_market_workstation.mcp_server"]
cwd = "<absolute-path-to-repo>"
startup_timeout_sec = 10
tool_timeout_sec = 120
enabled_tools = [
  "ask_market",
  "portfolio_briefing",
  "capture_portfolio_snapshot",
  "portfolio_history_status",
  "portfolio_change_briefing",
  "portfolio_trend_briefing",
  "portfolio_weekly_summary",
  "portfolio_recurring_risks",
  "portfolio_health_briefing",
  "portfolio_review_briefing",
  "check_positions",
  "market_health"
]
default_tools_approval_mode = "prompt"
```

`prompt` is the conservative default because the tools may expose private
portfolio data. After validating the workflow, you may choose to change the
approval behavior in your own Codex config if you want fewer prompts.

Restart Codex after editing `~/.codex/config.toml`.

In Codex, run:

```text
/mcp
```

Confirm that `ai_market_workstation` is listed and exposes:

```text
ask_market
portfolio_briefing
capture_portfolio_snapshot
portfolio_history_status
portfolio_change_briefing
portfolio_trend_briefing
portfolio_weekly_summary
portfolio_recurring_risks
portfolio_health_briefing
portfolio_review_briefing
check_positions
market_health
```

## Codex Global Skill Setup

The repo includes a template skill at:

```text
docs/templates/codex-market-workstation-skill/SKILL.md
```

That file is the repo template. Codex reads the user-installed copy at:

```text
~/.agents/skills/market-workstation/SKILL.md
```

When the repo template or MCP tool list changes, sync it explicitly:

```bash
scripts/sync-codex-skill
```

The sync helper copies the skill template and checks
`~/.codex/config.toml` for the `ai_market_workstation` `enabled_tools` list.
When the MCP server block already exists, the helper updates only that
`enabled_tools` assignment so all required tools are visible in Codex. If the
Codex config or server block is missing, it prints the exact block to add and
exits non-zero.

Then restart Codex. Running the sync script does not start, stop, or restart
Codex automatically.

To check whether the installed skill is stale:

```bash
scripts/sync-codex-skill --check
```

`--check` exits with status `0` when the installed skill matches the repo
template and the Codex MCP config enables every required workstation tool. It
exits non-zero when the installed skill is missing/different, the Codex config
is missing, or `enabled_tools` is stale. The sync script prints the source path,
target path, SHA256 hashes, Codex config path, and any missing tool names.

The skill is routing guidance. The MCP server remains the execution boundary.

## Conversational Use

After setup, ask Codex normally:

```text
What about DRAM today?
Should I worry about my positions?
MNTS is dropping premarket, check it
Check RGTI now
What is my portfolio PnL?
What got riskier this week?
What risks keep recurring?
How healthy is my portfolio?
What should I review first?
```

Expected routing:

- Stock/ticker/current-market prompt: `ask_market`
- Portfolio-level risk/ranking/support/strength prompt: `portfolio_briefing`
- Stored portfolio change prompt: `portfolio_change_briefing`
- Multi-snapshot risk trend prompt: `portfolio_trend_briefing`
- Weekly portfolio summary prompt: `portfolio_weekly_summary`
- Recurring-risk prompt: `portfolio_recurring_risks`
- Stored portfolio health prompt: `portfolio_health_briefing`
- Risk-review queue prompt: `portfolio_review_briefing`
- Explicit local snapshot capture prompt: `capture_portfolio_snapshot`
- Local snapshot inventory prompt: `portfolio_history_status`
- Raw positions, market value, average cost, and PnL inventory prompt: `check_positions`
- Tool connectivity prompt: `market_health`

Codex should not ask you to type `market "..."`, should not require `cd` into
the repository, and should not answer from memory.

## Environment

The MCP server defaults to configured providers.

Optional environment overrides:

```text
MARKET_PROVIDERS=mock|configured
MARKET_CONFIG=/path/to/providers.yaml
AI_MARKET_MCP_TIMEOUT=120
AI_MARKET_WORKSTATION_ROOT=<absolute-path-to-repo>
AI_MARKET_WORKSTATION_PYTHON=<absolute-path-to-repo>/.venv/bin/python
```

Do not add provider secrets to this repository. Put credentials in your shell,
Codex environment, or existing local config.

## Claude-Style MCP Setup

For MCP clients that use JSON server definitions, register the same server with
placeholder paths:

```json
{
  "mcpServers": {
    "ai_market_workstation": {
      "command": "<absolute-path-to-repo>/.venv/bin/python",
      "args": ["-m", "ai_market_workstation.mcp_server"],
      "cwd": "<absolute-path-to-repo>",
      "env": {
        "MARKET_PROVIDERS": "configured",
        "AI_MARKET_WORKSTATION_ROOT": "<absolute-path-to-repo>",
        "AI_MARKET_WORKSTATION_PYTHON": "<absolute-path-to-repo>/.venv/bin/python"
      }
    }
  }
}
```

Keep this client config outside the repository if it contains local paths,
private environment values, or account-specific settings.

## Validation

Run the full repo tests:

```bash
.venv/bin/python -m unittest discover -s tests
```

Manual protocol smoke test:

```bash
printf '%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18"}}' \
  '{"jsonrpc":"2.0","method":"notifications/initialized"}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' \
  | <absolute-path-to-repo>/.venv/bin/python -m ai_market_workstation.mcp_server
```

The output should contain the server initialization response and the twelve tool
definitions, including the five PI-3 portfolio tools.

## Rollback

Disable or remove the Codex MCP config block:

```toml
[mcp_servers.ai_market_workstation]
enabled = false
```

Or delete the block from `~/.codex/config.toml`.

Remove the global skill template if installed:

```bash
rm -rf ~/.agents/skills/market-workstation
```

Restart Codex.
