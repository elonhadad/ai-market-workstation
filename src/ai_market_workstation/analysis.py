"""Router-mediated analysis workflow."""

from __future__ import annotations

from contextlib import nullcontext

from ai_market_workstation.confidence import compute_confidence
from ai_market_workstation.confidence_wording import (
    compress_trader_limitations,
    format_read_quality,
    trader_confidence_limit,
    trader_limitation,
    trader_provider_label,
)
from ai_market_workstation.config import load_finnhub_config, load_ibkr_config, load_yahoo_config
from ai_market_workstation.contradictions import detect_contradictions
from ai_market_workstation.explainability import build_explainability
from ai_market_workstation.extended_hours import analyze_extended_hours
from ai_market_workstation.memory import MarketMemoryStore, build_default_memory_store
from ai_market_workstation.market_session import current_market_session, format_datetime_israel, format_israel_time
from ai_market_workstation.models import (
    AnalysisMode,
    AnalysisRequest,
    AnalysisResult,
    ConfidenceBreakdown,
    DataStatus,
    ExplainabilitySummary,
    MemorySummary,
    NarrativeSummary,
    Position,
    SectorContext,
    TechnicalSummary,
    WatchlistSummary,
)
from ai_market_workstation.narratives import detect_narratives
from ai_market_workstation.news import analyze_news
from ai_market_workstation.providers.finnhub import FinnhubNewsProvider
from ai_market_workstation.providers.ibkr import IbkrProvider
from ai_market_workstation.providers.mock import (
    MockCandleProvider,
    MockNewsProvider,
    MockPortfolioProvider,
    build_mock_quote_providers,
)
from ai_market_workstation.providers.unavailable import UnavailablePortfolioProvider
from ai_market_workstation.providers.yahoo import YahooFallbackProvider
from ai_market_workstation.router import DataRouter
from ai_market_workstation.response import freshness_label
from ai_market_workstation.safety import assert_safe_response
from ai_market_workstation.sector import analyze_sector_context, analyze_watchlist
from ai_market_workstation.taxonomy import taxonomy_for
from ai_market_workstation.technical import analyze_candles, analyze_multi_timeframe, TechnicalAnalysis


TIMEFRAMES_FAST = {"5m": ("5 mins", "1 D"), "15m": ("15 mins", "1 D")}
TIMEFRAMES_DEEP = {
    "5m": ("5 mins", "1 D"),
    "15m": ("15 mins", "1 D"),
    "1H": ("1 hour", "1 D"),
    "daily": ("1 day", "5 D"),
}


def build_mock_router(degraded: bool = False) -> DataRouter:
    return DataRouter(
        quote_providers=build_mock_quote_providers(degraded=degraded),
        news_providers=[MockNewsProvider()],
        portfolio_provider=MockPortfolioProvider(),
        candle_providers=[MockCandleProvider()],
        account_provider=MockPortfolioProvider(),
        health_provider=None,
    )


def build_configured_router(config_path: str = "config/providers.yaml", degraded: bool = False) -> DataRouter:
    ibkr = IbkrProvider(load_ibkr_config(config_path))
    yahoo = YahooFallbackProvider(load_yahoo_config(config_path))
    quote_providers = [yahoo] if degraded else [ibkr, yahoo]
    candle_providers = [yahoo] if degraded else [ibkr, yahoo]
    portfolio_provider = UnavailablePortfolioProvider("Configured degraded mode does not use mock portfolio data.") if degraded else ibkr

    return DataRouter(
        quote_providers=quote_providers,
        news_providers=[FinnhubNewsProvider(load_finnhub_config(config_path))],
        portfolio_provider=portfolio_provider,
        candle_providers=candle_providers,
        account_provider=ibkr,
        health_provider=ibkr,
    )


def analyze_with_mocks(request: AnalysisRequest) -> AnalysisResult:
    return analyze_with_router(request, build_mock_router(degraded=request.degraded))


def analyze_with_configured_providers(
    request: AnalysisRequest,
    config_path: str = "config/providers.yaml",
) -> AnalysisResult:
    return analyze_with_router(request, build_configured_router(config_path, degraded=request.degraded))


def analyze_with_router(
    request: AnalysisRequest,
    router: DataRouter,
    memory_store: MarketMemoryStore | None = None,
) -> AnalysisResult:
    action_cache = getattr(router, "action_cache", None)
    context = action_cache() if callable(action_cache) else nullcontext(router)
    with context:
        return _analyze_with_router(request, router, memory_store=memory_store)


