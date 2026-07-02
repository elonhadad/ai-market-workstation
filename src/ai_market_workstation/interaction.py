"""Thin natural-language interaction routing for Codex and CLI use."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path

from ai_market_workstation.analysis import (
    analyze_with_configured_providers,
    analyze_with_mocks,
    build_configured_router,
    build_mock_router,
)
from ai_market_workstation.analysis_session import (
    AnalysisSession,
    AnalysisSessionSymbol,
)
from ai_market_workstation.concise_response import (
    ConciseResponseKind,
    format_concise_response,
)
from ai_market_workstation.daily_attention import (
    DailyAttentionResult,
    analyze_daily_attention,
    format_daily_attention,
)
from ai_market_workstation.daily_state import (
    DailyStateBaseline,
    DailyStateResult,
    analyze_daily_state,
    format_daily_state,
)
from ai_market_workstation.event_mode import (
    EventModeResult,
    EventSessionCache,
    analyze_event_from_analysis,
    build_event_from_today,
    format_event_mode_follow_up,
    format_event_mode_with_disclosure,
    format_stale_event_session,
)
from ai_market_workstation.market_session import format_israel_time
from ai_market_workstation.models import (
    AnalysisMode,
    AnalysisRequest,
    AnalysisResult,
    PortfolioAnalysisRequest,
    PortfolioAnalysisResult,
    PortfolioComparisonBaseline,
    PortfolioQuestionKind,
    PortfolioTrendWindowPolicy,
    Position,
    ProviderResult,
)
from ai_market_workstation.portfolio import analyze_portfolio_with_router
from ai_market_workstation.portfolio_history import DEFAULT_PORTFOLIO_SCOPE_ID
from ai_market_workstation.portfolio_temporal import (
    PortfolioTemporalResult,
    run_portfolio_temporal,
)
from ai_market_workstation.response import format_analysis, format_portfolio_analysis, freshness_label
from ai_market_workstation.routing_contracts import (
    RoutingDestination,
    RoutingResolution,
    has_temporal_routing_signal,
    resolve_routing_contract,
)
from ai_market_workstation.safety import assert_safe_response
from ai_market_workstation.storage.portfolio_history import (
    DEFAULT_PORTFOLIO_HISTORY_DB,
    PortfolioHistoryStore,
)
from ai_market_workstation.storage.daily_state import (
    DEFAULT_DAILY_STATE_DB,
    DailyStateStore,
)
from ai_market_workstation.symbol_comparison import (
    SymbolComparisonItem,
    SymbolComparisonResult,
    compare_symbols,
    format_symbol_comparison,
)
from ai_market_workstation.today import (
    TodaySessionCache,
    TodayResult,
    analyze_today,
    format_stale_today_session,
    format_today,
    format_today_follow_up,
    format_today_with_disclosure,
)
from ai_market_workstation.trade_intel import (
    TradeIntelQuestionFocus,
    TradeIntelResult,
    analyze_trade_intel_from_analysis,
    format_trade_intel_answer,
)


class InteractionIntent(str, Enum):
    TODAY = "today"
    EVENT_MODE = "event_mode"
    ANALYSIS = "analysis"
    TRADE_INTEL = "trade_intel"
    SYMBOL_COMPARISON = "symbol_comparison"
    POSITIONS = "positions"
    PORTFOLIO_ANALYSIS = "portfolio_analysis"
    DAILY_ATTENTION = "daily_attention"
    DAILY_STATE = "daily_state"
    PORTFOLIO_HISTORY = "portfolio_history"
    PORTFOLIO_TREND = "portfolio_trend"
    PORTFOLIO_WEEKLY_SUMMARY = "portfolio_weekly_summary"
    PORTFOLIO_RECURRING_RISK = "portfolio_recurring_risk"
    PORTFOLIO_HEALTH = "portfolio_health"
    PORTFOLIO_REVIEW = "portfolio_review"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class InteractionPlan:
    query: str
    intent: InteractionIntent
    symbols: tuple[str, ...]
    mode: AnalysisMode
    engine_paths: tuple[str, ...]
    reason: str
    trade_intel_focus: TradeIntelQuestionFocus | None = None
    routing_destination: RoutingDestination | None = None
    portfolio_baseline: PortfolioComparisonBaseline | None = None
    lookback_days: int | None = None
    weekly_policy: PortfolioTrendWindowPolicy | None = None


@dataclass(frozen=True)
class InteractionResult:
    plan: InteractionPlan
    output: str
    analysis_results: tuple[AnalysisResult, ...] = ()
    portfolio_result: PortfolioAnalysisResult | None = None
    trade_intel_results: tuple[TradeIntelResult, ...] = ()
    comparison_result: SymbolComparisonResult | None = None
    temporal_result: PortfolioTemporalResult | None = None
    daily_attention_result: DailyAttentionResult | None = None
    daily_state_result: DailyStateResult | None = None
    today_result: TodayResult | None = None
    event_result: EventModeResult | None = None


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
_TRADE_INTEL_INVALIDATION_HINTS = (
    "invalidate",
    "invalidates",
    "invalidation",
    "setup invalid",
)
_TRADE_INTEL_CONFIRMATION_HINTS = (
    "confirmation needed",
    "what confirmation",
    "which confirmation",
    "need to confirm",
    "needs to confirm",
    "setup confirmed",
    "confirmed setup",
    "confirm the setup",
)
_TRADE_INTEL_SETUP_HINTS = (
    "setup",
    "breakout",
    "breakdown",
    "reclaim",
    "pullback",
    "range",
)
_COMPARISON_HINTS = (
    "compare",
    " versus ",
    " vs ",
    "which setup",
    "which of these",
    "rank these",
    "rank the",
    "deserves more attention",
)
_PORTFOLIO_SESSION_HINTS = (
    "premarket",
    "after-hours",
    "after hours",
    "extended-hours",
    "extended hours",
    "overnight",
    "outside regular",
    "session activity",
    "abnormal_move",
    "abnormal move",
)
_AMBIGUOUS_COMMON_WORD_TICKERS = {"NOW"}
_RAW_POSITIONS_HINTS = (
    "check my positions",
    "show my positions",
    "list my positions",
    "what are my positions",
    "check positions",
    "show positions",
    "list positions",
)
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
_DEFAULT_TODAY_SESSION_CACHE = TodaySessionCache()
_DEFAULT_EVENT_SESSION_CACHE = EventSessionCache()
_TODAY_REFRESH_HINTS = (
    "refresh today",
    "update today",
    "rerun today",
    "latest today",
    "today now",
    "current today",
    "ignore cache",
    "new today",
)
_TODAY_FOLLOW_UP_HINTS = (
    "what changed",
    "what should i recheck",
    "what got stronger",
    "what got weaker",
    "what failed",
    "what revived",
    "what became data-limited",
    "what became data limited",
    "what is no longer data-limited",
    "what is no longer data limited",
    "what is near confirmation",
    "what is data-limited",
    "what is data limited",
    "which one should i look at first",
    "show priorities",
    "show top priorities",
    "show top priorities again",
    "explain limitations",
    "explain the limitations",
    "show confidence",
    "show confidence caps",
    "why first",
    "why the first symbol",
    "why the top one",
    "why is it first",
    "why should i look there first",
    "why is that first",
    "why this one",
    "explain the first priority",
    "tell me more about the first one",
    "why the second one",
    "why the third one",
    "explain number two",
    "tell me more about #3",
)
_TODAY_FOLLOW_UP_EXCLUSIONS = (
    "yesterday",
    "last week",
    "this week",
    "week",
    "since yesterday",
    "since last week",
    "since this week",
    "since last review",
    "since my last review",
)
_TODAY_TICKER_FOLLOW_UP_STOPWORDS = {
    "moving",
    "serious",
    "break",
    "broke",
    "revive",
    "revived",
    "failed",
    "failing",
}


def clear_today_session_cache() -> None:
    """Clear the in-process Today warm session cache."""

    _DEFAULT_TODAY_SESSION_CACHE.clear()
    _DEFAULT_EVENT_SESSION_CACHE.clear()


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

    if (
        not symbols
        and len(context_symbols) >= 2
        and _looks_like_symbol_comparison(lowered)
    ):
        symbols = _dedupe_symbols(context_symbols)
    elif not symbols and context_symbols and any(hint in lowered for hint in _CONTEXT_HINTS):
        symbols = _dedupe_symbols(context_symbols)

    mode = _infer_mode(lowered)
    routing_resolution = resolve_routing_contract(
        clean_query,
        symbols=symbols,
    )
    temporal_plan = _temporal_interaction_plan(
        clean_query,
        mode=mode,
        resolution=routing_resolution,
    )
    if temporal_plan is not None:
        return temporal_plan
    if routing_resolution.contract.destination is RoutingDestination.TODAY:
        return InteractionPlan(
            query=clean_query,
            intent=InteractionIntent.TODAY,
            symbols=(),
            mode=AnalysisMode.DEEP,
            engine_paths=(_today_engine_path(),),
            reason=routing_resolution.reason,
            routing_destination=RoutingDestination.TODAY,
        )
    if routing_resolution.contract.destination is RoutingDestination.EVENT_MODE:
        return InteractionPlan(
            query=clean_query,
            intent=InteractionIntent.EVENT_MODE,
            symbols=symbols,
            mode=AnalysisMode.DEEP,
            engine_paths=tuple(_event_engine_path(symbol) for symbol in symbols),
            reason=routing_resolution.reason,
            routing_destination=RoutingDestination.EVENT_MODE,
        )
    if routing_resolution.contract.destination is RoutingDestination.DAILY_ATTENTION:
        return InteractionPlan(
            query=clean_query,
            intent=InteractionIntent.DAILY_ATTENTION,
            symbols=(),
            mode=AnalysisMode.DEEP,
            engine_paths=(_daily_attention_engine_path(),),
            reason=routing_resolution.reason,
            routing_destination=RoutingDestination.DAILY_ATTENTION,
        )
    if routing_resolution.contract.destination is RoutingDestination.DAILY_STATE:
        return InteractionPlan(
            query=clean_query,
            intent=InteractionIntent.DAILY_STATE,
            symbols=(),
            mode=AnalysisMode.DEEP,
            engine_paths=(_daily_state_engine_path(),),
            reason=routing_resolution.reason,
            routing_destination=RoutingDestination.DAILY_STATE,
        )
    if routing_resolution.fail_closed and has_temporal_routing_signal(clean_query):
        return InteractionPlan(
            query=clean_query,
            intent=InteractionIntent.UNKNOWN,
            symbols=(),
            mode=mode,
            engine_paths=(),
            reason=routing_resolution.reason,
            routing_destination=RoutingDestination.UNKNOWN_SAFE_FALLBACK,
        )

    if symbols:
        if len(symbols) >= 2 and _looks_like_symbol_comparison(lowered):
            return InteractionPlan(
                query=clean_query,
                intent=InteractionIntent.SYMBOL_COMPARISON,
                symbols=symbols,
                mode=AnalysisMode.DEEP,
                engine_paths=tuple(
                    _symbol_comparison_engine_path(symbol)
                    for symbol in symbols
                ),
                reason=(
                    "Explicit multi-symbol comparison routed to existing deep "
                    "analysis and MV-TIC outputs with no additional provider calls."
                ),
            )
        trade_intel_focus = _trade_intel_focus(lowered)
        if trade_intel_focus is not None:
            return InteractionPlan(
                query=clean_query,
                intent=InteractionIntent.TRADE_INTEL,
                symbols=symbols,
                mode=AnalysisMode.DEEP,
                engine_paths=tuple(
                    _trade_intel_engine_path(symbol, trade_intel_focus)
                    for symbol in symbols
                ),
                reason=(
                    "Trade-research question routed to the existing MV-TIC "
                    "engine and focused formatter."
                ),
                trade_intel_focus=trade_intel_focus,
            )
        return InteractionPlan(
            query=clean_query,
            intent=InteractionIntent.ANALYSIS,
            symbols=symbols,
            mode=mode,
            engine_paths=tuple(_analysis_engine_path(symbol, mode) for symbol in symbols),
            reason="Symbol analysis request routed to the existing analysis engine.",
        )

    if _looks_like_portfolio_analysis_request(lowered):
        return InteractionPlan(
            query=clean_query,
            intent=InteractionIntent.PORTFOLIO_ANALYSIS,
            symbols=(),
            mode=AnalysisMode.DEEP,
            engine_paths=(_portfolio_engine_path(AnalysisMode.DEEP),),
            reason="Portfolio-level risk/ranking request routed to the PI-1 portfolio analyzer.",
        )

    if _looks_like_raw_positions_request(lowered):
        return InteractionPlan(
            query=clean_query,
            intent=InteractionIntent.POSITIONS,
            symbols=(),
            mode=mode,
            engine_paths=("interaction.route_query -> DataRouter.get_positions",),
            reason="Portfolio/positions request with no explicit symbol.",
        )

    return InteractionPlan(
        query=clean_query,
        intent=InteractionIntent.UNKNOWN,
        symbols=(),
        mode=mode,
        engine_paths=(),
        reason="No symbol or supported portfolio intent was identified.",
    )


def force_portfolio_query(query: str) -> InteractionPlan:
    """Build a portfolio-analysis plan without symbol-first extraction."""

    clean_query = " ".join(query.split())
    return InteractionPlan(
        query=clean_query,
        intent=InteractionIntent.PORTFOLIO_ANALYSIS,
        symbols=(),
        mode=AnalysisMode.DEEP,
        engine_paths=(_portfolio_engine_path(AnalysisMode.DEEP),),
        reason="Forced portfolio briefing routed to the PI-1 portfolio analyzer.",
    )


def run_interaction(
    query: str,
    *,
    providers: str = "mock",
    config_path: str = "config/providers.yaml",
    degraded: bool = False,
    context_symbols: tuple[str, ...] = (),
    force_portfolio: bool = False,
    history_db_path: str | Path = DEFAULT_PORTFOLIO_HISTORY_DB,
    daily_state_db_path: str | Path = DEFAULT_DAILY_STATE_DB,
    portfolio_scope_id: str = DEFAULT_PORTFOLIO_SCOPE_ID,
    symbols_config_path: str | Path = "config/symbols.yaml",
    today_session_cache: TodaySessionCache | None = None,
    event_session_cache: EventSessionCache | None = None,
) -> InteractionResult:
    """Run a natural-language prompt through the existing engine path."""

    if providers not in {"mock", "configured"}:
        raise ValueError("providers must be 'mock' or 'configured'")

    clean_query = " ".join(query.split())
    today_cache = today_session_cache or _DEFAULT_TODAY_SESSION_CACHE
    event_cache = event_session_cache or _DEFAULT_EVENT_SESSION_CACHE
    today_cache_key = _today_cache_key(
        providers=providers,
        config_path=config_path,
        degraded=degraded,
        history_db_path=history_db_path,
        daily_state_db_path=daily_state_db_path,
        symbols_config_path=symbols_config_path,
    )
    if not force_portfolio:
        cached_follow_up = _try_today_follow_up_reuse(
            clean_query,
            today_cache=today_cache,
            today_cache_key=today_cache_key,
        )
        if cached_follow_up is not None:
            return cached_follow_up
        cached_event = _try_event_follow_up_reuse(
            clean_query,
            event_cache=event_cache,
            today_cache_key=today_cache_key,
            symbols_config_path=symbols_config_path,
        )
        if cached_event is not None:
            return cached_event

    plan = (
        force_portfolio_query(query)
        if force_portfolio
        else route_query(
            query,
            context_symbols=context_symbols,
            symbols_config_path=str(symbols_config_path),
        )
    )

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

    if plan.intent in _TEMPORAL_INTENTS:
        if plan.routing_destination is None:
            raise ValueError("Temporal interaction plan requires a routing destination.")
        temporal_result = run_portfolio_temporal(
            plan.routing_destination,
            db_path=history_db_path,
            scope_id=portfolio_scope_id,
            baseline=plan.portfolio_baseline or PortfolioComparisonBaseline.PREVIOUS,
            lookback_days=plan.lookback_days or 7,
            weekly_policy=(
                plan.weekly_policy
                or PortfolioTrendWindowPolicy.WEEK_TO_DATE
            ),
        )
        output = format_concise_response(
            temporal_result.output,
            _temporal_concise_kind(plan.intent),
        )
        assert_safe_response({"Portfolio temporal": output})
        return InteractionResult(
            plan=plan,
            output=output,
            temporal_result=temporal_result,
        )

    if plan.intent is InteractionIntent.TODAY:
        return _run_today_interaction(
            plan,
            providers=providers,
            config_path=config_path,
            degraded=degraded,
            history_db_path=history_db_path,
            daily_state_db_path=daily_state_db_path,
            symbols_config_path=symbols_config_path,
            today_session_cache=today_cache,
            today_cache_key=today_cache_key,
        )

    if plan.intent is InteractionIntent.EVENT_MODE:
        return _run_event_interaction(
            plan,
            providers=providers,
            config_path=config_path,
            degraded=degraded,
            today_session_cache=today_cache,
            event_session_cache=event_cache,
            today_cache_key=today_cache_key,
        )

    if plan.intent is InteractionIntent.DAILY_ATTENTION:
        router = (
            build_mock_router(degraded=degraded)
            if providers == "mock"
            else build_configured_router(config_path, degraded=degraded)
        )
        daily_attention_result = analyze_daily_attention(
            plan.query,
            router,
            symbols_config_path=symbols_config_path,
            degraded=degraded,
        )
        output = format_concise_response(
            format_daily_attention(daily_attention_result),
            ConciseResponseKind.DAILY_ATTENTION,
        )
        assert_safe_response({"Daily Attention": output})
        return InteractionResult(
            plan=plan,
            output=output,
            portfolio_result=daily_attention_result.portfolio_result,
            daily_attention_result=daily_attention_result,
        )

    if plan.intent is InteractionIntent.DAILY_STATE:
        router = (
            build_mock_router(degraded=degraded)
            if providers == "mock"
            else build_configured_router(config_path, degraded=degraded)
        )
        repository = DailyStateStore(daily_state_db_path)
        repository.initialize_database()
        daily_state_result = analyze_daily_state(
            plan.query,
            router,
            repository=repository,
            baseline=_daily_state_baseline(plan.query.lower()),
            persist_current=True,
        )
        output = format_concise_response(
            format_daily_state(daily_state_result),
            ConciseResponseKind.DAILY_STATE,
        )
        assert_safe_response({"Daily State": output})
        return InteractionResult(
            plan=plan,
            output=output,
            daily_state_result=daily_state_result,
        )

    if plan.intent is InteractionIntent.PORTFOLIO_ANALYSIS:
        result = _run_portfolio_analysis(
            plan,
            providers=providers,
            config_path=config_path,
            degraded=degraded,
        )
        raw_output = format_portfolio_analysis(result)
        if result.request.kind in {
            PortfolioQuestionKind.PREMARKET,
            PortfolioQuestionKind.AFTER_HOURS,
            PortfolioQuestionKind.EXTENDED_HOURS,
        }:
            output = format_concise_response(
                raw_output,
                ConciseResponseKind.SESSION,
            )
        else:
            output = format_concise_response(
                raw_output,
                ConciseResponseKind.PI1,
                answer_sections=_pi1_answer_sections(result.request.kind),
            )
        assert_safe_response({"Portfolio analysis": output})
        return InteractionResult(plan=plan, output=output, portfolio_result=result)

    analysis_session_lookup = _warm_analysis_session_lookup(today_cache, today_cache_key)
    analysis_session_age = (
        analysis_session_lookup.age_minutes
        if analysis_session_lookup is not None
        else None
    )
    results: list[AnalysisResult] = []
    trade_intel_results: list[TradeIntelResult] = []
    outputs: list[str] = []
    reused_session_symbols: list[str] = []
    for symbol in plan.symbols:
        session_symbol = (
            _analysis_session_symbol(analysis_session_lookup.result, symbol)
            if analysis_session_lookup is not None
            else None
        )
        if session_symbol is not None:
            result = session_symbol.analysis
            reused_session_symbols.append(symbol)
        else:
            request = AnalysisRequest(symbol=symbol, mode=plan.mode, degraded=degraded)
            result = (
                analyze_with_mocks(request)
                if providers == "mock"
                else analyze_with_configured_providers(request, config_path=config_path)
            )
        results.append(result)
        if plan.intent in {
            InteractionIntent.TRADE_INTEL,
            InteractionIntent.SYMBOL_COMPARISON,
        }:
            focus = plan.trade_intel_focus
            if (
                plan.intent is InteractionIntent.TRADE_INTEL
                and focus is None
            ):
                raise ValueError("Trade-intel interaction plan requires a focus.")
            trade_intel = (
                _trade_intel_from_session_symbol(session_symbol, plan.query)
                if session_symbol is not None
                else analyze_trade_intel_from_analysis(result, plan.query)
            )
            trade_intel_results.append(trade_intel)
            if plan.intent is InteractionIntent.TRADE_INTEL:
                assert focus is not None
                rendered = format_concise_response(
                    format_trade_intel_answer(trade_intel, focus),
                    ConciseResponseKind.MV_TIC,
                )
            else:
                rendered = ""
        else:
            rendered = format_analysis(result)
        if plan.intent is InteractionIntent.SYMBOL_COMPARISON:
            continue
        if len(plan.symbols) > 1:
            heading = (
                symbol
                if plan.intent is InteractionIntent.TRADE_INTEL
                else f"{symbol} ({plan.mode.value})"
            )
            outputs.append(f"{heading}\n{rendered}")
        else:
            outputs.append(rendered)

    comparison_result = None
    if plan.intent is InteractionIntent.SYMBOL_COMPARISON:
        comparison_result = compare_symbols(
            plan.query,
            tuple(
                SymbolComparisonItem(analysis=analysis, trade_intel=trade_intel)
                for analysis, trade_intel in zip(
                    results,
                    trade_intel_results,
                    strict=True,
                )
            ),
        )
        output = format_concise_response(
            format_symbol_comparison(comparison_result),
            ConciseResponseKind.SYMBOL_COMPARISON,
        )
    else:
        output = "\n\n---\n\n".join(outputs)
    if reused_session_symbols and analysis_session_age is not None:
        output = _with_analysis_session_disclosure(output, analysis_session_age)
        plan = _analysis_session_reuse_plan(
            plan,
            reused_session_symbols,
            analysis_session_age,
        )
    section_name = (
        "Symbol comparison"
        if plan.intent is InteractionIntent.SYMBOL_COMPARISON
        else (
            "Trade intelligence"
            if plan.intent is InteractionIntent.TRADE_INTEL
            else "Analysis"
        )
    )
    assert_safe_response({section_name: output})
    return InteractionResult(
        plan=plan,
        output=output,
        analysis_results=tuple(results),
        trade_intel_results=tuple(trade_intel_results),
        comparison_result=comparison_result,
    )


def _run_today_interaction(
    plan: InteractionPlan,
    *,
    providers: str,
    config_path: str,
    degraded: bool,
    history_db_path: str | Path,
    daily_state_db_path: str | Path,
    symbols_config_path: str | Path,
    today_session_cache: TodaySessionCache,
    today_cache_key: tuple[str, ...],
) -> InteractionResult:
    force_refresh = _is_today_refresh_query(plan.query.lower())
    lookup = today_session_cache.get(today_cache_key)
    if not force_refresh and lookup.warm and lookup.result is not None:
        output = format_today_with_disclosure(
            lookup.result,
            _reuse_today_disclosure(lookup.age_minutes),
        )
        assert_safe_response({"Today": output})
        return InteractionResult(
            plan=_today_reuse_plan(plan.query, lookup.age_minutes),
            output=output,
            today_result=lookup.result,
        )

    router = (
        build_mock_router(degraded=degraded)
        if providers == "mock"
        else build_configured_router(config_path, degraded=degraded)
    )
    repository = DailyStateStore(daily_state_db_path)
    repository.initialize_database()
    today_result = analyze_today(
        plan.query,
        router,
        repository=repository,
        portfolio_history_store=_portfolio_history_store_if_available(history_db_path),
        symbols_config_path=str(symbols_config_path),
        persist_current=True,
    )
    today_session_cache.store(today_cache_key, today_result)
    output = format_today_with_disclosure(
        today_result,
        "Fresh Today briefing generated.",
    )
    assert_safe_response({"Today": output})
    return InteractionResult(
        plan=plan,
        output=output,
        today_result=today_result,
    )


def _run_event_interaction(
    plan: InteractionPlan,
    *,
    providers: str,
    config_path: str,
    degraded: bool,
    today_session_cache: TodaySessionCache,
    event_session_cache: EventSessionCache,
    today_cache_key: tuple[str, ...],
) -> InteractionResult:
    if len(plan.symbols) != 1:
        raise ValueError("Event Mode interaction plan requires exactly one symbol.")
    symbol = plan.symbols[0]
    event_key = _event_cache_key(today_cache_key, symbol)
    event_lookup = event_session_cache.get(event_key)
    if event_lookup.warm and event_lookup.result is not None:
        output = format_event_mode_follow_up(
            event_lookup.result,
            plan.query,
            _reuse_event_disclosure(event_lookup.age_minutes),
        )
        assert_safe_response({"Event Mode": output})
        return InteractionResult(
            plan=_event_reuse_plan(plan.query, symbol, event_lookup.age_minutes),
            output=output,
            event_result=event_lookup.result,
        )

    today_lookup = today_session_cache.get(today_cache_key)
    session_symbol = (
        _analysis_session_symbol(today_lookup.result, symbol)
        if today_lookup.warm
        else None
    )
    if session_symbol is not None:
        trade_intel = _trade_intel_from_session_symbol(session_symbol, plan.query)
        event_result = analyze_event_from_analysis(
            plan.query,
            session_symbol.analysis,
            trade_intel,
        )
        event_session_cache.store(event_key, event_result)
        output = format_event_mode_follow_up(
            event_result,
            plan.query,
            _reuse_analysis_session_disclosure(today_lookup.age_minutes),
        )
        assert_safe_response({"Event Mode": output})
        return InteractionResult(
            plan=_event_analysis_session_reuse_plan(
                plan.query,
                symbol,
                today_lookup.age_minutes,
            ),
            output=output,
            analysis_results=(session_symbol.analysis,),
            trade_intel_results=(trade_intel,),
            today_result=today_lookup.result,
            event_result=event_result,
        )

    if today_lookup.warm and today_lookup.result is not None:
        event_result = build_event_from_today(
            today_lookup.result,
            plan.query,
            symbol,
        )
        if event_result is not None:
            event_session_cache.store(event_key, event_result)
            output = format_event_mode_follow_up(
                event_result,
                plan.query,
                _reuse_today_disclosure(today_lookup.age_minutes),
            )
            assert_safe_response({"Event Mode": output})
            return InteractionResult(
                plan=_event_today_reuse_plan(
                    plan.query,
                    symbol,
                    today_lookup.age_minutes,
                ),
                output=output,
                today_result=today_lookup.result,
                event_result=event_result,
            )

    request = AnalysisRequest(symbol=symbol, mode=AnalysisMode.DEEP, degraded=degraded)
    analysis = (
        analyze_with_mocks(request)
        if providers == "mock"
        else analyze_with_configured_providers(request, config_path=config_path)
    )
    trade_intel = analyze_trade_intel_from_analysis(analysis, plan.query)
    event_result = analyze_event_from_analysis(plan.query, analysis, trade_intel)
    event_session_cache.store(event_key, event_result)
    output = format_event_mode_follow_up(
        event_result,
        plan.query,
        "Fresh Event Mode briefing generated.",
    )
    assert_safe_response({"Event Mode": output})
    return InteractionResult(
        plan=plan,
        output=output,
        analysis_results=(analysis,),
        trade_intel_results=(trade_intel,),
        event_result=event_result,
    )


def _try_today_follow_up_reuse(
    query: str,
    *,
    today_cache: TodaySessionCache,
    today_cache_key: tuple[str, ...],
) -> InteractionResult | None:
    lowered = query.lower()
    if not _is_today_follow_up_query(lowered):
        return None
    lookup = today_cache.get(today_cache_key)
    if lookup.warm and lookup.result is not None:
        plan = _today_reuse_plan(query, lookup.age_minutes)
        output = format_today_follow_up(
            lookup.result,
            query,
            _reuse_today_disclosure(lookup.age_minutes),
        )
        assert_safe_response({"Today": output})
        return InteractionResult(
            plan=plan,
            output=output,
            today_result=lookup.result,
        )
    if lookup.stale:
        plan = _today_stale_plan(query, lookup.age_minutes)
        output = format_stale_today_session(lookup.age_minutes)
        assert_safe_response({"Today": output})
        return InteractionResult(plan=plan, output=output)
    return None


def _try_event_follow_up_reuse(
    query: str,
    *,
    event_cache: EventSessionCache,
    today_cache_key: tuple[str, ...],
    symbols_config_path: str | Path,
) -> InteractionResult | None:
    lowered = query.lower()
    if not _looks_like_event_request(lowered) and not _looks_like_event_follow_up(lowered):
        return None
    symbols = _extract_symbols(query, symbols_config_path=str(symbols_config_path))
    lookup = (
        event_cache.get(_event_cache_key(today_cache_key, symbols[0]))
        if len(symbols) == 1
        else event_cache.latest()
    )
    if lookup.warm and lookup.result is not None:
        output = format_event_mode_follow_up(
            lookup.result,
            query,
            _reuse_event_disclosure(lookup.age_minutes),
        )
        assert_safe_response({"Event Mode": output})
        return InteractionResult(
            plan=_event_reuse_plan(
                query,
                lookup.result.symbol,
                lookup.age_minutes,
            ),
            output=output,
            event_result=lookup.result,
        )
    if lookup.stale:
        output = format_stale_event_session(lookup.age_minutes)
        assert_safe_response({"Event Mode": output})
        return InteractionResult(
            plan=_event_stale_plan(
                query,
                lookup.result.symbol if lookup.result is not None else "",
                lookup.age_minutes,
            ),
            output=output,
            event_result=lookup.result,
        )
    return None


def _today_cache_key(
    *,
    providers: str,
    config_path: str,
    degraded: bool,
    history_db_path: str | Path,
    daily_state_db_path: str | Path,
    symbols_config_path: str | Path,
) -> tuple[str, ...]:
    return (
        str(Path.cwd().resolve()),
        providers,
        str(degraded),
        str(Path(config_path).expanduser().resolve()),
        str(Path(history_db_path).expanduser().resolve()),
        str(Path(daily_state_db_path).expanduser().resolve()),
        str(Path(symbols_config_path).expanduser().resolve()),
    )


def _portfolio_history_store_if_available(
    history_db_path: str | Path,
) -> PortfolioHistoryStore | None:
    path = Path(history_db_path).expanduser()
    if not path.exists():
        return None
    return PortfolioHistoryStore(path)


def _event_cache_key(today_cache_key: tuple[str, ...], symbol: str) -> tuple[str, ...]:
    return (*today_cache_key, "event", symbol.upper())


def _warm_analysis_session_lookup(
    today_cache: TodaySessionCache,
    today_cache_key: tuple[str, ...],
):
    lookup = today_cache.get(today_cache_key)
    if (
        lookup.warm
        and lookup.result is not None
        and lookup.result.analysis_session is not None
    ):
        return lookup
    return None


def _analysis_session_symbol(
    today_result: TodayResult | None,
    symbol: str,
) -> AnalysisSessionSymbol | None:
    if today_result is None or today_result.analysis_session is None:
        return None
    return today_result.analysis_session.get(symbol)


def _trade_intel_from_session_symbol(
    session_symbol: AnalysisSessionSymbol,
    question: str,
) -> TradeIntelResult:
    if session_symbol.trade_intel is not None:
        return session_symbol.trade_intel
    return analyze_trade_intel_from_analysis(session_symbol.analysis, question)


def _is_today_refresh_query(lowered_query: str) -> bool:
    return any(hint in lowered_query for hint in _TODAY_REFRESH_HINTS)


def _looks_like_event_request(lowered_query: str) -> bool:
    return any(
        hint in lowered_query
        for hint in (
            "what happened to",
            "why is",
            " moving",
            "dropped",
            "dropped hard",
            "gap up",
            "gaps up",
            "gapped up",
            "gap down",
            "gapped down",
            "move serious",
            "this move serious",
            "setup break",
            "setup broke",
            "setup failed",
            "did the setup break",
            "did the setup fail",
            "did it break",
            "did it fail",
            "did it revive",
            "revived",
            "revive",
            "what changed on",
        )
    ) and ("why is" not in lowered_query or " moving" in lowered_query)


def _looks_like_event_follow_up(lowered_query: str) -> bool:
    normalized = lowered_query.strip(" ?.!")
    return normalized in {
        "why moving",
        "why is it moving",
        "why is this moving",
        "why is that moving",
        "is this move serious",
        "serious",
        "is it serious",
        "why is this serious",
        "why is that serious",
        "is that serious",
        "is this serious",
        "did the setup break",
        "did it break",
        "did it fail",
        "did it revive",
        "what should i recheck for this event",
        "what changed on this",
    }


def _is_today_follow_up_query(lowered_query: str) -> bool:
    if _is_today_refresh_query(lowered_query):
        return False
    if any(exclusion in lowered_query for exclusion in _TODAY_FOLLOW_UP_EXCLUSIONS):
        return False
    normalized = lowered_query.strip(" ?.!")
    if normalized in _TODAY_FOLLOW_UP_HINTS:
        return True
    ticker_follow_up = re.match(r"^why\s+([a-z][a-z0-9.]{0,5})$", normalized)
    if ticker_follow_up is not None:
        return ticker_follow_up.group(1) not in _TODAY_TICKER_FOLLOW_UP_STOPWORDS
    return (
        (normalized.startswith("why ") and " first" in normalized)
        or _looks_like_today_priority_reference_follow_up(normalized)
    )


def _looks_like_today_priority_reference_follow_up(normalized_query: str) -> bool:
    return any(
        re.match(pattern, normalized_query)
        for pattern in (
            r"^why\s+the\s+(?:first|second|third|fourth|fifth|top)(?:\s+(?:symbol|one|priority))?$",
            r"^why\s+the\s+(?:one|two|three|four|five)$",
            r"^why\s+is\s+(?:it|that)\s+first$",
            r"^why\s+should\s+i\s+look\s+there\s+first$",
            r"^why\s+this\s+one$",
            r"^explain\s+(?:the\s+)?(?:first|second|third|fourth|fifth|top)\s+(?:symbol|one|priority)$",
            r"^explain\s+number\s+(?:one|two|three|four|five)$",
            r"^explain\s+#?[1-5]$",
            r"^tell\s+me\s+more\s+about\s+(?:the\s+)?(?:first|second|third|fourth|fifth|top)\s+(?:symbol|one|priority)$",
            r"^tell\s+me\s+more\s+about\s+#?[1-5]$",
        )
    )


def _today_reuse_plan(query: str, age_minutes: int) -> InteractionPlan:
    return InteractionPlan(
        query=" ".join(query.split()),
        intent=InteractionIntent.TODAY,
        symbols=(),
        mode=AnalysisMode.DEEP,
        engine_paths=(_today_reuse_engine_path(age_minutes),),
        reason="Warm Today session state was reused for a Today follow-up.",
        routing_destination=RoutingDestination.TODAY,
    )


def _today_stale_plan(query: str, age_minutes: int) -> InteractionPlan:
    return InteractionPlan(
        query=" ".join(query.split()),
        intent=InteractionIntent.TODAY,
        symbols=(),
        mode=AnalysisMode.DEEP,
        engine_paths=(_today_stale_engine_path(age_minutes),),
        reason="Warm Today session state is stale; follow-up failed closed.",
        routing_destination=RoutingDestination.TODAY,
    )


def _event_reuse_plan(query: str, symbol: str, age_minutes: int) -> InteractionPlan:
    return InteractionPlan(
        query=" ".join(query.split()),
        intent=InteractionIntent.EVENT_MODE,
        symbols=(symbol.upper(),) if symbol else (),
        mode=AnalysisMode.DEEP,
        engine_paths=(_event_reuse_engine_path(age_minutes),),
        reason="Warm Event Mode state was reused for an event follow-up.",
        routing_destination=RoutingDestination.EVENT_MODE,
    )


def _event_today_reuse_plan(
    query: str,
    symbol: str,
    age_minutes: int,
) -> InteractionPlan:
    return InteractionPlan(
        query=" ".join(query.split()),
        intent=InteractionIntent.EVENT_MODE,
        symbols=(symbol.upper(),),
        mode=AnalysisMode.DEEP,
        engine_paths=(_event_today_reuse_engine_path(age_minutes),),
        reason="Warm Today state was sufficient for this single-symbol event briefing.",
        routing_destination=RoutingDestination.EVENT_MODE,
    )


def _event_analysis_session_reuse_plan(
    query: str,
    symbol: str,
    age_minutes: int,
) -> InteractionPlan:
    return InteractionPlan(
        query=" ".join(query.split()),
        intent=InteractionIntent.EVENT_MODE,
        symbols=(symbol.upper(),),
        mode=AnalysisMode.DEEP,
        engine_paths=(_analysis_session_event_reuse_engine_path(age_minutes),),
        reason="Warm analysis session was reused for this event briefing.",
        routing_destination=RoutingDestination.EVENT_MODE,
    )


def _event_stale_plan(query: str, symbol: str, age_minutes: int) -> InteractionPlan:
    return InteractionPlan(
        query=" ".join(query.split()),
        intent=InteractionIntent.EVENT_MODE,
        symbols=(symbol.upper(),) if symbol else (),
        mode=AnalysisMode.DEEP,
        engine_paths=(_event_stale_engine_path(age_minutes),),
        reason="Warm Event Mode state is stale; follow-up failed closed.",
        routing_destination=RoutingDestination.EVENT_MODE,
    )


def _analysis_session_reuse_plan(
    plan: InteractionPlan,
    symbols: list[str],
    age_minutes: int,
) -> InteractionPlan:
    reused = ", ".join(dict.fromkeys(symbols))
    return replace(
        plan,
        engine_paths=(
            _analysis_session_reuse_engine_path(age_minutes, reused),
            *plan.engine_paths,
        ),
        reason=(
            f"Warm analysis session was reused for {reused}; missing symbols, "
            "if any, used the existing analysis path."
        ),
    )


def _reuse_today_disclosure(age_minutes: int) -> str:
    return f"Using Today state from {_minute_label(age_minutes)} ago."


def _reuse_event_disclosure(age_minutes: int) -> str:
    return f"Using Event Mode state from {_minute_label(age_minutes)} ago."


def _reuse_analysis_session_disclosure(age_minutes: int) -> str:
    return f"Using analysis session from {_minute_label(age_minutes)} ago."


def _with_analysis_session_disclosure(output: str, age_minutes: int) -> str:
    disclosure = _interaction_sentence(_reuse_analysis_session_disclosure(age_minutes))
    if output.startswith("Answer: "):
        return output.replace("Answer: ", f"Answer: {disclosure}\n", 1)
    return f"{disclosure}\n{output}"


def _interaction_sentence(value: str) -> str:
    clean = " ".join(value.split())
    if not clean:
        return ""
    return clean if clean.endswith((".", "!", "?")) else clean + "."


def _minute_label(age_minutes: int) -> str:
    if age_minutes == 1:
        return "1 minute"
    return f"{age_minutes} minutes"


def _run_positions(*, providers: str, config_path: str, degraded: bool) -> str:
    router = (
        build_mock_router(degraded=degraded)
        if providers == "mock"
        else build_configured_router(config_path, degraded=degraded)
    )
    return _format_positions(router.get_positions())


def _run_portfolio_analysis(
    plan: InteractionPlan,
    *,
    providers: str,
    config_path: str,
    degraded: bool,
) -> PortfolioAnalysisResult:
    router = (
        build_mock_router(degraded=degraded)
        if providers == "mock"
        else build_configured_router(config_path, degraded=degraded)
    )
    request = PortfolioAnalysisRequest(
        question=plan.query,
        kind=_portfolio_question_kind(plan.query.lower()),
        mode=plan.mode,
        degraded=degraded,
    )
    return analyze_portfolio_with_router(request, router)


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


def _trade_intel_focus(
    lowered_query: str,
) -> TradeIntelQuestionFocus | None:
    if any(hint in lowered_query for hint in _TRADE_INTEL_INVALIDATION_HINTS):
        return TradeIntelQuestionFocus.INVALIDATION
    if any(hint in lowered_query for hint in _TRADE_INTEL_CONFIRMATION_HINTS):
        return TradeIntelQuestionFocus.CONFIRMATION
    if any(hint in lowered_query for hint in _TRADE_INTEL_SETUP_HINTS):
        return TradeIntelQuestionFocus.SETUP
    return None


def _looks_like_symbol_comparison(lowered_query: str) -> bool:
    return any(hint in lowered_query for hint in _COMPARISON_HINTS)


_TEMPORAL_INTENTS = {
    InteractionIntent.PORTFOLIO_HISTORY,
    InteractionIntent.PORTFOLIO_TREND,
    InteractionIntent.PORTFOLIO_WEEKLY_SUMMARY,
    InteractionIntent.PORTFOLIO_RECURRING_RISK,
    InteractionIntent.PORTFOLIO_HEALTH,
    InteractionIntent.PORTFOLIO_REVIEW,
}
_TEMPORAL_DESTINATION_INTENTS = {
    RoutingDestination.PI2_CHANGE_HISTORY: InteractionIntent.PORTFOLIO_HISTORY,
    RoutingDestination.PI3_TREND: InteractionIntent.PORTFOLIO_TREND,
    RoutingDestination.PI3_WEEKLY_SUMMARY: InteractionIntent.PORTFOLIO_WEEKLY_SUMMARY,
    RoutingDestination.PI3_RECURRING_RISK: InteractionIntent.PORTFOLIO_RECURRING_RISK,
    RoutingDestination.PI3_HEALTH: InteractionIntent.PORTFOLIO_HEALTH,
    RoutingDestination.PI3_REVIEW: InteractionIntent.PORTFOLIO_REVIEW,
}


def _temporal_interaction_plan(
    query: str,
    *,
    mode: AnalysisMode,
    resolution: RoutingResolution,
) -> InteractionPlan | None:
    destination = resolution.contract.destination
    intent = _TEMPORAL_DESTINATION_INTENTS.get(destination)
    if intent is None:
        return None

    lowered = query.lower()
    baseline = None
    lookback_days = None
    weekly_policy = None
    if destination is RoutingDestination.PI2_CHANGE_HISTORY:
        baseline = _portfolio_history_baseline(lowered)
    elif destination is RoutingDestination.PI3_RECURRING_RISK:
        lookback_days = 30
    elif destination is RoutingDestination.PI3_TREND:
        lookback_days = 7
    elif destination is RoutingDestination.PI3_WEEKLY_SUMMARY:
        weekly_policy = (
            PortfolioTrendWindowPolicy.LAST_COMPLETED_WEEK
            if "last week" in lowered or "completed week" in lowered
            else PortfolioTrendWindowPolicy.WEEK_TO_DATE
        )

    return InteractionPlan(
        query=query,
        intent=intent,
        symbols=(),
        mode=mode,
        engine_paths=(_temporal_engine_path(destination),),
        reason=resolution.reason,
        routing_destination=destination,
        portfolio_baseline=baseline,
        lookback_days=lookback_days,
        weekly_policy=weekly_policy,
    )


def _portfolio_history_baseline(
    lowered_query: str,
) -> PortfolioComparisonBaseline:
    if "yesterday" in lowered_query:
        return PortfolioComparisonBaseline.YESTERDAY
    if "last review" in lowered_query:
        return PortfolioComparisonBaseline.LAST_REVIEW
    return PortfolioComparisonBaseline.PREVIOUS


def _daily_state_baseline(lowered_query: str) -> DailyStateBaseline:
    if "yesterday" in lowered_query:
        return "yesterday"
    if "last review" in lowered_query:
        return "last_review"
    return "previous"


def _temporal_concise_kind(
    intent: InteractionIntent,
) -> ConciseResponseKind:
    kinds = {
        InteractionIntent.PORTFOLIO_HISTORY: ConciseResponseKind.PI2,
        InteractionIntent.PORTFOLIO_TREND: ConciseResponseKind.PI3_TREND,
        InteractionIntent.PORTFOLIO_WEEKLY_SUMMARY: ConciseResponseKind.PI3_WEEKLY_SUMMARY,
        InteractionIntent.PORTFOLIO_RECURRING_RISK: ConciseResponseKind.PI3_RECURRING_RISK,
        InteractionIntent.PORTFOLIO_HEALTH: ConciseResponseKind.PI3_HEALTH,
        InteractionIntent.PORTFOLIO_REVIEW: ConciseResponseKind.PI3_REVIEW,
    }
    return kinds[intent]


def _pi1_answer_sections(
    kind: PortfolioQuestionKind,
) -> tuple[str, ...]:
    answers = {
        PortfolioQuestionKind.BIGGEST_RISK: ("Biggest risk",),
        PortfolioQuestionKind.ATTENTION: ("Attention first",),
        PortfolioQuestionKind.STRONGEST: ("Strongest holding",),
        PortfolioQuestionKind.CLOSEST_TO_SUPPORT: ("Biggest risk",),
        PortfolioQuestionKind.HURTING: ("Biggest risk",),
        PortfolioQuestionKind.CARRYING: ("Biggest risk",),
        PortfolioQuestionKind.RANK_RISK: ("Biggest risk",),
        PortfolioQuestionKind.RANK_STRENGTH: ("Biggest risk",),
        PortfolioQuestionKind.CHANGES: ("What changed / latest session context",),
    }
    return answers.get(kind, ("Portfolio summary",))


def _looks_like_raw_positions_request(lowered_query: str) -> bool:
    if not any(hint in lowered_query for hint in _POSITION_HINTS):
        return False
    if _looks_like_portfolio_analysis_request(lowered_query):
        return False
    return any(hint in lowered_query for hint in _RAW_POSITIONS_HINTS)


def _looks_like_portfolio_analysis_request(lowered_query: str) -> bool:
    if "can i buy" in lowered_query:
        return False
    if any(hint in lowered_query for hint in _PORTFOLIO_SESSION_HINTS):
        return True
    if "what changed since yesterday" in lowered_query:
        return True
    if "biggest risk" in lowered_query:
        return True
    if "worry" in lowered_query or "worried" in lowered_query:
        return any(hint in lowered_query for hint in _POSITION_HINTS)
    if "attention first" in lowered_query or "deserves attention" in lowered_query:
        return True
    if "strongest position" in lowered_query or "strongest holding" in lowered_query:
        return True
    if "closest to support" in lowered_query:
        return "holding" in lowered_query or any(hint in lowered_query for hint in _POSITION_HINTS)
    if "hurting" in lowered_query:
        return any(hint in lowered_query for hint in _POSITION_HINTS)
    if "carrying" in lowered_query:
        return any(hint in lowered_query for hint in _POSITION_HINTS)
    if "rank" in lowered_query and any(hint in lowered_query for hint in _POSITION_HINTS):
        return "risk" in lowered_query or "strength" in lowered_query
    return False


def _portfolio_question_kind(lowered_query: str) -> PortfolioQuestionKind:
    if "premarket" in lowered_query:
        return PortfolioQuestionKind.PREMARKET
    if "after-hours" in lowered_query or "after hours" in lowered_query:
        return PortfolioQuestionKind.AFTER_HOURS
    if any(
        hint in lowered_query
        for hint in (
            "extended-hours",
            "extended hours",
            "overnight",
            "outside regular",
            "session activity",
            "abnormal_move",
            "abnormal move",
        )
    ):
        return PortfolioQuestionKind.EXTENDED_HOURS
    if "what changed" in lowered_query or "since yesterday" in lowered_query:
        return PortfolioQuestionKind.CHANGES
    if "attention" in lowered_query:
        return PortfolioQuestionKind.ATTENTION
    if "strongest" in lowered_query:
        return PortfolioQuestionKind.STRONGEST
    if "closest to support" in lowered_query:
        return PortfolioQuestionKind.CLOSEST_TO_SUPPORT
    if "hurting" in lowered_query:
        return PortfolioQuestionKind.HURTING
    if "carrying" in lowered_query:
        return PortfolioQuestionKind.CARRYING
    if "rank" in lowered_query and "risk" in lowered_query:
        return PortfolioQuestionKind.RANK_RISK
    if "rank" in lowered_query and "strength" in lowered_query:
        return PortfolioQuestionKind.RANK_STRENGTH
    if "biggest risk" in lowered_query or "worry" in lowered_query or "worried" in lowered_query:
        return PortfolioQuestionKind.BIGGEST_RISK
    return PortfolioQuestionKind.BRIEFING


def _daily_attention_engine_path() -> str:
    return (
        "interaction.route_query -> routing_contracts.resolve_routing_contract -> "
        "daily_attention.analyze_daily_attention -> analyze_portfolio_with_router once -> "
        "reuse held AnalysisResult objects -> analyze_with_router for enabled non-held symbols -> "
        "analyze_trade_intel_from_analysis -> daily_attention.format_daily_attention -> "
        "concise_response.format_concise_response -> safety.assert_safe_response"
    )


def _daily_state_engine_path() -> str:
    return (
        "interaction.route_query -> routing_contracts.resolve_routing_contract -> "
        "daily_state.analyze_daily_state -> daily_attention.analyze_daily_attention -> "
        "daily_state.build_daily_state_snapshot_from_attention -> "
        "DailyStateStore.insert_snapshot(local SQLite only) -> "
        "DailyStateStore baseline lookup -> daily_state.compare_daily_state_snapshots -> "
        "daily_state.format_daily_state -> concise_response.format_concise_response -> "
        "safety.assert_safe_response"
    )


def _today_engine_path() -> str:
    return (
        "interaction.route_query -> routing_contracts.resolve_routing_contract -> "
        "today.analyze_today -> daily_state.analyze_daily_state -> "
        "daily_attention.analyze_daily_attention -> "
        "daily_state.build_daily_state_snapshot_from_attention -> "
        "DailyStateStore.insert_snapshot(local SQLite only) -> "
        "DailyStateStore baseline lookup -> daily_state.compare_daily_state_snapshots -> "
        "today.format_today -> safety.assert_safe_response"
    )


def _event_engine_path(symbol: str) -> str:
    return (
        "interaction.route_query -> routing_contracts.resolve_routing_contract -> "
        f"event_mode({symbol}).analyze_with_mocks/analyze_with_configured_providers -> "
        "trade_intel.analyze_trade_intel_from_analysis -> "
        "event_mode.analyze_event_from_analysis -> event_mode.format_event_mode -> "
        "safety.assert_safe_response"
    )


def _today_reuse_engine_path(age_minutes: int) -> str:
    return (
        "interaction.run_interaction -> today_session_cache.reuse "
        f"(age={age_minutes}m) -> today.format_today_follow_up -> safety.assert_safe_response"
    )


def _event_reuse_engine_path(age_minutes: int) -> str:
    return (
        "interaction.run_interaction -> event_session_cache.reuse "
        f"(age={age_minutes}m) -> event_mode.format_event_mode -> safety.assert_safe_response"
    )


def _event_today_reuse_engine_path(age_minutes: int) -> str:
    return (
        "interaction.run_interaction -> today_session_cache.reuse "
        f"(age={age_minutes}m) -> event_mode.build_event_from_today -> "
        "event_mode.format_event_mode -> safety.assert_safe_response"
    )


def _analysis_session_event_reuse_engine_path(age_minutes: int) -> str:
    return (
        "interaction.run_interaction -> today_session_cache.analysis_session_reuse "
        f"(age={age_minutes}m) -> event_mode.analyze_event_from_analysis -> "
        "event_mode.format_event_mode -> safety.assert_safe_response"
    )


def _analysis_session_reuse_engine_path(age_minutes: int, symbols: str) -> str:
    return (
        "interaction.run_interaction -> today_session_cache.analysis_session_reuse "
        f"(age={age_minutes}m, symbols={symbols})"
    )


def _event_stale_engine_path(age_minutes: int) -> str:
    return (
        "interaction.run_interaction -> event_session_cache.stale "
        f"(age={age_minutes}m) -> event_mode.format_stale_event_session -> "
        "safety.assert_safe_response"
    )


def _today_stale_engine_path(age_minutes: int) -> str:
    return (
        "interaction.run_interaction -> today_session_cache.stale "
        f"(age={age_minutes}m) -> today.format_stale_today_session -> "
        "safety.assert_safe_response"
    )


def _analysis_engine_path(symbol: str, mode: AnalysisMode) -> str:
    return (
        f"{symbol}: interaction.route_query -> AnalysisRequest(mode={mode.value}) -> "
        "analyze_with_mocks/analyze_with_configured_providers -> analyze_with_router -> "
        "DataRouter -> analysis engines -> response.format_analysis -> safety.assert_safe_response"
    )


def _trade_intel_engine_path(
    symbol: str,
    focus: TradeIntelQuestionFocus,
) -> str:
    return (
        f"{symbol}: interaction.route_query -> AnalysisRequest(mode=deep) -> "
        "analyze_with_mocks/analyze_with_configured_providers -> "
        "analyze_trade_intel_from_analysis -> "
        f"trade_intel.format_trade_intel_answer(focus={focus.value}) -> "
        "safety.assert_safe_response"
    )


def _symbol_comparison_engine_path(symbol: str) -> str:
    return (
        f"{symbol}: interaction.route_query -> AnalysisRequest(mode=deep) -> "
        "analyze_with_mocks/analyze_with_configured_providers -> "
        "analyze_trade_intel_from_analysis -> symbol_comparison.compare_symbols -> "
        "symbol_comparison.format_symbol_comparison -> safety.assert_safe_response"
    )


def _portfolio_engine_path(mode: AnalysisMode) -> str:
    return (
        f"interaction.route_query -> PortfolioAnalysisRequest(mode={mode.value}) -> "
        "build_mock_router/build_configured_router -> analyze_portfolio_with_router -> "
        "DataRouter.get_positions -> analyze_with_router per held symbol -> "
        "portfolio rankings -> response.format_portfolio_analysis -> safety.assert_safe_response"
    )


def _temporal_engine_path(destination: RoutingDestination) -> str:
    paths = {
        RoutingDestination.PI2_CHANGE_HISTORY: (
            "interaction.route_query -> routing_contracts.resolve_routing_contract -> "
            "portfolio_temporal.run_portfolio_temporal -> "
            "portfolio_history.compare_portfolio_history -> "
            "response.format_portfolio_comparison -> safety.assert_safe_response"
        ),
        RoutingDestination.PI3_TREND: (
            "interaction.route_query -> routing_contracts.resolve_routing_contract -> "
            "portfolio_temporal.run_portfolio_temporal -> "
            "portfolio_pi3.select_trend_window -> portfolio_pi3.compute_portfolio_trends -> "
            "portfolio_pi3_formatters.format_pi3_trend_report -> safety.assert_safe_response"
        ),
        RoutingDestination.PI3_WEEKLY_SUMMARY: (
            "interaction.route_query -> routing_contracts.resolve_routing_contract -> "
            "portfolio_temporal.run_portfolio_temporal -> "
            "portfolio_pi3.build_weekly_portfolio_summary -> "
            "portfolio_pi3_formatters.format_pi3_weekly_summary_report -> "
            "safety.assert_safe_response"
        ),
        RoutingDestination.PI3_RECURRING_RISK: (
            "interaction.route_query -> routing_contracts.resolve_routing_contract -> "
            "portfolio_temporal.run_portfolio_temporal -> "
            "portfolio_pi3.compute_recurring_risks -> "
            "portfolio_pi3_formatters.format_pi3_recurring_risk_report -> "
            "safety.assert_safe_response"
        ),
        RoutingDestination.PI3_HEALTH: (
            "interaction.route_query -> routing_contracts.resolve_routing_contract -> "
            "portfolio_temporal.run_portfolio_temporal -> "
            "portfolio_pi3.score_portfolio_health -> "
            "portfolio_pi3_formatters.format_pi3_health_report -> "
            "safety.assert_safe_response"
        ),
        RoutingDestination.PI3_REVIEW: (
            "interaction.route_query -> routing_contracts.resolve_routing_contract -> "
            "portfolio_temporal.run_portfolio_temporal -> "
            "portfolio_pi3.build_review_assistant -> "
            "portfolio_pi3_formatters.format_pi3_review_assistant_report -> "
            "safety.assert_safe_response"
        ),
    }
    return paths[destination]
