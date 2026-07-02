"""Lean current-state Daily Attention orchestration over existing engines."""

from __future__ import annotations

import re
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path
from typing import Protocol

from ai_market_workstation.analysis import analyze_with_router
from ai_market_workstation.confidence_wording import (
    compress_trader_limitations,
    format_read_quality,
    trader_text,
)
from ai_market_workstation.market_session import (
    MarketSession,
    current_market_session,
    to_israel,
)
from ai_market_workstation.models import (
    AnalysisMode,
    AnalysisRequest,
    AnalysisResult,
    PortfolioAnalysisRequest,
    PortfolioAnalysisResult,
    PortfolioQuestionKind,
    PortfolioSnapshot,
)
from ai_market_workstation.portfolio import analyze_portfolio_with_router
from ai_market_workstation.safety import (
    assert_safe_response,
    validate_trade_intel_text,
)
from ai_market_workstation.session_validation import (
    latest_session_timestamp,
    validate_session_data,
)
from ai_market_workstation.trade_intel import (
    CatalystKind,
    LevelAnchor,
    SetupKind,
    SetupStatus,
    TradeIntelResult,
    VolumeState,
    analyze_trade_intel_from_analysis,
)

DAILY_ATTENTION_MAX_SYMBOLS = 15
_SYMBOL_RE = re.compile(r"^[A-Za-z][A-Za-z0-9.]{0,5}$")
_WATCHLIST_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class AttentionLane(str, Enum):
    PORTFOLIO_ATTENTION = "Portfolio Attention"
    NEAR_CONFIRMATION = "Near Confirmation"
    FAILED_SETUP = "Failed Setup"
    DEVELOPING_SETUP = "Developing Setup"
    DATA_LIMITED = "Data Limited"


@dataclass(frozen=True)
class DailyAttentionItem:
    symbol: str
    source: tuple[str, ...]
    attention_lane: AttentionLane
    evidence: tuple[str, ...]
    confidence: str
    limitations: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class DailyAttentionSymbolState:
    """Structured non-rendered symbol state for Daily State projection."""

    symbol: str
    sources: tuple[str, ...]
    attention_lane: AttentionLane
    setup_kind: SetupKind
    setup_status: SetupStatus
    confidence_score: int | None
    confidence_band: str
    confidence_caps: tuple[str, ...]
    support_anchor_price: float | None
    support_anchor_quality: str | None
    resistance_anchor_price: float | None
    resistance_anchor_quality: str | None
    invalidation_available: bool
    volume_state: VolumeState
    catalyst_kind: CatalystKind
    session_state: str
    limitations: tuple[str, ...]
    provider_provenance: tuple[str, ...]
    captured_at_utc: str
    captured_at_israel: str
    market_date_et: str
    market_session: str


@dataclass(frozen=True)
class LocalWatchlist:
    name: str
    symbols: tuple[str, ...]


@dataclass(frozen=True)
class DailyAttentionScopeSymbol:
    symbol: str
    sources: tuple[str, ...]

    @property
    def held(self) -> bool:
        return "portfolio" in self.sources


@dataclass(frozen=True)
class DailyAttentionScope:
    symbols: tuple[DailyAttentionScopeSymbol, ...]
    enabled_watchlists: tuple[str, ...]
    max_symbols: int = DAILY_ATTENTION_MAX_SYMBOLS


@dataclass(frozen=True)
class DailyAttentionResult:
    question: str
    available: bool
    scope: DailyAttentionScope | None
    items: tuple[DailyAttentionItem, ...]
    portfolio_result: PortfolioAnalysisResult | None
    limitations: tuple[str, ...] = field(default_factory=tuple)
    advisory_note: str = "Research context, not an instruction to trade."
    symbol_states: tuple[DailyAttentionSymbolState, ...] = field(default_factory=tuple)
    analysis_results: tuple[AnalysisResult, ...] = field(default_factory=tuple)
    trade_intel_results: tuple[TradeIntelResult, ...] = field(default_factory=tuple)
    captured_at_utc: str = "unavailable"
    captured_at_israel: str = "unavailable"
    market_date_et: str = "unavailable"
    market_session: str = "unavailable"


class DailyAttentionScopeError(ValueError):
    """Raised when the explicitly bounded local scope cannot be resolved safely."""


class PortfolioHistoryReader(Protocol):
    def get_latest_snapshot(self, portfolio_scope_id: str | None = None) -> PortfolioSnapshot | None:
        ...


@dataclass(frozen=True)
class _StalePortfolioContext:
    holdings: tuple[str, ...]
    captured_at: str
    snapshot_id: int | None
    limitations: tuple[str, ...]


@contextmanager
def _daily_attention_candle_provider_policy(router):
    """Use fast fallback/free historical candles only inside Daily Attention."""

    providers = getattr(router, "candle_providers", None)
    if not providers:
        yield router
        return

    fast_providers = [
        provider
        for provider in providers
        if _is_daily_attention_fast_candle_provider(provider)
    ]
    if not fast_providers:
        yield router
        return

    original_providers = providers
    router.candle_providers = fast_providers
    try:
        yield router
    finally:
        router.candle_providers = original_providers


def _is_daily_attention_fast_candle_provider(provider) -> bool:
    name = getattr(provider, "name", provider.__class__.__name__)
    normalized = str(name).lower()
    return "yahoo" in normalized or "fallback" in normalized


def load_daily_attention_config(
    path: str | Path = "config/symbols.yaml",
) -> tuple[LocalWatchlist, ...]:
    """Load only the explicit local Daily Attention watchlist section."""

    config_path = Path(path)
    if not config_path.exists():
        return ()

    lines = _yaml_lines(config_path.read_text())
    root_index = next(
        (
            index
            for index, (_indent, content) in enumerate(lines)
            if content == "daily_attention:"
        ),
        None,
    )
    if root_index is None:
        return ()

    root_indent = lines[root_index][0]
    end_index = _section_end(lines, root_index + 1, root_indent)
    section = lines[root_index + 1 : end_index]
    return _parse_enabled_watchlist_definitions(section)


