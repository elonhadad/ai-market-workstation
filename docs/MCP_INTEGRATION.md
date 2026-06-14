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
  -> .venv/bin/python -m ai_market_workstation.cli ask ...
  -> ai_market_workstation.interaction
  -> existing engine/router/provider/safety flow
```

The MCP server does not call IBKR, Finnhub, Yahoo, providers, the router, the
confidence model, TA modules, or safety logic directly. It only delegates to the
existing `ask` CLI path and returns that output.

## Tools

### `ask_market(question, context_symbol?)`

Use for stock/ticker questions, current-market questions, premarket or
after-hours checks, catalyst questions, quote/candle context, and single-symbol
risk reads.

Examples:

```text
What about DRAM today?
MNTS is dropping premarket, check it
Is this breakdown dangerous or noise? context_symbol=INTC
```

### `portfolio_briefing(question?)`

Use for portfolio-level risk, ranking, strength, weakness, attention-first,
support-proximity, and latest-session context questions. This tool delegates to
the existing `ask` interaction flow, which routes portfolio-level prompts to the
PI-1 portfolio analyzer.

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
What changed since yesterday?
```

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
- No trading/order tools.
- No direct provider calls from MCP.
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
enabled_tools = ["ask_market", "portfolio_briefing", "check_positions", "market_health"]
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

When the repo template changes, sync it explicitly:

```bash
scripts/sync-codex-skill
```

Then restart Codex. Running the sync script does not start, stop, or restart
Codex automatically.

To check whether the installed skill is stale:

```bash
scripts/sync-codex-skill --check
```

`--check` exits with status `0` when the installed skill matches the repo
template. It exits non-zero when the installed skill is missing or different.
The sync script prints the source path, target path, and SHA256 hashes before
and after copying.

The skill is routing guidance. The MCP server remains the execution boundary.

## Conversational Use

After setup, ask Codex normally:

```text
What about DRAM today?
Should I worry about my positions?
MNTS is dropping premarket, check it
Check RGTI now
What is my portfolio PnL?
```

Expected routing:

- Stock/ticker/current-market prompt: `ask_market`
- Portfolio-level risk/ranking/support/strength prompt: `portfolio_briefing`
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

The output should contain the server initialization response and the four tool
definitions, including `portfolio_briefing`.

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
