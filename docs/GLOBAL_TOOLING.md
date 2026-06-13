# Global Tooling

This document describes the global `market` wrapper. The wrapper improves
operator ergonomics only; it does not add market analysis logic.

The conversational MCP integration is the preferred user experience. This
wrapper is an optional local convenience for direct terminal usage.

## Purpose

`market` lets the user ask the existing workstation from any directory without
remembering the repository path or Python module command.

It always calls the existing CLI interaction path:

```text
market "question"
  -> .venv/bin/python -m ai_market_workstation.cli ask "question"
  -> ai_market_workstation.interaction
  -> existing engine/router/provider/safety flow
```

The wrapper must not call providers directly, infer confidence, summarize
outside the engine, or expose trading/order behavior.

## Usage

From any directory:

```bash
market "Check my positions"
market "Analyze DRAM"
market --context-symbol INTC "Is this breakdown dangerous or noise?"
```

The default provider set is `configured`.

To force mock providers for deterministic local checks:

```bash
MARKET_PROVIDERS=mock market "Analyze DRAM"
```

To override the provider config path:

```bash
MARKET_CONFIG=/path/to/providers.yaml market "Analyze DRAM"
```

`MARKET_PROVIDERS` must be either `configured` or `mock`.

## Setup

The committed wrapper lives at:

```text
<absolute-path-to-repo>/scripts/market
```

After review, install it globally by adding a symlink:

```bash
mkdir -p ~/.local/bin
ln -sf <absolute-path-to-repo>/scripts/market ~/.local/bin/market
```

Make sure `~/.local/bin` is on `PATH`. For zsh, this can be added to
`~/.zshrc` if it is not already present:

```bash
export PATH="$HOME/.local/bin:$PATH"
```

Open a new shell or reload the shell config after updating `PATH`.

## Validation

Before installing the global symlink, validate the command name without changing
the user's global environment:

```bash
PATH=<absolute-path-to-repo>/scripts:$PATH market "Check my positions"
PATH=<absolute-path-to-repo>/scripts:$PATH market "Analyze DRAM"
PATH=<absolute-path-to-repo>/scripts:$PATH market --context-symbol INTC "Is this breakdown dangerous or noise?"
PATH=<absolute-path-to-repo>/scripts:$PATH MARKET_PROVIDERS=mock market "Analyze DRAM"
```

Also validate that the command works from the repository directory, the home
directory, and `/tmp`.

## Rollback

If the global symlink was installed, remove it:

```bash
rm ~/.local/bin/market
```

If `~/.zshrc` was changed only for this wrapper, remove the matching
`~/.local/bin` PATH line and restart the shell.

The wrapper is safe to leave in the repository because it is inert unless
called.