def resolve_daily_attention_scope(
    holdings: tuple[str, ...],
    enabled_watchlists: tuple[LocalWatchlist, ...],
    *,
    max_symbols: int = DAILY_ATTENTION_MAX_SYMBOLS,
) -> DailyAttentionScope:
    """Resolve holdings plus explicitly enabled lists without silent truncation."""

    if max_symbols != DAILY_ATTENTION_MAX_SYMBOLS:
        raise DailyAttentionScopeError(
            f"Today uses a fixed cap of {DAILY_ATTENTION_MAX_SYMBOLS} symbols."
        )

    ordered: list[str] = []
    sources: dict[str, list[str]] = {}

    for symbol in holdings:
        normalized = _normalize_symbol(symbol)
        if normalized not in sources:
            ordered.append(normalized)
            sources[normalized] = []
        if "portfolio" not in sources[normalized]:
            sources[normalized].append("portfolio")

    enabled_names: list[str] = []
    for watchlist in enabled_watchlists:
        name = _normalize_watchlist_name(watchlist.name)
        if name not in enabled_names:
            enabled_names.append(name)
        source = f"watchlist:{name}"
        for symbol in watchlist.symbols:
            normalized = _normalize_symbol(symbol)
            if normalized not in sources:
                ordered.append(normalized)
                sources[normalized] = []
            if source not in sources[normalized]:
                sources[normalized].append(source)

    if len(ordered) > max_symbols:
        raise DailyAttentionScopeError(
            f"Today scope contains {len(ordered)} unique symbols, "
            f"exceeding the v1 hard cap of {max_symbols}. "
            "Reduce the explicitly enabled local watchlists; no symbols were truncated."
        )

    return DailyAttentionScope(
        symbols=tuple(
            DailyAttentionScopeSymbol(
                symbol=symbol,
                sources=tuple(sources[symbol]),
            )
            for symbol in ordered
        ),
        enabled_watchlists=tuple(enabled_names),
        max_symbols=max_symbols,
    )


def analyze_daily_attention(
    question: str,
    router,
    *,
    symbols_config_path: str | Path = "config/symbols.yaml",
    portfolio_history_store: PortfolioHistoryReader | None = None,
    degraded: bool = False,
    now: datetime | None = None,
) -> DailyAttentionResult:
    action_cache = getattr(router, "action_cache", None)
    context = action_cache() if callable(action_cache) else nullcontext(router)
    with context:
        with _daily_attention_candle_provider_policy(router):
            return _analyze_daily_attention(
                question,
                router,
                symbols_config_path=symbols_config_path,
                portfolio_history_store=portfolio_history_store,
                degraded=degraded,
                now=now,
            )


def _analyze_daily_attention(
    question: str,
    router,
    *,
    symbols_config_path: str | Path = "config/symbols.yaml",
    portfolio_history_store: PortfolioHistoryReader | None = None,
    degraded: bool = False,
    now: datetime | None = None,
) -> DailyAttentionResult:
    """Run PI-1 once, reuse held analyses, and analyze enabled non-held symbols."""

    clean_question = " ".join(question.split())
    captured_at_utc, captured_at_israel, market_date_et, market_session = (
        _capture_metadata(now)
    )
    try:
        enabled_watchlists = load_daily_attention_config(symbols_config_path)
    except DailyAttentionScopeError as exc:
        return _unavailable_result(clean_question, str(exc), now=now)

    portfolio_result = analyze_portfolio_with_router(
        PortfolioAnalysisRequest(
            question=clean_question,
            kind=PortfolioQuestionKind.ATTENTION,
            mode=AnalysisMode.DEEP,
            degraded=degraded,
        ),
        router,
        now=now,
    )
    if not portfolio_result.positions_available:
        return _analyze_with_degraded_portfolio_scope(
            clean_question,
            router,
            portfolio_result=portfolio_result,
            enabled_watchlists=enabled_watchlists,
            portfolio_history_store=portfolio_history_store,
            degraded=degraded,
            captured_at_utc=captured_at_utc,
            captured_at_israel=captured_at_israel,
            market_date_et=market_date_et,
            market_session=market_session,
            now=now,
        )

    try:
        scope = resolve_daily_attention_scope(
            tuple(assessment.symbol for assessment in portfolio_result.assessments),
            enabled_watchlists,
        )
    except DailyAttentionScopeError as exc:
        return _unavailable_result(
            clean_question,
            str(exc),
            portfolio_result=portfolio_result,
            limitations=portfolio_result.limitations,
            now=now,
        )

    assessments = {
        assessment.symbol.strip().upper(): assessment
        for assessment in portfolio_result.assessments
    }
    analyses: dict[str, AnalysisResult] = {}
    for symbol, assessment in assessments.items():
        if assessment.analysis is not None:
            analyses[symbol] = assessment.analysis

    for scoped_symbol in scope.symbols:
        if scoped_symbol.symbol in analyses:
            continue
        if scoped_symbol.held:
            continue
        analyses[scoped_symbol.symbol] = analyze_with_router(
            AnalysisRequest(
                symbol=scoped_symbol.symbol,
                mode=AnalysisMode.DEEP,
                degraded=degraded,
            ),
            router,
        )

    trade_intel = {
        symbol: analyze_trade_intel_from_analysis(analysis, clean_question)
        for symbol, analysis in analyses.items()
    }
    items = _build_attention_items(
        scope,
        portfolio_result,
        analyses,
        trade_intel,
        now=now,
    )
    symbol_states = _build_symbol_states(
        scope,
        analyses,
        trade_intel,
        items,
        captured_at_utc=captured_at_utc,
        captured_at_israel=captured_at_israel,
        market_date_et=market_date_et,
        market_session=market_session,
    )
    limitations = _dedupe(
        portfolio_result.limitations
        + _scope_coverage_limitations(scope, analyses)
    )
    return DailyAttentionResult(
        question=clean_question,
        available=True,
        scope=scope,
        items=items,
        portfolio_result=portfolio_result,
        limitations=limitations,
        symbol_states=symbol_states,
        analysis_results=_ordered_analysis_results(scope, analyses),
        trade_intel_results=_ordered_trade_intel_results(scope, trade_intel),
        captured_at_utc=captured_at_utc,
        captured_at_israel=captured_at_israel,
        market_date_et=market_date_et,
        market_session=market_session,
    )