def _analyze_with_router(
    request: AnalysisRequest,
    router: DataRouter,
    memory_store: MarketMemoryStore | None = None,
) -> AnalysisResult:
    symbol = request.symbol.upper()
    taxonomy = taxonomy_for(symbol)
    memory_store = memory_store or build_default_memory_store()

    quote = router.get_quote(symbol)
    news = router.get_news(symbol)
    position_result = router.get_position(symbol)

    # Fetch multi-timeframe candles based on mode. The 5m set doubles as
    # the primary candle window for data_status, technical analysis, and
    # extended-hours analysis below — reusing one ProviderResult avoids
    # duplicating the (symbol, "5 mins", "1 D", extended_hours=True) call.
    timeframes = TIMEFRAMES_DEEP if request.mode is AnalysisMode.DEEP else TIMEFRAMES_FAST
    candle_results: dict[str, object] = {}
    candle_sets: dict[str, list | None] = {}
    for label, (interval, duration) in timeframes.items():
        result = router.get_candles(symbol, interval, extended_hours=True, duration=duration)
        candle_results[label] = result
        candle_sets[label] = result.data

    candles = candle_results["5m"]
    data_status = router.get_data_status(quote, news, candles)
    quote = data_status.price
    candles = data_status.candles or candles
    # Keep candle_sets["5m"] aligned with the freshness-adjusted result so
    # multi-timeframe analysis sees the same primary window data_status saw.
    candle_sets["5m"] = candles.data
    news = data_status.news
    is_held = position_result.data is not None

    technical_analysis = analyze_multi_timeframe(candle_sets)
    technical = analyze_candles(candles.data)
    news_summary = analyze_news(symbol, news.data)
    sector_context = analyze_sector_context(symbol, router)
    extended_hours = analyze_extended_hours(
        candles.data,
        prior_session_comparison_close=(
            quote.data.prior_session_comparison_close if quote.data is not None else None
        ),
    )
    contradictions = detect_contradictions(technical, news_summary, sector_context)
    narrative_summary = detect_narratives(symbol, taxonomy, technical, news_summary, sector_context, extended_hours)
    memory_summary = memory_store.retrieve(symbol, taxonomy, narrative_summary)
    technical_levels = _resolve_technical_levels(technical, technical_analysis)
    technical_levels_available = (
        technical_levels.get("support") is not None
        or technical_levels.get("resistance") is not None
    )
    confidence = compute_confidence(
        data_status,
        is_held=is_held,
        provider_disagreement=_quote_candle_disagreement(data_status),
        news_summary=news_summary,
        contradictions=contradictions,
        sector_context=sector_context,
        extended_hours=extended_hours,
        narrative_summary=narrative_summary,
        memory_summary=memory_summary,
        technical_score=technical_analysis.technical_confidence_score,
        technical_levels_available=technical_levels_available,
    )
    explainability = build_explainability(
        technical,
        news_summary,
        sector_context,
        narrative_summary,
        memory_summary,
        data_status,
        confidence,
        contradictions,
    )
    sections = build_sections(
        symbol,
        request.mode,
        request.degraded,
        data_status,
        position_result.data,
        position_result.available,
        confidence,
        technical,
        news_summary,
        sector_context,
        extended_hours,
        contradictions,
        narrative_summary,
        memory_summary,
        explainability,
        technical_analysis,
    )
    provenance = router.provenance_for(quote, candles, news, position_result)
    assert_safe_response(sections)

    return AnalysisResult(
        symbol=symbol,
        mode=request.mode,
        is_held=is_held,
        position=position_result.data,
        data_status=data_status,
        confidence=confidence,
        sections=sections,
        technical=technical,
        news_summary=news_summary,
        sector_context=sector_context,
        extended_hours=extended_hours,
        narrative_summary=narrative_summary,
        memory_summary=memory_summary,
        explainability=explainability,
        contradictions=contradictions,
        provenance=provenance,
        technical_analysis=technical_analysis,
    )


def watchlist_summary_with_mocks(symbols: tuple[str, ...], degraded: bool = False) -> WatchlistSummary:
    return analyze_watchlist(symbols, build_mock_router(degraded=degraded))


def watchlist_summary_with_configured_providers(
    symbols: tuple[str, ...],
    config_path: str = "config/providers.yaml",
    degraded: bool = False,
) -> WatchlistSummary:
    return analyze_watchlist(symbols, build_configured_router(config_path, degraded=degraded))


