"""Pure multi-symbol comparison over existing analysis and MV-TIC results."""

from __future__ import annotations

from dataclasses import dataclass, field

from ai_market_workstation.confidence_wording import (
    compress_trader_limitations,
    format_trader_confidence_limits,
    trader_limitations,
)
from ai_market_workstation.models import AnalysisResult
from ai_market_workstation.safety import (
    assert_safe_response,
    validate_trade_intel_text,
)
from ai_market_workstation.trade_intel.models import (
    LevelAnchor,
    LevelQualityBand,
    SetupKind,
    SetupStatus,
    TradeIntelResult,
    VolumeState,
)


@dataclass(frozen=True)
class SymbolComparisonItem:
    analysis: AnalysisResult
    trade_intel: TradeIntelResult

    def __post_init__(self) -> None:
        if self.analysis.symbol.strip().upper() != self.trade_intel.symbol:
            raise ValueError(
                "SymbolComparisonItem analysis and MV-TIC symbols must match."
            )


@dataclass(frozen=True)
class SymbolComparisonResult:
    question: str
    items: tuple[SymbolComparisonItem, ...]
    strongest: tuple[str, ...]
    weakest: tuple[str, ...]
    highest_confidence: tuple[str, ...]
    lowest_confidence: tuple[str, ...]
    comparison_supported: bool
    all_low_confidence: bool
    conclusion: str
    limitations: tuple[str, ...] = field(default_factory=tuple)
    advisory_note: str = "Research context, not an instruction to trade."


_STATUS_ORDER = {
    SetupStatus.UNAVAILABLE: 0,
    SetupStatus.NO_CLEAR_SETUP: 1,
    SetupStatus.FAILED: 2,
    SetupStatus.DEVELOPING: 3,
    SetupStatus.PENDING_CONFIRMATION: 4,
    SetupStatus.CONFIRMED: 5,
}
_LEVEL_ORDER = {
    LevelQualityBand.UNAVAILABLE: 0,
    LevelQualityBand.WEAK: 1,
    LevelQualityBand.USABLE: 2,
    LevelQualityBand.STRONG: 3,
}
_VOLUME_ORDER = {
    VolumeState.UNAVAILABLE: 0,
    VolumeState.CONTRADICTORY: 1,
    VolumeState.WEAK: 2,
    VolumeState.NEUTRAL: 3,
    VolumeState.ALIGNED: 4,
}