def _analyze_with_degraded_portfolio_scope(
    question: str,
    router,
    *,
    portfolio_result: PortfolioAnalysisResult,
    enabled_watchlists: tuple[LocalWatchlist, ...],
    portfolio_history_store: PortfolioHistoryReader | None,
    degraded: bool,
    captured_at_utc: str,
    captured_at_israel: str,
    market_date_et: str,
    market_session: str,
    now: datetime | None,
) -> DailyAttentionResult:
    stale_context, history_limitations = _load_last_known_holdings(
        portfolio_history_store
    )
    holdings = stale_context.holdings if stale_context is not None else ()
    try:
        scope = resolve_daily_attention_scope(
            holdings,
            enabled_watchlists,
        )
    except DailyAttentionScopeError as exc:
        return _unavailable_result(
            question,
            str(exc),
            portfolio_result=portfolio_result,
            limitations=portfolio_result.limitations
            + history_limitations
            + (stale_context.limitations if stale_context else ()),
            now=now,
        )

    limitations = _degraded_portfolio_limitations(
        stale_context,
        has_watchlists=bool(enabled_watchlists),
    )
    limitations = _dedupe(
        portfolio_result.limitations
        + history_limitations
        + limitations
    )
    if not scope.symbols:
        return _unavailable_result(
            question,
            "Live portfolio holdings are unavailable; no previous holdings "
            "snapshot exists; no explicitly enabled attention watchlist "
            "symbols are available.",
            portfolio_result=portfolio_result,
            limitations=limitations,
            now=now,
        )

    analyses: dict[str, AnalysisResult] = {}
    for scoped_symbol in scope.symbols:
        analyses[scoped_symbol.symbol] = analyze_with_router(
            AnalysisRequest(
                symbol=scoped_symbol.symbol,
                mode=AnalysisMode.DEEP,
                degraded=degraded,
            ),
            router,
        )

    trade_intel = {
        symbol: analyze_trade_intel_from_analysis(analysis, question)
        for symbol, analysis in analyses.items()
    }
    items = _build_attention_items(
        scope,
        portfolio_result,
        analyses,
        trade_intel,
        stale_portfolio_context=stale_context,
        now=now,
    )
    symbol_states = _build_symbol_states(
        scope,
        analyses,
        trade_intel,
        items,
        stale_portfolio_context=stale_context,
        captured_at_utc=captured_at_utc,
        captured_at_israel=captured_at_israel,
        market_date_et=market_date_et,
        market_session=market_session,
    )
    return DailyAttentionResult(
        question=question,
        available=True,
        scope=scope,
        items=items,
        portfolio_result=portfolio_result,
        limitations=_dedupe(limitations + _scope_coverage_limitations(scope, analyses)),
        symbol_states=symbol_states,
        analysis_results=_ordered_analysis_results(scope, analyses),
        trade_intel_results=_ordered_trade_intel_results(scope, trade_intel),
        captured_at_utc=captured_at_utc,
        captured_at_israel=captured_at_israel,
        market_date_et=market_date_et,
        market_session=market_session,
    )


def format_daily_attention(result: DailyAttentionResult) -> str:
    """Render one compact current-state report from existing engine outputs."""

    sections = {
        "Answer": _answer(result),
        AttentionLane.PORTFOLIO_ATTENTION.value: _format_lane(
            result, AttentionLane.PORTFOLIO_ATTENTION
        ),
        AttentionLane.NEAR_CONFIRMATION.value: _format_lane(
            result, AttentionLane.NEAR_CONFIRMATION
        ),
        AttentionLane.FAILED_SETUP.value: _format_lane(
            result, AttentionLane.FAILED_SETUP
        ),
        AttentionLane.DEVELOPING_SETUP.value: _format_lane(
            result, AttentionLane.DEVELOPING_SETUP
        ),
        AttentionLane.DATA_LIMITED.value: _format_lane(
            result, AttentionLane.DATA_LIMITED
        ),
        "Confidence": _format_confidence(result),
        "Limitations": _format_limitations(result),
        "Advisory": result.advisory_note,
    }
    rendered = "\n\n".join(
        f"{title}\n{body}"
        for title, body in sections.items()
    )
    assert_safe_response(sections)
    validate_trade_intel_text(rendered)
    return rendered