def build_sections(
    symbol: str,
    mode: AnalysisMode,
    degraded: bool,
    data_status: DataStatus,
    position: Position | None,
    portfolio_context_available: bool,
    confidence: ConfidenceBreakdown,
    technical: TechnicalSummary,
    news_summary,
    sector_context: SectorContext,
    extended_hours,
    contradictions,
    narrative_summary: NarrativeSummary,
    memory_summary: MemorySummary,
    explainability: ExplainabilitySummary,
    technical_analysis: TechnicalAnalysis | None = None,
) -> dict[str, str]:
    technical_levels = _resolve_technical_levels(technical, technical_analysis)
    support = technical_levels.get("support")
    resistance = technical_levels.get("resistance")
    warning = technical_levels.get("warning")
    levels_available = support is not None or resistance is not None
    quote = data_status.price.data
    price = quote.last if quote else technical.latest_close
    held = position is not None

    sections: dict[str, str] = {}
    if mode is AnalysisMode.FAST:
        sections["Fast read"] = _fast_read(symbol, held, degraded, portfolio_context_available)
        sections["Risk level"] = "Medium-high" if degraded else "Medium"
    else:
        sections["Summary"] = _summary(symbol, held, degraded, portfolio_context_available)
        sections["Market session"] = _market_session_section()

    sections["Data status"] = _data_status(data_status)
    if mode is AnalysisMode.DEEP:
        sections["Quote/candle consistency"] = _quote_candle_consistency(data_status)
    context_title = "Position context" if held else "Non-held context"
    if not held and not portfolio_context_available:
        context_title = "Portfolio context"
    sections[context_title] = (
        _position_context(
            position,
            price,
            technical_levels,
            data_status.price.provider,
        )
        if held
        else _non_held_context(symbol, portfolio_context_available)
    )
    sections["Technical picture"] = _technical_section(technical, data_status, technical_analysis, mode)
    sections["News intelligence"] = _news_section(news_summary)
    if mode is AnalysisMode.DEEP:
        sections["Narrative intelligence"] = _narrative_section(narrative_summary)
    sections["Sector context"] = _sector_section(sector_context)
    sections["Extended hours"] = _extended_hours_section(extended_hours)
    if contradictions:
        sections["Contradictions"] = " ".join(item.description for item in contradictions)
    if mode is AnalysisMode.DEEP:
        sections["Market memory"] = _memory_section(memory_summary)
    sections["Key levels"] = _key_levels_section(symbol, technical_levels)
    sections["Scenarios"] = _scenarios_section(symbol, technical_levels)
    sections["Confidence"] = _confidence_section(confidence, data_status)
    if mode is AnalysisMode.DEEP:
        sections["Explainability"] = _explainability_section(explainability)
    sections["Plain-English read"] = _plain_english_read(
        technical,
        news_summary,
        sector_context,
        narrative_summary,
        contradictions,
    )
    sections["Risk notes"] = (
        "This is advisory risk analysis. The setup favors caution when support is close "
        "and confirmation is incomplete."
    )
    return sections


def _resolve_technical_levels(
    technical: TechnicalSummary,
    technical_analysis: TechnicalAnalysis | None,
) -> dict[str, float | None]:
    """Return support/resistance/warning derived strictly from market data.

    Returns Nones (no defaults) when usable candle/quote data is missing so
    that downstream sections can fail closed instead of inventing levels.
    """
    support: float | None = None
    resistance: float | None = None
    if technical_analysis is not None:
        levels = technical_analysis.levels
        if levels.nearest_support is not None:
            support = levels.nearest_support.price
        if levels.nearest_resistance is not None:
            resistance = levels.nearest_resistance.price
    if support is None and technical.support is not None:
        support = technical.support
    if resistance is None and technical.resistance is not None:
        resistance = technical.resistance
    warning = support * 0.98 if support is not None else None
    return {"support": support, "resistance": resistance, "warning": warning}


def _key_levels_section(symbol: str, levels: dict[str, float | None]) -> str:
    support = levels.get("support")
    resistance = levels.get("resistance")
    warning = levels.get("warning")
    if support is None and resistance is None:
        return (
            f"Technical levels unavailable for {symbol}: no usable price/candle "
            "data was available, so no support, warning, or recovery levels are "
            "presented."
        )
    parts: list[str] = []
    if support is not None:
        parts.append(f"Support: {support:.2f}.")
    else:
        parts.append("Support: unavailable from observed data.")
    if warning is not None:
        parts.append(f"Warning area: {warning:.2f}.")
    else:
        parts.append("Warning area: unavailable without an observed support level.")
    if resistance is not None:
        parts.append(f"Recovery signal: {resistance:.2f} with improving volume.")
    else:
        parts.append("Recovery signal: unavailable from observed data.")
    return " ".join(parts)


