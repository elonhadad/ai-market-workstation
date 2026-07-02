"""In-memory shared analysis session built from a fresh Today run.

This module does not fetch data, route questions, persist state, or add a new
scoring model.  It only keeps the already-computed symbol analysis objects from
Today available for coherent follow-up answers.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ai_market_workstation.daily_attention import DailyAttentionResult
from ai_market_workstation.models import AnalysisResult
from ai_market_workstation.trade_intel import TradeIntelResult


@dataclass(frozen=True)
class AnalysisSessionSymbol:
    symbol: str
    analysis: AnalysisResult
    trade_intel: TradeIntelResult | None
    sources: tuple[str, ...] = field(default_factory=tuple)
    confidence: str = "unavailable"
    limitations: tuple[str, ...] = field(default_factory=tuple)
    provider_provenance: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class AnalysisSession:
    """One coherent in-process market analysis snapshot."""

    symbols: tuple[AnalysisSessionSymbol, ...]
    captured_at_utc: str
    captured_at_israel: str
    market_date_et: str
    market_session: str
    scope_symbols: tuple[str, ...] = field(default_factory=tuple)
    enabled_watchlists: tuple[str, ...] = field(default_factory=tuple)
    limitations: tuple[str, ...] = field(default_factory=tuple)

    def get(self, symbol: str) -> AnalysisSessionSymbol | None:
        target = symbol.strip().upper()
        return next((item for item in self.symbols if item.symbol == target), None)

    def contains(self, symbol: str, *, require_trade_intel: bool = False) -> bool:
        item = self.get(symbol)
        if item is None:
            return False
        return item.trade_intel is not None if require_trade_intel else True


def build_analysis_session_from_attention(
    result: DailyAttentionResult,
) -> AnalysisSession | None:
    """Project already-computed Daily Attention analyses into a session."""

    if not result.analysis_results:
        return None

    analyses = {
        analysis.symbol.strip().upper(): analysis
        for analysis in result.analysis_results
        if analysis.symbol and analysis.symbol.strip()
    }
    trade_intel = {
        trade.symbol.strip().upper(): trade
        for trade in result.trade_intel_results
        if trade.symbol and trade.symbol.strip()
    }
    state_by_symbol = {
        state.symbol.strip().upper(): state
        for state in result.symbol_states
        if state.symbol and state.symbol.strip()
    }
    scope_sources = (
        {
            scoped.symbol.strip().upper(): scoped.sources
            for scoped in result.scope.symbols
        }
        if result.scope is not None
        else {}
    )
    ordered_symbols = _ordered_symbols(result, analyses)
    session_symbols: list[AnalysisSessionSymbol] = []
    for symbol in ordered_symbols:
        analysis = analyses.get(symbol)
        if analysis is None:
            continue
        state = state_by_symbol.get(symbol)
        session_symbols.append(
            AnalysisSessionSymbol(
                symbol=symbol,
                analysis=analysis,
                trade_intel=trade_intel.get(symbol),
                sources=(
                    state.sources
                    if state is not None
                    else scope_sources.get(symbol, ())
                ),
                confidence=(
                    _confidence_label(
                        state.confidence_score,
                        state.confidence_band,
                    )
                    if state is not None
                    else "unavailable"
                ),
                limitations=state.limitations if state is not None else (),
                provider_provenance=(
                    state.provider_provenance
                    if state is not None
                    else ()
                ),
            )
        )

    if not session_symbols:
        return None
    return AnalysisSession(
        symbols=tuple(session_symbols),
        captured_at_utc=result.captured_at_utc,
        captured_at_israel=result.captured_at_israel,
        market_date_et=result.market_date_et,
        market_session=result.market_session,
        scope_symbols=(
            tuple(scoped.symbol for scoped in result.scope.symbols)
            if result.scope is not None
            else tuple(item.symbol for item in session_symbols)
        ),
        enabled_watchlists=(
            result.scope.enabled_watchlists
            if result.scope is not None
            else ()
        ),
        limitations=result.limitations,
    )


def _ordered_symbols(
    result: DailyAttentionResult,
    analyses: dict[str, AnalysisResult],
) -> tuple[str, ...]:
    ordered: list[str] = []
    if result.scope is not None:
        ordered.extend(scoped.symbol for scoped in result.scope.symbols)
    ordered.extend(analysis.symbol.strip().upper() for analysis in result.analysis_results)
    return tuple(symbol for symbol in dict.fromkeys(ordered) if symbol in analyses)


def _confidence_label(score: int | None, band: str) -> str:
    if score is None:
        return band or "unavailable"
    return f"{score}% - {band}"