def _build_attention_items(
    scope: DailyAttentionScope,
    portfolio_result: PortfolioAnalysisResult,
    analyses: dict[str, AnalysisResult],
    trade_intel: dict[str, TradeIntelResult],
    *,
    stale_portfolio_context: _StalePortfolioContext | None = None,
    now: datetime | None,
) -> tuple[DailyAttentionItem, ...]:
    items: list[DailyAttentionItem] = []
    portfolio_attention_symbol = (
        portfolio_result.attention_first.symbol
        if portfolio_result.attention_first is not None
        else None
    )

    for scoped_symbol in scope.symbols:
        symbol = scoped_symbol.symbol
        analysis = analyses.get(symbol)
        trade = trade_intel.get(symbol)
        if analysis is None or trade is None:
            items.append(
                DailyAttentionItem(
                    symbol=symbol,
                    source=scoped_symbol.sources,
                    attention_lane=AttentionLane.DATA_LIMITED,
                    evidence=("Existing symbol analysis is unavailable.",),
                    confidence="Confidence unavailable.",
                    limitations=(
                        "Current attention could not assemble an existing symbol analysis and setup read.",
                    )
                    + _stale_symbol_limitations(scoped_symbol, stale_portfolio_context),
                )
            )
            continue

        session_limitations = _current_session_limitations(analysis, now=now)
        stale_limitations = _stale_symbol_limitations(
            scoped_symbol,
            stale_portfolio_context,
        )
        limitations = _dedupe(trade.limitations + session_limitations + stale_limitations)
        confidence = _confidence_summary(trade)
        if (
            trade.setup.status is SetupStatus.UNAVAILABLE
            or trade.confidence.band == "Low confidence"
        ):
            items.append(
                DailyAttentionItem(
                    symbol=symbol,
                    source=scoped_symbol.sources,
                    attention_lane=AttentionLane.DATA_LIMITED,
                    evidence=_setup_evidence(trade),
                    confidence=confidence,
                    limitations=limitations,
                )
            )
            continue

        if symbol == portfolio_attention_symbol:
            ranking = portfolio_result.attention_first
            ranking_evidence = ranking.evidence if ranking is not None else ()
            ranking_limitations = ranking.limitations if ranking is not None else ()
            if portfolio_result.confidence.band == "Low confidence":
                items.append(
                    DailyAttentionItem(
                        symbol=symbol,
                        source=scoped_symbol.sources,
                        attention_lane=AttentionLane.DATA_LIMITED,
                        evidence=_dedupe(
                            ranking_evidence[:3]
                            + (
                                "The portfolio read flagged this as attention-first, but portfolio confidence is low.",
                                _setup_status_evidence(trade),
                            )
                        ),
                        confidence=confidence,
                        limitations=_dedupe(
                            limitations
                            + ranking_limitations
                            + (
                                "Portfolio confidence is low; the attention-first ranking is data-limited.",
                            )
                        ),
                    )
                )
            else:
                items.append(
                    DailyAttentionItem(
                        symbol=symbol,
                        source=scoped_symbol.sources,
                        attention_lane=AttentionLane.PORTFOLIO_ATTENTION,
                        evidence=_dedupe(
                            ranking_evidence[:3]
                            + (
                                _setup_status_evidence(trade),
                            )
                        ),
                        confidence=confidence,
                        limitations=_dedupe(limitations + ranking_limitations),
                    )
                )

        setup_lane = _setup_lane(trade.setup.status)
        if setup_lane is not None:
            items.append(
                DailyAttentionItem(
                    symbol=symbol,
                    source=scoped_symbol.sources,
                    attention_lane=setup_lane,
                    evidence=_setup_evidence(trade),
                    confidence=confidence,
                    limitations=limitations,
                )
            )

    return tuple(items)


def _build_symbol_states(
    scope: DailyAttentionScope,
    analyses: dict[str, AnalysisResult],
    trade_intel: dict[str, TradeIntelResult],
    items: tuple[DailyAttentionItem, ...],
    *,
    stale_portfolio_context: _StalePortfolioContext | None = None,
    captured_at_utc: str,
    captured_at_israel: str,
    market_date_et: str,
    market_session: str,
) -> tuple[DailyAttentionSymbolState, ...]:
    states: list[DailyAttentionSymbolState] = []
    for scoped_symbol in scope.symbols:
        symbol = scoped_symbol.symbol
        analysis = analyses.get(symbol)
        trade = trade_intel.get(symbol)
        lane = _primary_symbol_lane(items, symbol)
        symbol_limitations = _symbol_limitations(items, symbol)
        if analysis is None or trade is None:
            states.append(
                DailyAttentionSymbolState(
                    symbol=symbol,
                    sources=scoped_symbol.sources,
                    attention_lane=lane or AttentionLane.DATA_LIMITED,
                    setup_kind=SetupKind.NONE,
                    setup_status=SetupStatus.UNAVAILABLE,
                    confidence_score=None,
                    confidence_band="unavailable",
                    confidence_caps=(),
                    support_anchor_price=None,
                    support_anchor_quality=None,
                    resistance_anchor_price=None,
                    resistance_anchor_quality=None,
                    invalidation_available=False,
                    volume_state=VolumeState.UNAVAILABLE,
                    catalyst_kind=CatalystKind.UNAVAILABLE,
                    session_state="unavailable",
                    limitations=_dedupe(
                        symbol_limitations
                        + (
                            "Current attention could not assemble structured setup state for this symbol.",
                        )
                    ),
                    provider_provenance=_dedupe(
                        _provider_provenance(analysis)
                        + _stale_symbol_provenance(
                            scoped_symbol,
                            stale_portfolio_context,
                        )
                    ),
                    captured_at_utc=captured_at_utc,
                    captured_at_israel=captured_at_israel,
                    market_date_et=market_date_et,
                    market_session=market_session,
                )
            )
            continue

        states.append(
            DailyAttentionSymbolState(
                symbol=symbol,
                sources=scoped_symbol.sources,
                attention_lane=lane or AttentionLane.DATA_LIMITED,
                setup_kind=trade.setup.kind,
                setup_status=trade.setup.status,
                confidence_score=trade.confidence.final_score,
                confidence_band=trade.confidence.band,
                confidence_caps=_confidence_caps_for_symbol_state(
                    trade,
                    scoped_symbol,
                    stale_portfolio_context,
                ),
                support_anchor_price=_anchor_price(trade.support_anchor),
                support_anchor_quality=_anchor_quality(trade.support_anchor),
                resistance_anchor_price=_anchor_price(trade.resistance_anchor),
                resistance_anchor_quality=_anchor_quality(trade.resistance_anchor),
                invalidation_available=trade.invalidation.anchor_price is not None,
                volume_state=trade.volume_confirmation.state,
                catalyst_kind=trade.catalyst.kind,
                session_state=trade.session_context.current_session or "unavailable",
                limitations=_dedupe(symbol_limitations + trade.limitations),
                provider_provenance=_dedupe(
                    _provider_provenance(analysis)
                    + _stale_symbol_provenance(
                        scoped_symbol,
                        stale_portfolio_context,
                    )
                ),
                captured_at_utc=captured_at_utc,
                captured_at_israel=captured_at_israel,
                market_date_et=market_date_et,
                market_session=market_session,
            )
        )
    return tuple(states)


