"""Pure Phase 5 assembly for minimum viable Trade Intelligence."""

from __future__ import annotations

from ai_market_workstation.models import AnalysisResult
from ai_market_workstation.trade_intel.context import build_trade_intel_context
from ai_market_workstation.trade_intel.models import (
    LevelAnchor,
    TradeIntelRequest,
    TradeIntelResult,
)
from ai_market_workstation.trade_intel.setups import classify_setup
from ai_market_workstation.trade_intel.structure import build_setup_structure


def analyze_trade_intel_from_analysis(
    analysis: AnalysisResult,
    question: str | None = None,
) -> TradeIntelResult:
    """Assemble existing MV-TIC artifacts without fetching or recomputing data."""

    technical = analysis.technical_analysis
    setup = classify_setup(technical)
    structure = build_setup_structure(setup, technical)
    context = build_trade_intel_context(analysis, setup, structure)

    limitations = _dedupe_strings(
        setup.limitations
        + _anchor_limitations(structure.support_anchor)
        + _anchor_limitations(structure.resistance_anchor)
        + structure.invalidation.limitations
        + structure.limitations
        + context.volume_confirmation.limitations
        + context.catalyst.limitations
        + context.session_context.limitations
        + context.limitations
        + analysis.data_status.limitations
    )
    symbol = analysis.symbol.strip().upper()
    return TradeIntelResult(
        request=TradeIntelRequest(
            symbol=symbol,
            question=(question or "").strip(),
        ),
        symbol=symbol,
        setup=setup,
        support_anchor=structure.support_anchor,
        resistance_anchor=structure.resistance_anchor,
        volume_confirmation=context.volume_confirmation,
        catalyst=context.catalyst,
        session_context=context.session_context,
        confirmation_needed=structure.confirmation_needed,
        invalidation=structure.invalidation,
        confidence=context.confidence,
        analysis_confidence_caps=analysis.confidence.caps_applied,
        data_status=analysis.data_status,
        limitations=limitations,
    )


def _anchor_limitations(anchor: LevelAnchor | None) -> tuple[str, ...]:
    return anchor.limitations if anchor is not None else ()


def _dedupe_strings(values: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(value for value in values if value))