def _scenarios_section(symbol: str, levels: dict[str, float | None]) -> str:
    support = levels.get("support")
    resistance = levels.get("resistance")
    if support is None and resistance is None:
        return (
            f"Scenarios for {symbol} are described qualitatively because technical "
            "levels are unavailable. Bullish: confirmation improves with stronger "
            "volume and a constructive higher-timeframe context. Base: price drifts "
            "without a confirmed level structure. Bearish: weakness extends without "
            "evidence of a defended floor."
        )
    if support is None:
        return (
            f"Bullish: {symbol} reclaims {resistance:.2f} with volume while no "
            "lower support level is yet observed. Base: price oscillates beneath "
            "the observed resistance while confirmation builds. Bearish: continued "
            "weakness without an observed support level keeps risk elevated."
        )
    if resistance is None:
        return (
            f"Bullish: {symbol} holds {support:.2f} and confirmation strengthens, "
            "even though no upper level is yet observed. Base: price holds support "
            "while a higher level has not formed. "
            f"Bearish: a break below {support:.2f} with volume would raise risk."
        )
    return (
        f"Bullish: {symbol} holds {support:.2f} and reclaims {resistance:.2f} with volume. "
        f"Base: choppy trade between support and recovery while confirmation builds. "
        f"Bearish: a break below {support:.2f} with volume would raise risk."
    )


def _fast_read(symbol: str, held: bool, degraded: bool, portfolio_context_available: bool = True) -> str:
    if degraded:
        if not portfolio_context_available:
            return f"{symbol} is being analyzed in degraded mode with fallback data only; portfolio context is unavailable."
        return f"{symbol} is being analyzed in degraded mode with fallback data only."
    if held:
        return f"{symbol} is held, so the read focuses on current risk and profit-at-risk."
    if not portfolio_context_available:
        return f"{symbol} portfolio context is unavailable, so this is framed as a watchlist/opportunity risk review."
    return f"{symbol} is not held, so this is a watchlist/opportunity risk review."


def _summary(symbol: str, held: bool, degraded: bool, portfolio_context_available: bool = True) -> str:
    base = _fast_read(symbol, held, degraded, portfolio_context_available)
    return f"{base} The analysis checks data status, news, technicals, position context, scenarios, and confidence."


def _data_status(data_status: DataStatus) -> str:
    news_count = len(data_status.news.data or [])
    if data_status.news.available and news_count:
        news_state = f"{freshness_label(data_status.news.freshness)} ({news_count} items)"
    elif data_status.news.available:
        news_state = f"{freshness_label(data_status.news.freshness)}, no company-specific items found"
    else:
        news_state = "unavailable"
    limitations = (
        "; ".join(compress_trader_limitations(data_status.limitations))
        if data_status.limitations
        else "No material limitations."
    )
    candle_provider = (
        trader_provider_label(data_status.candles.provider)
        if data_status.candles
        else "unavailable"
    )
    candle_freshness = freshness_label(data_status.candles.freshness) if data_status.candles else "unavailable"
    return (
        f"Price: {trader_provider_label(data_status.price.provider)}, {freshness_label(data_status.price.freshness)}. "
        f"Candles: {candle_provider}, {candle_freshness}. "
        f"News: {trader_provider_label(data_status.news.provider)}, {news_state}. "
        f"Volume reliable: {'yes' if data_status.volume_reliable else 'no'}. "
        f"Quote extended hours available: {'yes' if data_status.quote_extended_hours_available else 'no'}. "
        f"Candle extended hours available: {'yes' if data_status.candle_extended_hours_available else 'no'}. "
        f"Limitations: {limitations}"
    )


def _market_session_section() -> str:
    status = current_market_session()
    current_israel = format_datetime_israel(status.current_time_et)
    current_et = status.current_time_et.isoformat(timespec="seconds")
    return (
        f"Current Israel time: {current_israel}. "
        f"Current ET time: {current_et}. "
        f"Current market session: {status.session.value}. "
        f"Analysis context: using {status.context_label} context."
    )