def _primary_symbol_lane(
    items: tuple[DailyAttentionItem, ...],
    symbol: str,
) -> AttentionLane | None:
    lanes = tuple(
        item.attention_lane
        for item in items
        if item.symbol == symbol
    )
    for lane in (
        AttentionLane.DATA_LIMITED,
        AttentionLane.PORTFOLIO_ATTENTION,
        AttentionLane.FAILED_SETUP,
        AttentionLane.NEAR_CONFIRMATION,
        AttentionLane.DEVELOPING_SETUP,
    ):
        if lane in lanes:
            return lane
    return None


def _symbol_limitations(
    items: tuple[DailyAttentionItem, ...],
    symbol: str,
) -> tuple[str, ...]:
    return _dedupe(
        tuple(
            limitation
            for item in items
            if item.symbol == symbol
            for limitation in item.limitations
        )
    )


def _confidence_caps_for_state(trade: TradeIntelResult) -> tuple[str, ...]:
    analysis_caps = tuple(f"analysis:{cap}" for cap in trade.analysis_confidence_caps)
    trade_caps = tuple(
        f"mv_tic:{cap.maximum_score}:{cap.reason}"
        for cap in trade.confidence.caps_applied
    )
    return _dedupe(analysis_caps + trade_caps)


def _confidence_caps_for_symbol_state(
    trade: TradeIntelResult,
    scoped_symbol: DailyAttentionScopeSymbol,
    stale_portfolio_context: _StalePortfolioContext | None,
) -> tuple[str, ...]:
    caps = _confidence_caps_for_state(trade)
    if stale_portfolio_context is not None and scoped_symbol.held:
        caps = _dedupe(caps + ("portfolio_context_stale",))
    return caps


def _load_last_known_holdings(
    portfolio_history_store: PortfolioHistoryReader | None,
) -> tuple[_StalePortfolioContext | None, tuple[str, ...]]:
    if portfolio_history_store is None:
        return None, ("No previous holdings snapshot exists.",)
    try:
        snapshot = portfolio_history_store.get_latest_snapshot()
    except Exception as exc:  # pragma: no cover - storage implementations vary.
        return None, (f"Previous holdings snapshot lookup failed: {exc}",)

    if snapshot is None or not snapshot.positions:
        return None, ("No previous holdings snapshot exists.",)

    holdings = tuple(
        dict.fromkeys(
            position.canonical_symbol.strip().upper()
            for position in snapshot.positions
            if position.canonical_symbol and position.canonical_symbol.strip()
        )
    )
    if not holdings:
        return None, ("No previous holdings snapshot exists.",)

    captured_at = snapshot.captured_at_israel or snapshot.captured_at_utc
    limitations = (
        "Live portfolio verification is unavailable; "
        f"using last known holdings from {captured_at}; position context may be stale.",
        "Portfolio context is based on a previously captured holdings snapshot.",
    )
    return (
        _StalePortfolioContext(
            holdings=holdings,
            captured_at=captured_at,
            snapshot_id=snapshot.snapshot_id,
            limitations=limitations,
        ),
        (),
    )


def _degraded_portfolio_limitations(
    stale_context: _StalePortfolioContext | None,
    *,
    has_watchlists: bool,
) -> tuple[str, ...]:
    if stale_context is not None:
        return stale_context.limitations
    limitations = [
        "Live portfolio verification is unavailable.",
        "No previous holdings snapshot exists.",
        "Today cannot prioritize current holdings.",
    ]
    if has_watchlists:
        limitations.append(
            "Today is limited to explicitly enabled watchlist symbols."
        )
    return tuple(limitations)


def _stale_symbol_limitations(
    scoped_symbol: DailyAttentionScopeSymbol,
    stale_context: _StalePortfolioContext | None,
) -> tuple[str, ...]:
    if stale_context is None or not scoped_symbol.held:
        return ()
    return (
        "Portfolio context is based on a previously captured holdings snapshot.",
        f"{scoped_symbol.symbol}: included from last known holdings captured at {stale_context.captured_at}.",
        "Live portfolio verification is unavailable; position context may be stale.",
    )


def _stale_symbol_provenance(
    scoped_symbol: DailyAttentionScopeSymbol,
    stale_context: _StalePortfolioContext | None,
) -> tuple[str, ...]:
    if stale_context is None or not scoped_symbol.held:
        return ()
    snapshot = (
        "unknown"
        if stale_context.snapshot_id is None
        else str(stale_context.snapshot_id)
    )
    return (
        f"portfolio_history:last_known_holdings:{stale_context.captured_at}:snapshot={snapshot}",
    )


def _anchor_price(anchor: LevelAnchor | None) -> float | None:
    return None if anchor is None else anchor.price


def _anchor_quality(anchor: LevelAnchor | None) -> str | None:
    return None if anchor is None else anchor.quality_band.value


def _provider_provenance(analysis: AnalysisResult | None) -> tuple[str, ...]:
    if analysis is None:
        return ()
    entries = tuple(
        _provenance_entry(
            entry.provider,
            entry.capability.value,
            entry.freshness.value,
            entry.cached,
            entry.fallback_chain,
        )
        for entry in analysis.provenance
    )
    if entries:
        return entries
    status = analysis.data_status
    provider_results = (
        status.price,
        status.candles,
        status.news,
    )
    return tuple(
        _provenance_entry(
            result.provider,
            result.capability.value,
            result.freshness.value,
            result.cached,
            result.fallback_chain,
        )
        for result in provider_results
        if result is not None
    )


def _provenance_entry(
    provider: str,
    capability: str,
    freshness: str,
    cached: bool,
    fallback_chain: tuple[str, ...],
) -> str:
    parts = [capability, provider, freshness]
    if cached:
        parts.append("cached")
    if fallback_chain:
        parts.append("fallback=" + ">".join(fallback_chain))
    return ":".join(parts)


