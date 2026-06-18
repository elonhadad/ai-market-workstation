"""Measurement-only audit of provider call latency.

This script measures, but does not change, provider call behavior across
the four flows called out in the audit goal:

- check_positions (`router.get_positions` followed by per-symbol analysis)
- portfolio_briefing (`analyze_portfolio_with_router`)
- premarket briefing (portfolio analysis with the PREMARKET kind)
- single-symbol analysis (`analyze_with_router` for one held symbol)

It uses mock providers so timings are deterministic and represent only
*the number and ordering* of provider calls, not real network latency.
The output is meant to identify duplicate `get_positions`/quote/candle/MTF
calls so a minimal caching/reuse fix can be proposed.

Run with:

    python scripts/audit_provider_latency.py
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ai_market_workstation.analysis import analyze_with_router, build_mock_router  # noqa: E402
from ai_market_workstation.models import (  # noqa: E402
    AnalysisMode,
    AnalysisRequest,
    PortfolioAnalysisRequest,
    PortfolioQuestionKind,
)
from ai_market_workstation.portfolio import analyze_portfolio_with_router  # noqa: E402
from ai_market_workstation.router import RouterMetrics  # noqa: E402


FLOWS = ("single_symbol", "check_positions", "portfolio_briefing", "premarket")


def _new_router_with_metrics():
    router = build_mock_router()
    router.metrics = RouterMetrics(enabled=True)
    return router


def _run_single_symbol(symbol: str) -> RouterMetrics:
    router = _new_router_with_metrics()
    analyze_with_router(AnalysisRequest(symbol, AnalysisMode.DEEP), router)
    return router.metrics


def _run_check_positions() -> RouterMetrics:
    """Approximates `check_positions`: list positions and analyze each."""
    router = _new_router_with_metrics()
    positions = router.get_positions()
    for position in positions.data or []:
        analyze_with_router(AnalysisRequest(position.symbol, AnalysisMode.FAST), router)
    return router.metrics


def _run_portfolio_briefing() -> RouterMetrics:
    router = _new_router_with_metrics()
    analyze_portfolio_with_router(
        PortfolioAnalysisRequest(kind=PortfolioQuestionKind.BRIEFING, mode=AnalysisMode.DEEP),
        router,
    )
    return router.metrics


def _run_premarket() -> RouterMetrics:
    router = _new_router_with_metrics()
    analyze_portfolio_with_router(
        PortfolioAnalysisRequest(kind=PortfolioQuestionKind.PREMARKET, mode=AnalysisMode.DEEP),
        router,
    )
    return router.metrics


def _format_metrics(name: str, metrics: RouterMetrics) -> str:
    by_capability = metrics.by_capability()
    duplicates = metrics.duplicate_keys()
    repeated = {key: count for key, count in duplicates.items() if count > 1}
    lines = [
        f"## flow: {name}",
        f"  total calls: {metrics.call_count()}",
        f"  total wall time: {metrics.total_elapsed_ms():.2f} ms",
        "  by capability:",
    ]
    for capability, count in sorted(by_capability.items()):
        lines.append(f"    {capability}: {count}")
    if repeated:
        lines.append("  repeated calls (capability, symbol, timeframe, duration, ext_hours):")
        for key, count in sorted(repeated.items(), key=lambda item: -item[1]):
            lines.append(f"    {count}x {key}")
    else:
        lines.append("  repeated calls: none")
    # Top call shapes by total elapsed_ms.
    by_shape: Counter = Counter()
    for record in metrics.records:
        shape = (record.capability.value, record.timeframe or "-")
        by_shape[shape] += record.elapsed_ms
    lines.append("  top call shapes by wall time:")
    for shape, elapsed in by_shape.most_common(5):
        lines.append(f"    {shape}: {elapsed:.2f} ms")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbol", default="INTC", help="Symbol for single_symbol flow")
    parser.add_argument(
        "--flows",
        nargs="*",
        default=list(FLOWS),
        choices=FLOWS,
        help="Flows to measure (default: all)",
    )
    args = parser.parse_args()

    print("Measurement-only audit (no behavior changes).")
    for flow in args.flows:
        if flow == "single_symbol":
            metrics = _run_single_symbol(args.symbol)
        elif flow == "check_positions":
            metrics = _run_check_positions()
        elif flow == "portfolio_briefing":
            metrics = _run_portfolio_briefing()
        elif flow == "premarket":
            metrics = _run_premarket()
        else:
            print(f"  skipping unknown flow: {flow}")
            continue
        print(_format_metrics(flow, metrics))
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