def _quote_candle_consistency(data_status: DataStatus) -> str:
    quote_result = data_status.price
    candle_result = data_status.candles
    quote = quote_result.data
    candles = candle_result.data if candle_result else None
    latest = candles[-1] if candles else None
    quote_price = quote.last if quote else None
    candle_close = latest.close if latest else None
    difference = quote_price - candle_close if quote_price is not None and candle_close is not None else None
    difference_text = f"{difference:+.2f}" if difference is not None else "unavailable"
    quote_price_text = f"{quote_price:.2f}" if quote_price is not None else "unavailable"
    candle_close_text = f"{candle_close:.2f}" if candle_close is not None else "unavailable"
    candle_provider = trader_provider_label(candle_result.provider) if candle_result else "unavailable"
    candle_timestamp = format_israel_time(latest.timestamp) if latest else "unavailable"
    quote_timestamp = format_israel_time(quote_result.timestamp)
    explanation = _quote_candle_mismatch_explanation(data_status, difference)
    return (
        f"Quote source: {trader_provider_label(quote_result.provider)}. Quote timestamp Israel: {quote_timestamp}. "
        f"Quote last price: {quote_price_text}. Candle source: {candle_provider}. "
        f"Latest candle timestamp Israel: {candle_timestamp}. Latest candle close: {candle_close_text}. "
        f"Difference: {difference_text}. Explanation: {explanation}"
    )


def _quote_candle_mismatch_explanation(data_status: DataStatus, difference: float | None) -> str:
    reasons: list[str] = []
    if data_status.price.freshness.value in {"delayed", "recent_cache", "stale_cache"}:
        reasons.append(f"quote is {freshness_label(data_status.price.freshness)}")
    if data_status.price.is_fallback:
        reasons.append("quote is from a fallback source")
    if data_status.candles and data_status.candles.freshness.value == "historical_only":
        reasons.append("latest candle is historical")
    if data_status.candles and data_status.candles.is_fallback:
        reasons.append("candles are from a fallback source")
    if difference is None:
        reasons.append("one side of the comparison is unavailable")
    if not reasons:
        return "Quote and latest candle are comparable with no major data-source limitation disclosed."
    return "A mismatch can be expected because " + "; ".join(dict.fromkeys(reasons)) + "."


def _position_context(
    position: Position,
    price: float | None,
    levels: dict[str, float | None],
    price_provider: str,
) -> str:
    support = levels.get("support")
    if price and support is not None:
        distance_to_support_text = f"{((price - support) / price) * 100:.1f}%"
    else:
        distance_to_support_text = "unavailable (no observed support level)"
    pnl, pnl_pct, pnl_source = _position_pnl(position, price or 0.0, price_provider)
    pnl_text = _pnl_text(pnl, pnl_pct, pnl_source)
    concentration = (
        f"{position.concentration_pct:.1f}% in this symbol" if position.concentration_pct > 0 else "unavailable"
    )
    return (
        f"Quantity: {position.quantity:g}. Average cost: {position.average_cost:.2f}. "
        f"{pnl_text} "
        f"Distance from support: {distance_to_support_text}. "
        f"{_profit_at_risk(pnl)} "
        f"Concentration: {concentration}; "
        f"cluster: {position.correlation_cluster or 'none'}."
    )


def _pnl_text(pnl: float | None, pnl_pct: float | None, pnl_source: str) -> str:
    if pnl is None or pnl_pct is None:
        return "Estimated PnL: unavailable."
    if pnl_source == "provider-reported":
        return f"Broker-reported PnL: {pnl:+.2f} ({pnl_pct:+.1f}%)."
    return f"Estimated PnL: {pnl:+.2f} ({pnl_pct:+.1f}%, {pnl_source})."


def _position_pnl(position: Position, price: float, price_provider: str) -> tuple[float | None, float | None, str]:
    if position.market_value > 0 or abs(position.unrealized_pnl) > 0.005:
        return position.unrealized_pnl, position.unrealized_pnl_pct, "provider-reported"
    if position.quantity and position.average_cost and price:
        pnl = (price - position.average_cost) * position.quantity
        pnl_pct = ((price - position.average_cost) / position.average_cost) * 100
        return pnl, pnl_pct, f"estimated from {trader_provider_label(price_provider)} price"
    return None, None, "unavailable"


def _profit_at_risk(pnl: float | None) -> str:
    if pnl is None:
        return "Profit at risk: unavailable without a usable current price."
    if pnl > 0.01:
        return "Profit at risk: support failure would increase the risk of giving back open gains."
    if pnl < -0.01:
        return (
            "Profit at risk: the position is below average cost, so the main risk is further downside "
            "rather than giving back gains."
        )
    return "Profit at risk: the position is near breakeven; support failure would shift the risk toward downside."