def _capture_metadata(now: datetime | None) -> tuple[str, str, str, str]:
    session = current_market_session(now)
    captured_utc = session.current_time_et.astimezone(UTC)
    captured_israel = to_israel(captured_utc)
    return (
        captured_utc.isoformat().replace("+00:00", "Z"),
        captured_israel.isoformat(),
        session.current_time_et.date().isoformat(),
        session.session.value,
    )


def _setup_lane(status: SetupStatus) -> AttentionLane | None:
    if status is SetupStatus.PENDING_CONFIRMATION:
        return AttentionLane.NEAR_CONFIRMATION
    if status is SetupStatus.FAILED:
        return AttentionLane.FAILED_SETUP
    if status is SetupStatus.DEVELOPING:
        return AttentionLane.DEVELOPING_SETUP
    return None


def _setup_evidence(trade: TradeIntelResult) -> tuple[str, ...]:
    evidence = [_setup_status_evidence(trade)]
    evidence.extend(trade.setup.evidence[:3])
    if trade.setup.status in {
        SetupStatus.PENDING_CONFIRMATION,
        SetupStatus.FAILED,
        SetupStatus.DEVELOPING,
    }:
        evidence.extend(trade.confirmation_needed[:2])
    return _dedupe(tuple(evidence))


def _setup_status_evidence(trade: TradeIntelResult) -> str:
    return (
        f"Setup read: {trade.setup.kind.value}; status "
        f"{trade.setup.status.value}; direction {trade.setup.direction.value}."
    )


def _confidence_summary(trade: TradeIntelResult) -> str:
    caps = (
        *trade.analysis_confidence_caps,
        *(
            f"{cap.maximum_score}% maximum because {_lower_sentence(cap.reason)}"
            for cap in trade.confidence.caps_applied
        ),
    )
    return (
        format_read_quality(
            trade.confidence.final_score,
            trade.confidence.band,
            caps,
            context="Use this as a setup-quality read, not a standalone decision.",
        )
        + f" Base analysis confidence {trade.confidence.base_score}%."
    )


def _current_session_limitations(
    analysis: AnalysisResult,
    *,
    now: datetime | None,
) -> tuple[str, ...]:
    current = current_market_session(now)
    if current.session is MarketSession.PREMARKET:
        requested = PortfolioQuestionKind.PREMARKET
        timestamp = (
            analysis.extended_hours.premarket_price_timestamp
            if analysis.extended_hours is not None
            else None
        )
    elif current.session is MarketSession.AFTER_HOURS:
        requested = PortfolioQuestionKind.AFTER_HOURS
        candles = (
            analysis.data_status.candles.data
            if analysis.data_status.candles is not None
            else None
        )
        timestamp = latest_session_timestamp(candles, requested)
    else:
        return ()

    validation = validate_session_data(timestamp, requested, now=now)
    if validation.usable:
        return ()
    return (validation.reason,)


def _scope_coverage_limitations(
    scope: DailyAttentionScope,
    analyses: dict[str, AnalysisResult],
) -> tuple[str, ...]:
    missing = tuple(
        scoped.symbol
        for scoped in scope.symbols
        if scoped.symbol not in analyses
    )
    if not missing:
        return ()
    return (
        "Current attention data is unavailable for scoped symbols: "
        + ", ".join(missing)
        + ".",
    )


def _ordered_analysis_results(
    scope: DailyAttentionScope,
    analyses: dict[str, AnalysisResult],
) -> tuple[AnalysisResult, ...]:
    return tuple(
        analyses[scoped.symbol]
        for scoped in scope.symbols
        if scoped.symbol in analyses
    )


def _ordered_trade_intel_results(
    scope: DailyAttentionScope,
    trade_intel: dict[str, TradeIntelResult],
) -> tuple[TradeIntelResult, ...]:
    return tuple(
        trade_intel[scoped.symbol]
        for scoped in scope.symbols
        if scoped.symbol in trade_intel
    )


def _answer(result: DailyAttentionResult) -> str:
    if not result.available:
        reason = result.limitations[0] if result.limitations else (
            "required portfolio-first scope is unavailable."
        )
        return f"Current attention is unavailable: {_sentence(trader_text(reason))}"

    unique_symbols = tuple(dict.fromkeys(item.symbol for item in result.items))
    data_limited_symbols = tuple(
        dict.fromkeys(
            item.symbol
            for item in result.items
            if item.attention_lane is AttentionLane.DATA_LIMITED
        )
    )
    scoped_count = len(result.scope.symbols) if result.scope is not None else 0
    if _all_scoped_symbols_are_data_limited(result):
        return (
            "No high-confidence attention candidate is available. "
            f"All {scoped_count} scoped symbols are data-limited; no reliable "
            "current attention conclusion is supported."
        )

    portfolio_items = _items_for_lane(result, AttentionLane.PORTFOLIO_ATTENTION)
    setup_items = tuple(
        item
        for item in result.items
        if item.attention_lane in {
            AttentionLane.NEAR_CONFIRMATION,
            AttentionLane.FAILED_SETUP,
            AttentionLane.DEVELOPING_SETUP,
        }
    )
    if portfolio_items:
        lead = (
            f"{portfolio_items[0].symbol} is the current portfolio name to review first."
        )
        if setup_items:
            lead += (
                f" {len(tuple(dict.fromkeys(item.symbol for item in setup_items)))} "
                "scoped symbol(s) also have supported setup context."
            )
        return lead
    if setup_items:
        return (
            f"{len(tuple(dict.fromkeys(item.symbol for item in setup_items)))} "
            "scoped symbol(s) have supported setup context; "
            "no reliable portfolio-first attention item is available."
        )
    if data_limited_symbols:
        return (
            f"{len(data_limited_symbols)} of {scoped_count} scoped symbol(s) are data-limited; "
            "no reliable portfolio-attention or setup conclusion is supported."
        )
    if unique_symbols:
        return (
            "No scoped symbol qualifies for Portfolio Attention, Near Confirmation, "
            "Failed Setup, Developing Setup, or Data Limited."
        )
    return (
        "No current portfolio holding or explicitly enabled local watchlist symbol "
        "qualifies for a supported attention lane."
    )


