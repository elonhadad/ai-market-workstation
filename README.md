# AI Market Workstation

**A CLI-first market intelligence platform with an MCP interface, resilient data routing, and local portfolio analytics.**

Built as a personal engineering project to explore how a conversational AI client can interact with deterministic analysis, multiple data providers, and persistent state.

`Python 3.11+` · `MCP` · `SQLite` · `unittest`

## What it does

- Accepts natural-language questions through a CLI or an MCP-compatible client.
- Routes requests to read-only market-data and portfolio providers, with fallback and freshness tracking.
- Combines deterministic analysis, confidence scoring, and explainable response formatting.
- Stores snapshots and historical context locally in SQLite.
- Supports deterministic mock providers for development and testing without credentials or a brokerage account.

The system is advisory-only: it is not an order-execution or automated trading system.

## Architecture

```mermaid
flowchart LR
    U["CLI / MCP client"] --> R["Question routing"]
    R --> A["Analysis services"]
    A --> D["Data router"]
    D --> P["Provider adapters"]
    D --> C["Action cache"]
    A --> S[("SQLite storage")]
    A --> E["Confidence, explanation and safety"]
    E --> O["Response"]
```

Provider adapters use shared read-only interfaces. The data router centralizes fallback, availability, provenance, and request-level caching. The MCP layer delegates to the existing engine rather than duplicating analysis logic.

See [architecture](docs/ARCHITECTURE.md) and [engineering decisions](docs/ENGINEERING_DECISIONS.md) for more detail.

## Try it locally

No API key or real portfolio data is required for the mock examples.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
python -m ai_market_workstation.cli ask "Analyze DRAM" --providers mock
python -m ai_market_workstation.cli ask "Check my positions" --providers mock
```

Mock data is synthetic and should not be interpreted as live market information.

## Testing

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python -m unittest discover -s tests
```

The test suite covers provider contracts, fallback and cache behavior, CLI and MCP routing, persistent state, analysis, confidence, and response safety. CI runs the unit suite without brokerage credentials.

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [MCP integration](docs/MCP_INTEGRATION.md)
- [Data providers](docs/DATA_PROVIDERS.md)
- [Confidence model](docs/CONFIDENCE_MODEL.md)
- [Engineering decisions](docs/ENGINEERING_DECISIONS.md)
- [Full workstation guide](docs/WORKSTATION_GUIDE.md)

## Privacy and limitations

Market and brokerage data can be sensitive. Keep API keys, broker account identifiers, local databases, provider snapshots, and logs outside version control. The real brokerage integration is read-only; use mock mode for demonstrations.

The project is an evolving engineering prototype, not investment advice. It does not place, modify, or cancel orders.