def _non_held_context(symbol: str, portfolio_context_available: bool = True) -> str:
    if not portfolio_context_available:
        return (
            f"{symbol} portfolio context is unavailable in this run. No held-position fields are inferred; "
            "the answer is framed as setup quality, confirmation, invalidation, and risk review."
        )
    return (
        f"{symbol} is not held in the current portfolio context. No portfolio context is required; "
        "the answer is framed as setup quality, confirmation, invalidation, and risk review."
    )


def _confidence_section(confidence: ConfidenceBreakdown, data_status: DataStatus) -> str:
    details = [
        format_read_quality(
            confidence.final_score,
            confidence.band,
            confidence.caps_applied,
            context=(
                "Use this as a research-quality read; verify fresh price, "
                "volume, and catalyst context before relying on it."
            ),
        ),
        f"Data confidence: {confidence.data}%.",
        f"News confidence: {confidence.news}%.",
        f"Technical confidence: {confidence.technical}%.",
    ]
    if confidence.news_relevance is not None:
        details.append(f"News relevance: {confidence.news_relevance}%.")
    if confidence.news_quality is not None:
        details.append(f"News quality: {confidence.news_quality}%.")
    if confidence.narrative is not None:
        details.append(f"Narrative confidence: {confidence.narrative}%.")
    if confidence.memory is not None:
        details.append(f"Memory context confidence: {confidence.memory}%.")
    if data_status.price.is_fallback:
        details.append("Price source is fallback data and should be treated as unofficial.")
    if data_status.candles and data_status.candles.is_fallback:
        details.append("Candle source is fallback data and should be treated as unofficial.")
    not_higher = _why_confidence_not_higher(confidence, data_status)
    if not_higher:
        details.append(f"Why confidence is not higher: {not_higher}")
    return " ".join(part for part in details if part)


def _technical_section(
    technical: TechnicalSummary,
    data_status: DataStatus,
    ta: TechnicalAnalysis | None,
    mode: AnalysisMode,
) -> str:
    base = (
        f"Trend: {technical.trend}. {technical.note} "
        f"Volume confirmation: {_volume_confirmation(technical, data_status)}."
    )
    if mode is not AnalysisMode.DEEP or ta is None:
        return base

    parts = [base]

    # Alignment
    alignment = ta.alignment
    parts.append(
        f"Timeframe alignment: {alignment.status}. "
        f"Higher TF: {alignment.higher_tf_trend}. Lower TF: {alignment.lower_tf_trend}."
    )
    if alignment.contradiction_description:
        parts.append(f"Contradiction: {alignment.contradiction_description}")

    # Top reversal signals (max 3)
    if ta.reversal_signals:
        sigs = ta.reversal_signals[:3]
        sig_descs = [f"{s.name} ({s.direction}, strength {s.strength})" for s in sigs]
        parts.append(f"Reversal signals: {'; '.join(sig_descs)}.")

    # Key levels
    levels = ta.levels
    if levels.nearest_support:
        parts.append(f"Nearest support: {levels.nearest_support.price:.2f} ({levels.nearest_support.source}).")
    if levels.nearest_resistance:
        parts.append(f"Nearest resistance: {levels.nearest_resistance.price:.2f} ({levels.nearest_resistance.source}).")

    # Confirmation quality
    conf = ta.confirmation
    parts.append(
        f"Technical confirmation: {conf.score}/100 ({conf.confirmed_count}/{conf.signal_count} signals confirmed). "
        f"{conf.explanation}"
    )

    return " ".join(parts)


def _volume_confirmation(technical: TechnicalSummary, data_status: DataStatus) -> str:
    if technical.volume_available and data_status.volume_reliable:
        return "available"
    if technical.volume_available:
        return "candle volume available, but quote volume is not reliable"
    return "missing"