def _format_lane(
    result: DailyAttentionResult,
    lane: AttentionLane,
) -> str:
    items = _items_for_lane(result, lane)
    if not items:
        return "None."
    if lane is AttentionLane.DATA_LIMITED and _all_scoped_symbols_are_data_limited(result):
        return _format_all_data_limited_mode(result, items)
    return "\n".join(_format_item(item) for item in items)


def _all_scoped_symbols_are_data_limited(result: DailyAttentionResult) -> bool:
    if result.scope is None:
        return False
    scoped_symbols = tuple(scoped.symbol for scoped in result.scope.symbols)
    if not scoped_symbols:
        return False
    data_limited_symbols = {
        item.symbol
        for item in result.items
        if item.attention_lane is AttentionLane.DATA_LIMITED
    }
    supported_symbols = {
        item.symbol
        for item in result.items
        if item.attention_lane is not AttentionLane.DATA_LIMITED
    }
    return (
        not supported_symbols
        and all(symbol in data_limited_symbols for symbol in scoped_symbols)
    )


def _format_all_data_limited_mode(
    result: DailyAttentionResult,
    items: tuple[DailyAttentionItem, ...],
) -> str:
    scoped_count = len(result.scope.symbols) if result.scope is not None else len(items)
    lines = [
        (
            "No high-confidence attention candidate is available across "
            f"{scoped_count} scoped symbol(s)."
        ),
        "",
        "Why data-limited:",
        *_data_limited_reason_lines(result, items),
        "",
        "Closest but still unreliable:",
        "- Closest to confirmation: "
        + _candidate_symbols(
            items,
            lambda item: _item_evidence_contains(item, "status pending_confirmation"),
        ),
        "- Structurally vulnerable: "
        + _candidate_symbols(
            items,
            lambda item: _item_evidence_contains(
                item,
                "mv-tic setup: breakdown",
                "setup read: breakdown",
                "direction bearish",
                "status failed",
            ),
        ),
        "- Developing but low confidence: "
        + _candidate_symbols(
            items,
            lambda item: _item_evidence_contains(item, "status developing"),
        ),
        (
            "These candidates remain data-limited; they are not reliable "
            "opportunities."
        ),
        "",
        "Data-limited candidates:",
        *(_format_item(item) for item in items),
    ]
    return "\n".join(lines)


def _data_limited_reason_lines(
    result: DailyAttentionResult,
    items: tuple[DailyAttentionItem, ...],
) -> tuple[str, ...]:
    categories = (
        (
            "Stale/fallback price",
            (
                "price data is stale",
                "price data is delayed",
                "price data is from a fallback provider",
                "stale price",
                "delayed price",
            ),
        ),
        (
            "Fallback candles",
            (
                "candles are from a fallback provider",
                "fallback candles",
                "historical-only candle",
            ),
        ),
        (
            "Unreliable or missing volume",
            (
                "volume confirmation is incomplete",
                "volume data is unreliable",
                "volume is unavailable",
                "missing volume",
                "relative volume unavailable",
            ),
        ),
        (
            "Catalyst/news limitation",
            (
                "news data is unavailable",
                "fresh news is unavailable",
                "news is stale",
                "catalyst",
                "recognized catalyst contradiction",
            ),
        ),
    )
    lines = [
        f"- {label}: {_symbols_matching_limitations(items, needles)}."
        for label, needles in categories
    ]
    confidence_caps = _symbols_with_confidence_caps(result, items)
    lines.append(f"- Confidence blockers: {confidence_caps}.")
    return tuple(lines)


def _symbols_matching_limitations(
    items: tuple[DailyAttentionItem, ...],
    needles: tuple[str, ...],
) -> str:
    symbols = tuple(
        dict.fromkeys(
            item.symbol
            for item in items
            if any(
                needle in " ".join(item.limitations).lower()
                for needle in needles
            )
        )
    )
    return ", ".join(symbols) if symbols else "not reported by existing limitations"


def _symbols_with_confidence_caps(
    result: DailyAttentionResult,
    items: tuple[DailyAttentionItem, ...],
) -> str:
    labels: list[str] = []
    if (
        result.portfolio_result is not None
        and result.portfolio_result.confidence.caps_applied
    ):
        labels.append("portfolio read")
    labels.extend(
        item.symbol
        for item in items
        if "caps:" in item.confidence.lower()
        or "maximum because" in item.confidence.lower()
    )
    deduped = tuple(dict.fromkeys(labels))
    return ", ".join(deduped) if deduped else "not reported by existing confidence output"


def _candidate_symbols(
    items: tuple[DailyAttentionItem, ...],
    predicate,
) -> str:
    symbols = tuple(
        dict.fromkeys(
            item.symbol
            for item in items
            if predicate(item)
        )
    )
    return ", ".join(symbols) if symbols else "none identified from existing setup evidence"


def _item_evidence_contains(
    item: DailyAttentionItem,
    *needles: str,
) -> bool:
    text = " ".join(item.evidence).lower()
    return any(needle in text for needle in needles)


def _items_for_lane(
    result: DailyAttentionResult,
    lane: AttentionLane,
) -> tuple[DailyAttentionItem, ...]:
    return tuple(
        item for item in result.items if item.attention_lane is lane
    )


def _format_item(item: DailyAttentionItem) -> str:
    evidence = " ".join(_sentence(trader_text(value)) for value in item.evidence)
    source = ", ".join(item.source)
    return (
        f"- {item.symbol} [{source}]: {evidence} "
        f"Confidence: {trader_text(item.confidence)}"
    )