def compare_symbols(
    question: str,
    items: tuple[SymbolComparisonItem, ...],
) -> SymbolComparisonResult:
    """Compare existing MV-TIC outputs without fetching or rescoring data."""

    if len(items) < 2:
        return SymbolComparisonResult(
            question=question.strip(),
            items=items,
            strongest=(),
            weakest=(),
            highest_confidence=(),
            lowest_confidence=(),
            comparison_supported=False,
            all_low_confidence=bool(items) and all(
                _is_low_confidence(item) for item in items
            ),
            conclusion=(
                "Symbol comparison is unavailable because at least two analyzed "
                "symbols are required."
            ),
            limitations=(
                "At least two existing symbol analysis and setup-read result pairs are required.",
            ),
        )

    symbols = tuple(item.trade_intel.symbol for item in items)
    if len(set(symbols)) != len(symbols):
        return SymbolComparisonResult(
            question=question.strip(),
            items=items,
            strongest=(),
            weakest=(),
            highest_confidence=(),
            lowest_confidence=(),
            comparison_supported=False,
            all_low_confidence=all(_is_low_confidence(item) for item in items),
            conclusion=(
                "Symbol comparison is unavailable because duplicate symbols were supplied."
            ),
            limitations=("Each compared symbol must be unique.",),
        )

    all_low = all(_is_low_confidence(item) for item in items)
    confidence_scores = tuple(
        item.trade_intel.confidence.final_score for item in items
    )
    highest_confidence = _symbols_with_value(
        items,
        confidence_scores,
        max(confidence_scores),
    )
    lowest_confidence = _symbols_with_value(
        items,
        confidence_scores,
        min(confidence_scores),
    )

    comparable = tuple(
        item
        for item in items
        if item.trade_intel.setup.status is not SetupStatus.UNAVAILABLE
    )
    if len(comparable) < 2:
        unavailable_symbols = tuple(
            item.trade_intel.symbol
            for item in items
            if item.trade_intel.setup.status is SetupStatus.UNAVAILABLE
        )
        return SymbolComparisonResult(
            question=question.strip(),
            items=items,
            strongest=(),
            weakest=(),
            highest_confidence=highest_confidence,
            lowest_confidence=lowest_confidence,
            comparison_supported=False,
            all_low_confidence=all_low,
            conclusion=(
                "No setup comparison is supported because fewer than two symbols "
                "have available setup classifications."
            ),
            limitations=(
                _comparison_limitations(items)
                + (
                    "Unavailable setup classifications were excluded from "
                    "strongest and weakest setup comparisons: "
                    + ", ".join(unavailable_symbols)
                    + ".",
                )
            ),
        )

    structural_keys = tuple(_structural_key(item.trade_intel) for item in comparable)
    strongest_key = max(structural_keys)
    weakest_key = min(structural_keys)
    strongest = tuple(
        item.trade_intel.symbol
        for item in comparable
        if _structural_key(item.trade_intel) == strongest_key
    )
    weakest = tuple(
        item.trade_intel.symbol
        for item in comparable
        if _structural_key(item.trade_intel) == weakest_key
    )

    reliable_strongest = tuple(
        symbol
        for symbol in strongest
        if not _is_low_confidence(_item_for_symbol(items, symbol))
    )
    winner_supported = len(reliable_strongest) == 1 and not all_low
    if all_low:
        conclusion = (
            "All compared symbols are low confidence, so no strongest setup is "
            "identified. Review the per-symbol limitations before drawing a comparison."
        )
        strongest_output: tuple[str, ...] = ()
    elif winner_supported:
        winner = reliable_strongest[0]
        others = tuple(symbol for symbol in symbols if symbol != winner)
        conclusion = (
            f"{winner} has the strongest supported setup structure in this "
            f"comparison. Compared with {_join_symbols(others)}, the conclusion comes "
            "from setup status, required anchor quality, and volume state; confidence "
            "is shown separately."
        )
        strongest_output = (winner,)
    elif len(strongest) > 1:
        conclusion = (
            "No single strongest setup is identified because "
            f"{_join_symbols(strongest)} have equivalent setup structural evidence."
        )
        strongest_output = strongest
    else:
        conclusion = (
            "No strongest setup is identified because the leading structural "
            "candidate remains low confidence."
        )
        strongest_output = ()

    return SymbolComparisonResult(
        question=question.strip(),
        items=items,
        strongest=strongest_output,
        weakest=weakest,
        highest_confidence=highest_confidence,
        lowest_confidence=lowest_confidence,
        comparison_supported=True,
        all_low_confidence=all_low,
        conclusion=conclusion,
        limitations=_comparison_limitations(items),
    )


def format_symbol_comparison(result: SymbolComparisonResult) -> str:
    """Render a comparison from structured results only."""

    sections = {
        "Answer": result.conclusion,
        "Compared symbols": _format_compared_symbols(result.items),
        "Strongest setup": _format_extreme(
            result,
            result.strongest,
            empty=(
                "No reliable strongest setup is identified from the available "
                "setup evidence."
            ),
        ),
        "Weakest setup": _format_extreme(
            result,
            result.weakest,
            empty="No weakest setup is available.",
        ),
        "Confidence comparison": _format_confidence_comparison(result),
        "Key invalidations": _format_invalidations(result.items),
        "Limitations": _format_limitations(result),
        "Advisory": result.advisory_note,
    }
    rendered = "\n".join(
        f"{title}\n{body}\n"
        for title, body in sections.items()
    ).rstrip()
    assert_safe_response(sections)
    validate_trade_intel_text(rendered)
    return rendered


def _structural_key(result: TradeIntelResult) -> tuple[int, int, int]:
    return (
        _STATUS_ORDER[result.setup.status],
        _LEVEL_ORDER[_required_anchor_quality(result)],
        _VOLUME_ORDER[result.volume_confirmation.state],
    )


def _join_symbols(symbols: tuple[str, ...]) -> str:
    if len(symbols) == 1:
        return symbols[0]
    if len(symbols) == 2:
        return f"{symbols[0]} and {symbols[1]}"
    return f"{', '.join(symbols[:-1])}, and {symbols[-1]}"


def _required_anchor_quality(result: TradeIntelResult) -> LevelQualityBand:
    anchors: tuple[LevelAnchor | None, ...]
    if result.setup.kind is SetupKind.BREAKOUT:
        anchors = (result.resistance_anchor,)
    elif result.setup.kind in {
        SetupKind.BREAKDOWN,
        SetupKind.RECLAIM,
        SetupKind.PULLBACK,
    }:
        anchors = (result.support_anchor,)
    elif result.setup.kind is SetupKind.RANGE:
        anchors = (result.support_anchor, result.resistance_anchor)
    else:
        return LevelQualityBand.UNAVAILABLE

    qualities = tuple(
        anchor.quality_band for anchor in anchors if anchor is not None
    )
    if len(qualities) != len(anchors) or not qualities:
        return LevelQualityBand.UNAVAILABLE
    return min(qualities, key=lambda quality: _LEVEL_ORDER[quality])