def _why_confidence_not_higher(confidence: ConfidenceBreakdown, data_status: DataStatus) -> str:
    reasons: list[str] = []
    if data_status.price.freshness.value == "delayed":
        reasons.append("price is delayed")
    if data_status.price.freshness.value == "stale_cache":
        reasons.append("price is stale")
    if not data_status.news.available:
        reasons.append("fresh company news is missing")
    if not data_status.volume_reliable:
        reasons.append("volume confirmation is incomplete")
    if any("no_company_specific_catalyst" in item for item in confidence.penalties_applied):
        reasons.append("no strong company-specific catalyst was found")
    if any("generic_news" in item for item in confidence.penalties_applied):
        reasons.append("available headlines are generic")
    if any("weak_news_quality" in item for item in confidence.penalties_applied):
        reasons.append("some headlines are weak or clickbait-like")
    if any("mixed_historical_outcomes" in item for item in confidence.penalties_applied):
        reasons.append("historical outcomes for comparable context are mixed")
    if any("sector_divergence" in item or "sector_stock_divergence" in item for item in confidence.penalties_applied):
        reasons.append("stock and sector signals conflict")
    if any("bearish_price_neutral_news" in item for item in confidence.penalties_applied):
        reasons.append("price action and news do not fully confirm each other")
    if any("provider_disagreement" in item for item in confidence.penalties_applied):
        reasons.append("quote and candle context differ materially")
    if not data_status.quote_extended_hours_available and data_status.candle_extended_hours_available:
        reasons.append("extended-hours context comes from candles, not the quote snapshot")
    return "; ".join(dict.fromkeys(reasons)) + "." if reasons else ""


def _quote_candle_disagreement(data_status: DataStatus) -> bool:
    quote = data_status.price.data
    candles = data_status.candles.data if data_status.candles else None
    if not quote or not candles:
        return False
    latest_close = candles[-1].close
    if latest_close <= 0:
        return False
    return abs(quote.last - latest_close) / latest_close >= 0.025


def _news_section(news_summary) -> str:
    headlines = "; ".join(item.headline for item in news_summary.top_items) or "No relevant headlines."
    return (
        f"{news_summary.explanation} Average relevance: {news_summary.average_relevance}%. "
        f"Average quality: {news_summary.average_quality}%. "
        f"Strong company-specific items: {news_summary.strong_company_specific_count}. "
        f"Sector items: {news_summary.sector_specific_count}. "
        f"Generic/low-relevance items: {max(news_summary.generic_count, news_summary.low_quality_count)}. "
        f"Generic items: {news_summary.generic_count}. Low-quality/clickbait-like items: {news_summary.low_quality_count}. "
        f"Top headlines: {headlines}"
    )


def _narrative_section(narrative_summary: NarrativeSummary) -> str:
    if not narrative_summary.signals:
        return narrative_summary.explanation
    if len(narrative_summary.signals) == 1:
        primary = narrative_summary.signals[0]
        return (
            f"{narrative_summary.explanation} Active narratives: "
            f"{primary.label} ({primary.strength}%, evidence: {', '.join(primary.evidence_types)}). "
            "No durable secondary narrative detected."
        )
    signals = "; ".join(
        f"{signal.label} ({signal.strength}%, evidence: {', '.join(signal.evidence_types)})"
        for signal in narrative_summary.signals[:3]
    )
    return f"{narrative_summary.explanation} Active narratives: {signals}."


def _sector_section(sector_context: SectorContext) -> str:
    return (
        f"Group: {sector_context.group or 'unknown'}. "
        f"Peers: {', '.join(sector_context.peers[:5]) or 'none'}. "
        f"Sector symbols: {', '.join(sector_context.sector_symbols) or 'none'}. "
        f"{sector_context.note}"
    )


def _extended_hours_section(extended_hours) -> str:
    gap = f"{extended_hours.overnight_gap_pct:+.2f}%" if extended_hours.overnight_gap_pct is not None else "unavailable"
    support = f"{extended_hours.overnight_support:.2f}" if extended_hours.overnight_support is not None else "unavailable"
    resistance = (
        f"{extended_hours.overnight_resistance:.2f}" if extended_hours.overnight_resistance is not None else "unavailable"
    )
    comparison_close = (
        f"{extended_hours.prior_session_comparison_close:.2f}"
        if extended_hours.prior_session_comparison_close is not None
        else "unavailable"
    )
    premarket_price = (
        f"{extended_hours.premarket_price:.2f}" if extended_hours.premarket_price is not None else "unavailable"
    )
    premarket_change = (
        f"{extended_hours.premarket_change_pct:+.2f}%"
        if extended_hours.premarket_change_pct is not None
        else "unavailable"
    )
    premarket_time = (
        format_israel_time(extended_hours.premarket_price_timestamp)
        if extended_hours.premarket_price_timestamp
        else "unavailable"
    )
    return (
        f"Premarket: {'yes' if extended_hours.premarket_detected else 'no'}. "
        f"After-hours: {'yes' if extended_hours.after_hours_detected else 'no'}. "
        f"Regular session: {'yes' if extended_hours.regular_detected else 'no'}. "
        f"Prior-session comparison close: {comparison_close}. "
        f"Premarket price: {premarket_price} as of {premarket_time}. "
        f"Premarket change vs prior-session comparison close: {premarket_change}. "
        f"Overnight gap: {gap}. Overnight support/resistance: {support}/{resistance}. "
        f"Abnormal premarket move: {'yes' if extended_hours.abnormal_move else 'no'}. "
        f"{extended_hours.note}"
    )


