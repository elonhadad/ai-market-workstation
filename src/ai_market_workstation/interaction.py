"""Thin natural-language interaction routing for Codex and CLI use."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from ai_market_workstation.analysis import (
    analyze_with_configured_providers,
    analyze_with_mocks,
    build_configured_router,
    build_mock_router,
)
from ai_market_workstation.market_session import format_israel_time
from ai_market_workstation.models import AnalysisMode, AnalysisRequest, AnalysisResult, Position, ProviderResult
from ai_market_workstation.response import format_analysis, freshness_label
from ai_market_workstation.safety import assert_safe_response


class InteractionIntent(str, Enum):
    ANALYSIS = "analysis"
    POSITIONS = "positions"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class InteractionPlan:
    query: str
    intent: InteractionIntent
    symbols: tuple[str, ...]
    mode: AnalysisMode
    engine_paths: tuple[str, ...]
    reason: str


@dataclass(frozen=True)
class InteractionResult:
    plan: InteractionPlan
    output: str
    analysis_results: tuple[AnalysisResult, ...] = ()


_TOKEN_RE = re.compile(r"\b[A-Za-z][A-Za-z0-9.]{0,5}\b")
_CONFIG_SYMBOL_RE = re.compile(r"^\s*-\s*([A-Z][A-Z0-9.]{0,5})\s*$", re.MULTILINE)
_STOPWORDS = {
    "A",
    "AI",
    "AM",
    "AN",
    "AND",
    "ARE",
    "AS",
    "AT",
    "BE",
    "CAN",
    "DO",
    "ETF",
    "FAST",
    "FOR",
    "FULL",
    "GIVE",
    "HELD",
    "I",
    "IN",
    "IS",
    "IT",
    "ME",
    "MY",
    "NO",
    "OF",
    "ON",
    "OR",
    "READ",
    "SHOULD",
    "THE",
    "THIS",
    "TO",
    "TODAY",
    "WHAT",
    "WHY",
}
_DEEP_HINTS = (
    "deep",
    "full",
    "detailed",
    "what happened",
    "why",
    "worry",
    "worried",
    "danger",
    "dangerous",
    "breakdown",
    "noise",
    "today",
    "premarket",
    "after-hours",
    "after hours",
)
_FAST_HINTS = ("quick", "fast", "brief", "summary", "summarize")
_POSITION_HINTS = ("position", "positions", "portfolio", "holdings")
_CONTEXT_HINTS = ("this", "it", "move", "breakdown", "bounce", "setup")
_AMBIGUOUS_COMMON_WORD_TICKERS = {"NOW"}
_DEFAULT_SYMBOLS = {
    "AMD",
    "CORZ",
    "CLSK",
    "DRAM",
    "IBIT",
    "INTC",
    "IREN",
    "MARA",
    "MU",
    "NVDA",
    "PYPL",
    "QQQ",
    "RIOT",
    "SMH",
    "SNDK",
    "SOXL",
    "SOXX",
    "SPY",
    "WGMI",
}


def route_query(
    query: str,
    *,
    context_symbols: tuple[str, ...] = (),
    symbols_config_path: str = "config/symbols.yaml",
) -> InteractionPlan:
    """Convert a short user prompt into a conservative engine call plan."""

    clean_query = " ".join(query.split())
    symbols = _extract_symbols(clean_query, symbols_config_path=symbols_config_path)
    lowered = clean_query.lower()

    if not symbols and context_symbols and any(hint in lowered for hint in _CONTEXT_HINTS):
        symbols = _dedupe_symbols(context_symbols)

    mode = _infer_mode(lowered)

    if _looks_like_positions_request(lowered) and not symbols:
        return InteractionPlan(
            query=clean_query,
            intent=InteractionIntent.POSITIONS,
            symbols=(),
            mode=mode,
            engine_paths=("interaction.route_query -> DataRouter.get_positions",),
            reason="Portfolio/positions request with no explicit symbol.",
        )

    if symbols:
        return InteractionPlan(
            query=clean_query,
            intent=InteractionIntent.ANALYSIS,
            symbols=symbols,
            mode=mode,
            engine_paths=tuple(_analysis_engine_path(symbol, mode) for symbol in symbols),
            reason="Symbol analysis request routed to the existing analysis engine.",
        )

    return InteractionPlan(
        query=clean_query,
        intent=InteractionIntent.UNKNOWN,
        symbols=(),
        mode=mode,
        engine_paths=(),
        reason="No symbol or supported portfolio intent was identified.",
    )


def run_interaction(
    query: str,
    *,
    providers: str = "mock",
    config_path: str = "config/providers.yaml",
    degraded: bool = False,
    context_symbols: tuple[str, ...] = (),
) -> InteractionResult:
    """Run a natural-language prompt through the existing engine path."""

    if providers not in {"mock", "configured"}:
        raise ValueError("providers must be 'mock' or 'configured'")

    plan = route_query(query, context_symbols=context_symbols)

    if plan.intent is InteractionIntent.UNKNOWN:
        output = (
            "I could not identify a ticker symbol or a supported portfolio request. "
            "Ask with a symbol, for example: Analyze DRAM."
        )
        assert_safe_response({"Interaction": output})
        return InteractionResult(plan=plan, output=output)

    if plan.intent is InteractionIntent.POSITIONS:
        output = _run_positions(providers=providers, config_path=config_path, degraded=degraded)
        assert_safe_response({"Positions": output})
        return InteractionResult(plan=plan, output=output)

    results: list[AnalysisResult] = []
    outputs: list[str] = []
    for symbol in plan.symbols:
        request = AnalysisRequest(symbol=symbol, mode=plan.mode, degraded=degraded)
        result = (
            analyze_with_mocks(request)
            if providers == "mock"
            else analyze_with_configured_providers(request, config_path=config_path)
        )
        results.append(result)
        rendered = format_analysis(result)
        if len(plan.symbols) > 1:
            outputs.append(f"{symbol} ({plan.mode.value})\n{rendered}")
        else:
            outputs.append(rendered)

    output = "\n\n---\n\n".join(outputs)
    assert_safe_response({"Analysis": output})
    return InteractionResult(plan=plan, output=output, analysis_results=tuple(results))


def _run_positions(*, providers: str, config_path: str, degraded: bool) -> str:
    router = build_mock_router(degraded=degraded) if providers == "mock" else build_configured_router(config_path, degraded=degraded)
    return _format_positions(router.get_positions())


def _format_positions(result: ProviderResult[list[Position]]) -> str:
    status = "available" if result.available else "unavailable"
    lines = [
        "Positions",
        f"Provider: {result.provider}",
        f"Status: {status}",
        f"Freshness: {freshness_label(result.freshness)}",
        f"Timestamp Israel: {format_israel_time(result.timestamp)}",
        f"Cached: {str(result.cached).lower()}",
    ]
    if result.errors:
        lines.append(f"Limitations: {'; '.join(result.errors)}")
    if result.data is None:
        lines.append("Portfolio context is unavailable; no held-position fields are inferred.")
        return "\n".join(lines)
    if not result.data:
        lines.append("No positions were returned by the portfolio provider.")
        return "\n".join(lines)

    for position in result.data:
        has_provider_value = abs(position.market_value) > 0.005 or abs(position.unrealized_pnl) > 0.005
        market_value = f"{position.market_value:.2f}" if abs(position.market_value) > 0.005 else "unavailable"
        pnl = f"{position.unrealized_pnl:+.2f}" if has_provider_value else "unavailable"
        pnl_pct = f"{position.unrealized_pnl_pct:+.1f}%" if has_provider_value else "unavailable"
        pnl_label = "Broker-reported PnL" if has_provider_value else "PnL"
        concentration = f"{position.concentration_pct:.1f}%" if position.concentration_pct else "unavailable"
        lines.append(
            f"{position.symbol}: quantity={position.quantity:g}, average_cost={position.average_cost:.2f}, "
            f"market_value={market_value}, {pnl_label}={pnl} ({pnl_pct}), "
            f"concentration={concentration}, cluster={position.correlation_cluster or 'none'}"
        )
    return "\n".join(lines)


def _extract_symbols(query: str, *, symbols_config_path: str) -> tuple[str, ...]:
    known = _known_symbols(symbols_config_path)
    symbols: list[str] = []
    for match in _TOKEN_RE.finditer(query):
        token = match.group(0)
        upper = token.upper()
        if upper in _STOPWORDS:
            continue
        if upper in known:
            if upper in _AMBIGUOUS_COMMON_WORD_TICKERS and token != upper:
                continue
            symbols.append(upper)
            continue
        if token == upper and 2 <= len(upper) <= 5:
            symbols.append(upper)
    return _dedupe_symbols(symbols)


def _known_symbols(symbols_config_path: str) -> set[str]:
    symbols = set(_DEFAULT_SYMBOLS)
    path = Path(symbols_config_path)
    if not path.exists():
        return symbols
    text = path.read_text()
    symbols.update(match.group(1).upper() for match in _CONFIG_SYMBOL_RE.finditer(text))
    return symbols


def _dedupe_symbols(symbols: tuple[str, ...] | list[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    deduped: list[str] = []
    for symbol in symbols:
        upper = symbol.upper()
        if upper and upper not in seen:
            deduped.append(upper)
            seen.add(upper)
    return tuple(deduped)


def _infer_mode(lowered_query: str) -> AnalysisMode:
    if any(hint in lowered_query for hint in _DEEP_HINTS):
        return AnalysisMode.DEEP
    if any(hint in lowered_query for hint in _FAST_HINTS):
        return AnalysisMode.FAST
    if "analyze" in lowered_query or "analysis" in lowered_query:
        return AnalysisMode.DEEP
    return AnalysisMode.FAST


def _looks_like_positions_request(lowered_query: str) -> bool:
    return any(hint in lowered_query for hint in _POSITION_HINTS)


def _analysis_engine_path(symbol: str, mode: AnalysisMode) -> str:
    return (
        f"{symbol}: interaction.route_query -> AnalysisRequest(mode={mode.value}) -> "
        "analyze_with_mocks/analyze_with_configured_providers -> analyze_with_router -> "
        "DataRouter -> analysis engines -> response.format_analysis -> safety.assert_safe_response"
    )