def _is_low_confidence(item: SymbolComparisonItem) -> bool:
    return item.trade_intel.confidence.band == "Low confidence"


def _item_for_symbol(
    items: tuple[SymbolComparisonItem, ...],
    symbol: str,
) -> SymbolComparisonItem:
    return next(item for item in items if item.trade_intel.symbol == symbol)


def _symbols_with_value(
    items: tuple[SymbolComparisonItem, ...],
    values: tuple[int, ...],
    selected: int,
) -> tuple[str, ...]:
    return tuple(
        item.trade_intel.symbol
        for item, value in zip(items, values, strict=True)
        if value == selected
    )


def _comparison_limitations(
    items: tuple[SymbolComparisonItem, ...],
) -> tuple[str, ...]:
    limitations: list[str] = []
    for item in items:
        symbol = item.trade_intel.symbol
        if item.trade_intel.setup.status is SetupStatus.UNAVAILABLE:
            limitations.append(
                f"{symbol}: setup classification is unavailable and cannot "
                "support a structural comparison."
            )
        limitations.extend(
            f"{symbol}: {limitation}"
            for limitation in trader_limitations(item.trade_intel.limitations)
        )
    return tuple(dict.fromkeys(limitations))


def _format_compared_symbols(
    items: tuple[SymbolComparisonItem, ...],
) -> str:
    if not items:
        return "No symbols were available for comparison."
    lines = [
        "Symbol | Held context | Setup | Status | Direction | Anchor quality | "
        "Volume | Confidence"
    ]
    for item in items:
        result = item.trade_intel
        lines.append(
            " | ".join(
                (
                    result.symbol,
                    "yes" if item.analysis.is_held else "no",
                    result.setup.kind.value,
                    result.setup.status.value,
                    result.setup.direction.value,
                    _required_anchor_quality(result).value,
                    result.volume_confirmation.state.value,
                    f"{result.confidence.final_score}% ({result.confidence.band})",
                )
            )
        )
    return "\n".join(lines)


def _format_extreme(
    result: SymbolComparisonResult,
    symbols: tuple[str, ...],
    *,
    empty: str,
) -> str:
    if not symbols:
        return empty
    if len(symbols) > 1:
        return (
            f"Tie: {_join_symbols(symbols)}. Their setup status, required anchor "
            "quality, and volume state are equivalent."
        )
    item = _item_for_symbol(result.items, symbols[0])
    trade_intel = item.trade_intel
    return (
        f"{trade_intel.symbol}: {trade_intel.setup.kind.value}; status "
        f"{trade_intel.setup.status.value}; required anchor quality "
        f"{_required_anchor_quality(trade_intel).value}; volume "
        f"{trade_intel.volume_confirmation.state.value}; confidence "
        f"{trade_intel.confidence.final_score}%."
    )


def _format_confidence_comparison(result: SymbolComparisonResult) -> str:
    if not result.items:
        return "Confidence comparison is unavailable."
    lines = [
        f"{item.trade_intel.symbol}: {item.trade_intel.confidence.final_score}% "
        f"— {item.trade_intel.confidence.band}."
        for item in result.items
    ]
    for item in result.items:
        trade_intel = item.trade_intel
        caps = [
            *trade_intel.analysis_confidence_caps,
            *(
                f"{cap.maximum_score}% maximum because {cap.reason.rstrip('.')}"
                for cap in trade_intel.confidence.caps_applied
            ),
        ]
        limits = format_trader_confidence_limits(caps, empty="none reported")
        lines.append(
            f"{trade_intel.symbol} confidence limits:\n{limits}"
        )
    lines.append(
        "Highest confidence: "
        + (
            ", ".join(result.highest_confidence)
            if result.highest_confidence
            else "unavailable"
        )
        + "."
    )
    lines.append(
        "Lowest confidence: "
        + (
            ", ".join(result.lowest_confidence)
            if result.lowest_confidence
            else "unavailable"
        )
        + "."
    )
    if result.all_low_confidence:
        lines.append("All compared symbols are low confidence.")
    return "\n".join(lines)


def _format_invalidations(
    items: tuple[SymbolComparisonItem, ...],
) -> str:
    if not items:
        return "No invalidation context is available."
    return "\n".join(
        f"- {item.trade_intel.symbol}: {item.trade_intel.invalidation.condition}"
        for item in items
    )


def _format_limitations(result: SymbolComparisonResult) -> str:
    if not result.limitations:
        return "No additional comparison limitations were reported."
    return "\n".join(
        f"- {limitation}"
        for limitation in compress_trader_limitations(result.limitations)
    )