def _format_confidence(result: DailyAttentionResult) -> str:
    lines: list[str] = []
    portfolio = result.portfolio_result
    if portfolio is not None:
        confidence = portfolio.confidence
        if confidence.caps_applied:
            text = "Portfolio read quality:\n" + format_read_quality(
                confidence.final_score,
                confidence.band,
                confidence.caps_applied,
                context="Use this as a portfolio triage read, not a standalone decision.",
            )
        else:
            text = f"Portfolio read quality: {confidence.final_score}% - {confidence.band}."
        lines.append(text)

    seen: set[str] = set()
    for item in result.items:
        if item.symbol in seen:
            continue
        seen.add(item.symbol)
        lines.append(f"{item.symbol}: {trader_text(item.confidence)}")
    return "\n".join(lines) if lines else "Confidence is unavailable."


def _format_limitations(result: DailyAttentionResult) -> str:
    lines = list(result.limitations)
    global_limitations = set(result.limitations)
    for item in result.items:
        lines.extend(
            f"{item.symbol}: {limitation}"
            for limitation in item.limitations
            if limitation not in global_limitations
        )
    deduped = compress_trader_limitations(_dedupe(tuple(lines)))
    return (
        "\n".join(f"- {_sentence(trader_text(limitation))}" for limitation in deduped)
        if deduped
        else "No additional attention limitations were reported."
    )


def _unavailable_result(
    question: str,
    reason: str,
    *,
    portfolio_result: PortfolioAnalysisResult | None = None,
    limitations: tuple[str, ...] = (),
    now: datetime | None = None,
) -> DailyAttentionResult:
    captured_at_utc, captured_at_israel, market_date_et, market_session = (
        _capture_metadata(now)
    )
    return DailyAttentionResult(
        question=question,
        available=False,
        scope=None,
        items=(),
        portfolio_result=portfolio_result,
        limitations=_dedupe((reason,) + limitations),
        captured_at_utc=captured_at_utc,
        captured_at_israel=captured_at_israel,
        market_date_et=market_date_et,
        market_session=market_session,
    )


def _parse_enabled_watchlist_definitions(
    section: tuple[tuple[int, str], ...],
) -> tuple[LocalWatchlist, ...]:
    index = next(
        (
            position
            for position, (_indent, content) in enumerate(section)
            if content.startswith("enabled_watchlists:")
        ),
        None,
    )
    if index is None:
        return ()

    watchlists_indent, content = section[index]
    inline = content.split(":", 1)[1].strip()
    if inline == "{}":
        return ()
    if inline:
        raise DailyAttentionScopeError(
            "daily_attention.enabled_watchlists must be a YAML mapping."
        )

    definitions: list[LocalWatchlist] = []
    children = section[index + 1 :]
    position = 0
    while position < len(children):
        indent, child = children[position]
        if indent <= watchlists_indent:
            break
        if not child.endswith(":") or child.startswith("- "):
            raise DailyAttentionScopeError(
                "daily_attention.enabled_watchlists contains an invalid watchlist definition."
            )

        name = _normalize_watchlist_name(_yaml_scalar(child[:-1]))
        name_indent = indent
        position += 1
        block: list[tuple[int, str]] = []
        while position < len(children) and children[position][0] > name_indent:
            block.append(children[position])
            position += 1
        definitions.append(
            LocalWatchlist(
                name=name,
                symbols=_parse_watchlist_symbols(tuple(block), name),
            )
        )
    return tuple(definitions)


def _parse_watchlist_symbols(
    block: tuple[tuple[int, str], ...],
    name: str,
) -> tuple[str, ...]:
    index = next(
        (
            position
            for position, (_indent, content) in enumerate(block)
            if content.startswith("symbols:")
        ),
        None,
    )
    if index is None:
        raise DailyAttentionScopeError(
            f"Attention watchlist {name} is missing a symbols list."
        )

    indent, content = block[index]
    inline = content.split(":", 1)[1].strip()
    if inline == "[]":
        return ()
    if inline:
        raise DailyAttentionScopeError(
            f"Attention watchlist {name} symbols must be a YAML list."
        )

    symbols: list[str] = []
    for child_indent, child in block[index + 1 :]:
        if child_indent <= indent:
            break
        if not child.startswith("- "):
            raise DailyAttentionScopeError(
                f"Attention watchlist {name} contains an invalid symbol entry."
            )
        symbol = _normalize_symbol(_yaml_scalar(child[2:]))
        if symbol not in symbols:
            symbols.append(symbol)
    return tuple(symbols)


def _yaml_lines(text: str) -> tuple[tuple[int, str], ...]:
    lines: list[tuple[int, str]] = []
    for raw_line in text.splitlines():
        content = raw_line.strip()
        if not content or content.startswith("#"):
            continue
        indent = len(raw_line) - len(raw_line.lstrip(" "))
        lines.append((indent, content))
    return tuple(lines)


def _section_end(
    lines: tuple[tuple[int, str], ...],
    start: int,
    parent_indent: int,
) -> int:
    for index in range(start, len(lines)):
        if lines[index][0] <= parent_indent:
            return index
    return len(lines)


def _yaml_scalar(value: str) -> str:
    return value.strip().strip("\"'")


def _normalize_watchlist_name(name: str) -> str:
    clean = name.strip()
    if not _WATCHLIST_NAME_RE.fullmatch(clean):
        raise DailyAttentionScopeError(
            f"Invalid attention watchlist name: {name!r}."
        )
    return clean


def _normalize_symbol(symbol: str) -> str:
    clean = symbol.strip().upper()
    if not _SYMBOL_RE.fullmatch(clean):
        raise DailyAttentionScopeError(
            f"Invalid attention symbol: {symbol!r}."
        )
    return clean


def _dedupe(values: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(value for value in values if value))


def _sentence(value: str) -> str:
    clean = value.strip()
    if not clean:
        return clean
    return clean if clean.endswith((".", "!", "?")) else clean + "."


def _lower_sentence(value: str) -> str:
    clean = value.strip().rstrip(".")
    if not clean:
        return clean
    return clean[0].lower() + clean[1:]