def _memory_section(memory_summary: MemorySummary) -> str:
    observations = "; ".join(item.summary for item in memory_summary.observations) or "No relevant prior observations."
    outcomes = "; ".join(
        f"{item.symbol} {item.horizon}: {item.outcome_label}"
        + (f" ({item.observed_move:+.1f}%)" if item.observed_move is not None else "")
        + f" - {item.notes}"
        for item in memory_summary.outcomes
    ) or "No tracked outcomes for this symbol."
    patterns = "; ".join(memory_summary.recurring_patterns) or "No recurring pattern has enough tracked context yet."
    return (
        f"{memory_summary.explanation} Previous context: {observations} "
        f"Prior outcomes: {outcomes} Recurring behavior: {patterns}"
    )


def _explainability_section(explainability: ExplainabilitySummary) -> str:
    support = "; ".join(explainability.supporting_evidence)
    wrong = "; ".join(explainability.why_it_may_be_wrong)
    missing = "; ".join(explainability.missing_data) or "No material missing data disclosed."
    effects = (
        "; ".join(
            dict.fromkeys(
                trader_confidence_limit(effect)
                if ":" in effect or "_" in effect
                else trader_limitation(effect)
                for effect in explainability.confidence_effects
            )
        )
        or "No material confidence blockers."
    )
    contradictions = ("; ".join(explainability.contradictions) or "No explicit contradictions detected.").rstrip(".")
    return (
        f"Why this interpretation: {explainability.primary_interpretation} Supporting evidence: {support} "
        f"Why it may be wrong: {wrong} Contradictions: {contradictions}. "
        f"Missing or limited data: {missing} Freshness impact: {explainability.freshness_impact} "
        f"Confidence effects: {effects}."
    )


def _plain_english_read(
    technical,
    news_summary,
    sector_context: SectorContext,
    narrative_summary: NarrativeSummary,
    contradictions,
) -> str:
    parts: list[str] = []
    if narrative_summary.primary:
        parts.append(f"The main context is {narrative_summary.primary.label}.")
    elif news_summary.has_strong_company_catalyst:
        parts.append("The move has a company-specific news driver.")
    elif sector_context.sector_trend in {"weak", "strong"}:
        parts.append(f"The move currently appears more sector-driven than company-specific.")
    else:
        parts.append("The move does not have a clear company-specific catalyst in the available news.")

    if technical.trend == "down":
        parts.append("The key question is whether buyers defend support or weakness spreads further.")
    elif technical.trend == "up":
        parts.append("The key question is whether the strength holds with confirmation.")
    else:
        parts.append("The key question is whether price breaks out of the current range.")

    if contradictions:
        parts.append("Mixed signals keep the read cautious rather than decisive.")
    elif technical.trend == "down":
        parts.append("This looks cautious rather than catastrophic right now.")
    else:
        parts.append("This looks constructive only if confirmation improves.")

    return " ".join(parts)


def format_watchlist_summary(summary: WatchlistSummary) -> str:
    return "\n".join(
        [
            "Watchlist risk summary",
            summary.note,
            "",
            "Strongest movers",
            _format_watchlist_items(summary.strongest),
            "",
            "Weakest movers",
            _format_watchlist_items(summary.weakest),
            "",
            "Unusual volume",
            _format_watchlist_items(summary.unusual_volume),
            "",
            "Sector divergence",
            "\n".join(summary.sector_divergence) if summary.sector_divergence else "None detected.",
            "",
            "Correlated risk clusters",
            ", ".join(summary.correlated_risk_clusters) if summary.correlated_risk_clusters else "None detected.",
        ]
    )


def _format_watchlist_items(items) -> str:
    if not items:
        return "None detected."
    lines = []
    for item in items:
        change = f"{item.change_pct:+.2f}%" if item.change_pct is not None else "unavailable"
        volume = str(item.volume) if item.volume is not None else "unavailable"
        lines.append(f"{item.symbol}: change={change}, trend={item.trend}, volume={volume}, cluster={item.cluster or 'none'}")
    return "\n".join(lines)
