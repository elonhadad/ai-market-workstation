"""Pure MV-TIC setup structure derivation from existing technical artifacts."""

from __future__ import annotations

import math

from ai_market_workstation.technical.models import (
    PatternSignal,
    PriceLevel,
    TechnicalAnalysis,
    TimeframeAnalysis,
)
from ai_market_workstation.trade_intel.models import (
    InvalidationCondition,
    LevelAnchor,
    LevelQualityBand,
    LevelSide,
    SetupClassification,
    SetupKind,
    SetupStatus,
    SetupStructure,
)

MIN_INTRADAY_CANDLES = 3
INVALIDATION_ATR_MULTIPLE = 0.25
_WEAK_INVALIDATION_LIMITATION = (
    "Invalidation relies on a weak observed level; structural confidence is reduced."
)
_MISSING_ATR_LIMITATION = (
    "ATR is unavailable; invalidation uses a conservative close-through-anchor "
    "condition without a volatility buffer."
)
_TIMEFRAME_PRIORITY = {
    "5m": 0,
    "15m": 1,
    "1H": 2,
    "daily": 3,
}


def extract_level_anchors(
    technical: TechnicalAnalysis | None,
) -> tuple[LevelAnchor | None, LevelAnchor | None]:
    """Extract valid nearest support and resistance without recomputation."""

    primary = _select_primary_timeframe(technical)
    if technical is None or primary is None or primary.latest_close is None:
        return None, None

    latest = primary.latest_close
    if not _valid_number(latest) or latest <= 0:
        return None, None

    support = _build_level_anchor(
        technical.levels.nearest_support,
        expected_side=LevelSide.SUPPORT,
        latest=latest,
    )
    resistance = _build_level_anchor(
        technical.levels.nearest_resistance,
        expected_side=LevelSide.RESISTANCE,
        latest=latest,
    )
    return support, resistance


def build_setup_structure(
    setup: SetupClassification,
    technical: TechnicalAnalysis | None,
) -> SetupStructure:
    """Build anchors, invalidation, and confirmation requirements."""

    primary = _select_primary_timeframe(technical)
    support, resistance = extract_level_anchors(technical)
    patterns = _collect_patterns(technical)
    invalidation = _derive_invalidation(
        setup,
        primary,
        support,
        resistance,
        patterns,
    )
    confirmation_needed = _generate_confirmation_needed(
        setup,
        primary,
        support,
        resistance,
        patterns,
    )

    limitations: list[str] = []
    if technical is None:
        limitations.append("TechnicalAnalysis is unavailable.")
    elif primary is None:
        limitations.append("No usable 5m or 15m technical timeframe is available.")

    required_sides = _required_anchor_sides(setup)
    if LevelSide.SUPPORT in required_sides and support is None:
        limitations.append(
            "Observed support anchor is unavailable for this setup."
        )
    if LevelSide.RESISTANCE in required_sides and resistance is None:
        limitations.append(
            "Observed resistance anchor is unavailable for this setup."
        )

    limitations.extend(invalidation.limitations)
    return SetupStructure(
        setup=setup,
        support_anchor=support,
        resistance_anchor=resistance,
        invalidation=invalidation,
        confirmation_needed=_dedupe_strings(confirmation_needed),
        limitations=_dedupe_strings(tuple(limitations)),
    )


def _build_level_anchor(
    level: PriceLevel | None,
    *,
    expected_side: LevelSide,
    latest: float,
) -> LevelAnchor | None:
    if not _valid_price_level(level, expected_side=expected_side, latest=latest):
        return None
    assert level is not None

    quality = _level_quality_band(level)
    evidence = (
        f"Observed {expected_side.value} at {level.price:.2f}.",
        f"Level source is {level.source}.",
        f"Touch count is {level.touch_count}.",
        f"Source strength is {level.strength}.",
        _quality_evidence(quality),
    )
    limitations: tuple[str, ...] = ()
    if quality is LevelQualityBand.WEAK:
        limitations = (
            "Observed level has limited touch or source-strength evidence.",
        )

    return LevelAnchor(
        price=level.price,
        side=expected_side,
        source=level.source,
        touch_count=level.touch_count,
        source_strength=level.strength,
        quality_band=quality,
        evidence=evidence,
        limitations=limitations,
    )


def _level_quality_band(level: PriceLevel) -> LevelQualityBand:
    if level.touch_count >= 4 and level.strength >= 65:
        return LevelQualityBand.STRONG
    if level.touch_count >= 2 or level.strength >= 60:
        return LevelQualityBand.USABLE
    return LevelQualityBand.WEAK


def _quality_evidence(quality: LevelQualityBand) -> str:
    if quality is LevelQualityBand.STRONG:
        return "Quality is strong from repeated touches and source strength."
    if quality is LevelQualityBand.USABLE:
        return "Quality is usable from touch count or source strength."
    return "Quality is weak because structural evidence is limited."


def _valid_price_level(
    level: PriceLevel | None,
    *,
    expected_side: LevelSide,
    latest: float,
) -> bool:
    if level is None:
        return False
    if not _valid_number(level.price) or level.price <= 0:
        return False
    if not level.source.strip():
        return False
    if level.touch_count < 1:
        return False
    if level.strength <= 0 or level.strength > 100:
        return False
    if level.level_type != expected_side.value:
        return False
    if expected_side is LevelSide.SUPPORT and level.price > latest:
        return False
    if expected_side is LevelSide.RESISTANCE and level.price < latest:
        return False
    return True


def _derive_invalidation(
    setup: SetupClassification,
    primary: TimeframeAnalysis | None,
    support: LevelAnchor | None,
    resistance: LevelAnchor | None,
    patterns: tuple[PatternSignal, ...],
) -> InvalidationCondition:
    if setup.kind is SetupKind.NONE:
        if setup.status is SetupStatus.UNAVAILABLE:
            return _unavailable_invalidation(
                "Invalidation unavailable because technical setup "
                "classification is unavailable."
            )
        return _unavailable_invalidation(
            "Invalidation unavailable because no active setup thesis was established."
        )

    if primary is None:
        return _unavailable_invalidation(
            "Invalidation unavailable because no decision timeframe is available."
        )

    if setup.kind is SetupKind.RANGE:
        return _range_invalidation(primary, support, resistance)

    if setup.kind is SetupKind.BREAKOUT:
        if setup.status is SetupStatus.FAILED:
            return _failed_breakout_invalidation(primary, resistance, patterns)
        return _directional_invalidation(
            primary,
            resistance,
            relation="below",
            label="observed resistance",
            derivation="observed_resistance",
        )

    if setup.kind is SetupKind.BREAKDOWN:
        if setup.status is SetupStatus.FAILED:
            return _failed_breakdown_invalidation(primary, support, patterns)
        return _directional_invalidation(
            primary,
            support,
            relation="above",
            label="observed support",
            derivation="observed_support",
        )

    if setup.kind is SetupKind.RECLAIM:
        return _directional_invalidation(
            primary,
            support,
            relation="below",
            label="reclaimed support",
            derivation="observed_support",
        )

    if setup.kind is SetupKind.PULLBACK:
        return _directional_invalidation(
            primary,
            support,
            relation="below",
            label="observed support",
            derivation="observed_support",
        )

    return _unavailable_invalidation(
        "Invalidation unavailable for the supplied setup classification."
    )


def _directional_invalidation(
    primary: TimeframeAnalysis,
    anchor: LevelAnchor | None,
    *,
    relation: str,
    label: str,
    derivation: str,
) -> InvalidationCondition:
    if anchor is None:
        return _unavailable_invalidation(
            f"Invalidation unavailable because a valid {label} anchor is missing."
        )

    atr_value = _valid_atr(primary)
    limitations = list(_weak_anchor_limitations((anchor,)))
    if atr_value is None:
        limitations.append(_MISSING_ATR_LIMITATION)
        condition = (
            f"Setup invalid if a {primary.timeframe} close occurs {relation} "
            f"{label} {anchor.price:.2f}."
        )
    else:
        buffer = atr_value * INVALIDATION_ATR_MULTIPLE
        condition = (
            f"Setup invalid if a {primary.timeframe} close occurs {relation} "
            f"{label} {anchor.price:.2f} by at least 0.25 ATR "
            f"({buffer:.2f})."
        )

    return InvalidationCondition(
        anchor_price=anchor.price,
        condition=condition,
        timeframe=primary.timeframe,
        derivation=derivation,
        limitations=_dedupe_strings(tuple(limitations)),
    )


def _range_invalidation(
    primary: TimeframeAnalysis,
    support: LevelAnchor | None,
    resistance: LevelAnchor | None,
) -> InvalidationCondition:
    if support is None or resistance is None:
        return _unavailable_invalidation(
            "Range invalidation unavailable because both observed support and "
            "resistance anchors are required."
        )
    if resistance.price - support.price <= 0:
        return _unavailable_invalidation(
            "Range invalidation unavailable because observed range width must "
            "be greater than zero."
        )

    limitations = list(_weak_anchor_limitations((support, resistance)))
    atr_value = _valid_atr(primary)
    if atr_value is None:
        limitations.append(_MISSING_ATR_LIMITATION)
        condition = (
            f"Setup invalid if a {primary.timeframe} close occurs below observed "
            f"support {support.price:.2f} or above observed resistance "
            f"{resistance.price:.2f}."
        )
    else:
        buffer = atr_value * INVALIDATION_ATR_MULTIPLE
        condition = (
            f"Setup invalid if a {primary.timeframe} close occurs below observed "
            f"support {support.price:.2f} or above observed resistance "
            f"{resistance.price:.2f} by at least 0.25 ATR ({buffer:.2f})."
        )

    return InvalidationCondition(
        anchor_price=None,
        condition=condition,
        timeframe=primary.timeframe,
        derivation="observed_range_boundaries",
        limitations=_dedupe_strings(tuple(limitations)),
    )


def _failed_breakout_invalidation(
    primary: TimeframeAnalysis,
    resistance: LevelAnchor | None,
    patterns: tuple[PatternSignal, ...],
) -> InvalidationCondition:
    pattern_present = _has_pattern(patterns, "failed_breakout")
    if resistance is None:
        limitations = [
            "Exact failed resistance is unavailable; no numeric invalidation "
            "level is reported."
        ]
        if not pattern_present:
            limitations.append(
                "The supplied failed-breakout status is not supported by an "
                "existing failed_breakout pattern artifact."
            )
        return InvalidationCondition(
            anchor_price=None,
            condition=(
                "Setup already failed because price did not remain above the "
                "prior resistance structure."
            ),
            timeframe=primary.timeframe,
            derivation="failed_breakout_pattern",
            limitations=_dedupe_strings(tuple(limitations)),
        )

    limitations = list(_weak_anchor_limitations((resistance,)))
    if not pattern_present:
        limitations.append(
            "The supplied failed-breakout status is not supported by an "
            "existing failed_breakout pattern artifact."
        )
    return InvalidationCondition(
        anchor_price=resistance.price,
        condition=(
            "Setup already failed: the existing structure indicates price did "
            f"not remain above observed resistance {resistance.price:.2f}."
        ),
        timeframe=primary.timeframe,
        derivation="failed_breakout_pattern",
        limitations=_dedupe_strings(tuple(limitations)),
    )


def _failed_breakdown_invalidation(
    primary: TimeframeAnalysis,
    support: LevelAnchor | None,
    patterns: tuple[PatternSignal, ...],
) -> InvalidationCondition:
    pattern_present = _has_pattern(patterns, "failed_breakdown")
    if support is None:
        limitations = [
            "Exact failed support is unavailable; no numeric invalidation level "
            "is reported."
        ]
        if not pattern_present:
            limitations.append(
                "The supplied failed-breakdown status is not supported by an "
                "existing failed_breakdown pattern artifact."
            )
        return InvalidationCondition(
            anchor_price=None,
            condition=(
                "Setup already failed because price did not remain below the "
                "prior support structure."
            ),
            timeframe=primary.timeframe,
            derivation="failed_breakdown_pattern",
            limitations=_dedupe_strings(tuple(limitations)),
        )

    limitations = list(_weak_anchor_limitations((support,)))
    if not pattern_present:
        limitations.append(
            "The supplied failed-breakdown status is not supported by an "
            "existing failed_breakdown pattern artifact."
        )
    return InvalidationCondition(
        anchor_price=support.price,
        condition=(
            "Setup already failed: the existing structure indicates price did "
            f"not remain below observed support {support.price:.2f}."
        ),
        timeframe=primary.timeframe,
        derivation="failed_breakdown_pattern",
        limitations=_dedupe_strings(tuple(limitations)),
    )


def _generate_confirmation_needed(
    setup: SetupClassification,
    primary: TimeframeAnalysis | None,
    support: LevelAnchor | None,
    resistance: LevelAnchor | None,
    patterns: tuple[PatternSignal, ...],
) -> tuple[str, ...]:
    timeframe = primary.timeframe if primary is not None else "decision timeframe"

    if setup.kind is SetupKind.NONE:
        if setup.status is SetupStatus.UNAVAILABLE:
            return (
                "Confirmation requirements are unavailable because required "
                "technical artifacts are missing.",
            )
        return (
            "No setup-specific confirmation is available until a supported "
            "structure qualifies.",
        )

    if setup.kind is SetupKind.BREAKOUT:
        if setup.status is SetupStatus.FAILED:
            return _failed_breakout_confirmation(timeframe, resistance)
        if setup.status is SetupStatus.CONFIRMED:
            return (
                "No additional structural confirmation is identified for the "
                "confirmed breakout status.",
            )
        return _breakout_confirmation(primary, resistance)

    if setup.kind is SetupKind.BREAKDOWN:
        if setup.status is SetupStatus.FAILED:
            return _failed_breakdown_confirmation(timeframe, support)
        if setup.status is SetupStatus.CONFIRMED:
            return (
                "No additional structural confirmation is identified for the "
                "confirmed breakdown status.",
            )
        return _breakdown_confirmation(primary, support)

    if setup.kind is SetupKind.RECLAIM:
        if support is None:
            return (
                "A valid observed support anchor is required before reclaim "
                "confirmation can be defined.",
            )
        return (
            f"A subsequent {timeframe} close must remain above reclaimed "
            f"support {support.price:.2f}.",
            "Lower-timeframe structure must continue developing above the "
            "reclaimed support.",
            "No renewed failed_breakdown signal or close below reclaimed "
            "support should appear.",
        )

    if setup.kind is SetupKind.PULLBACK:
        if support is None:
            return (
                "A valid observed support anchor is required before pullback "
                "confirmation can be defined.",
            )
        bullish_pattern = _strongest_pattern(patterns, direction="bullish")
        if bullish_pattern is None:
            return (
                f"Price must continue respecting observed support "
                f"{support.price:.2f}.",
                "A bullish reversal pattern or lower-timeframe upward turn is "
                "still needed.",
            )
        return (
            f"A subsequent {timeframe} close must remain above observed support "
            f"{support.price:.2f} after the {bullish_pattern.name} pattern.",
            "Lower-timeframe trend must stop weakening.",
        )

    if setup.kind is SetupKind.RANGE:
        if (
            support is None
            or resistance is None
            or resistance.price - support.price <= 0
        ):
            return (
                "Both distinct observed support and resistance anchors are "
                "required before range confirmation can be defined.",
            )
        return (
            f"Continued {timeframe} closes are needed between observed support "
            f"{support.price:.2f} and resistance {resistance.price:.2f}.",
            "Additional rejection of a range boundary is needed without a "
            "close outside the observed range.",
        )

    return (
        "Confirmation requirements are unavailable for the supplied setup.",
    )


def _breakout_confirmation(
    primary: TimeframeAnalysis | None,
    resistance: LevelAnchor | None,
) -> tuple[str, ...]:
    if primary is None or resistance is None:
        return (
            "A valid observed resistance anchor and decision timeframe are "
            "required before breakout confirmation can be defined.",
        )
    first = _confirmation_cross(
        primary,
        resistance,
        relation="above",
        label="observed resistance",
    )
    return (
        first,
        f"A subsequent {primary.timeframe} close must remain above resistance "
        f"{resistance.price:.2f}.",
        "No new failed_breakout structure signal should appear.",
    )


def _breakdown_confirmation(
    primary: TimeframeAnalysis | None,
    support: LevelAnchor | None,
) -> tuple[str, ...]:
    if primary is None or support is None:
        return (
            "A valid observed support anchor and decision timeframe are required "
            "before breakdown confirmation can be defined.",
        )
    first = _confirmation_cross(
        primary,
        support,
        relation="below",
        label="observed support",
    )
    return (
        first,
        f"A subsequent {primary.timeframe} close must remain below support "
        f"{support.price:.2f}.",
        "No new failed_breakdown structure signal should appear.",
    )


def _confirmation_cross(
    primary: TimeframeAnalysis,
    anchor: LevelAnchor,
    *,
    relation: str,
    label: str,
) -> str:
    atr_value = _valid_atr(primary)
    if atr_value is None:
        return (
            f"A {primary.timeframe} close is needed {relation} {label} "
            f"{anchor.price:.2f}."
        )
    buffer = atr_value * INVALIDATION_ATR_MULTIPLE
    return (
        f"A {primary.timeframe} close is needed {relation} {label} "
        f"{anchor.price:.2f} by at least 0.25 ATR ({buffer:.2f})."
    )


def _failed_breakout_confirmation(
    timeframe: str,
    resistance: LevelAnchor | None,
) -> tuple[str, ...]:
    if resistance is None:
        return (
            "The prior move above resistance failed to remain above it.",
            "Identification of the failed resistance level is needed before "
            "structural repair can be assessed.",
            f"A subsequent {timeframe} close would then need to remain above "
            "the repaired level.",
        )
    return (
        f"The prior move above resistance {resistance.price:.2f} failed to "
        "remain above it.",
        f"Structural repair requires a {timeframe} close back above observed "
        f"resistance {resistance.price:.2f}.",
        f"A subsequent {timeframe} close must remain above the repaired level.",
    )


def _failed_breakdown_confirmation(
    timeframe: str,
    support: LevelAnchor | None,
) -> tuple[str, ...]:
    if support is None:
        return (
            "The prior move below support failed to remain below it.",
            "Identification of the failed support level is needed before "
            "structural repair can be assessed.",
            f"A subsequent {timeframe} close would then need to remain below "
            "the repaired level.",
        )
    return (
        f"The prior move below support {support.price:.2f} failed to remain "
        "below it.",
        f"Structural repair requires a {timeframe} close back below observed "
        f"support {support.price:.2f}.",
        f"A subsequent {timeframe} close must remain below the repaired level.",
    )


def _select_primary_timeframe(
    technical: TechnicalAnalysis | None,
) -> TimeframeAnalysis | None:
    if technical is None:
        return None
    by_timeframe = {item.timeframe: item for item in technical.intraday}
    for timeframe in ("5m", "15m"):
        item = by_timeframe.get(timeframe)
        if (
            item is not None
            and item.candle_count >= MIN_INTRADAY_CANDLES
            and _valid_number(item.latest_close)
            and item.latest_close is not None
            and item.latest_close > 0
        ):
            return item
    return None


def _valid_atr(primary: TimeframeAnalysis) -> float | None:
    value = primary.indicators.atr_14
    if not _valid_number(value) or value is None or value <= 0:
        return None
    return value


def _collect_patterns(
    technical: TechnicalAnalysis | None,
) -> tuple[PatternSignal, ...]:
    if technical is None:
        return ()
    patterns = [
        pattern
        for timeframe in technical.higher_tf + technical.intraday
        for pattern in timeframe.patterns
    ]
    return tuple(
        sorted(
            patterns,
            key=lambda pattern: (
                _TIMEFRAME_PRIORITY.get(pattern.timeframe, 99),
                -pattern.strength,
                pattern.name,
                pattern.direction,
            ),
        )
    )


def _strongest_pattern(
    patterns: tuple[PatternSignal, ...],
    *,
    direction: str,
) -> PatternSignal | None:
    return next(
        (
            pattern
            for pattern in patterns
            if pattern.category == "reversal"
            and pattern.direction == direction
        ),
        None,
    )


def _has_pattern(
    patterns: tuple[PatternSignal, ...],
    name: str,
) -> bool:
    return any(pattern.name == name for pattern in patterns)


def _required_anchor_sides(
    setup: SetupClassification,
) -> tuple[LevelSide, ...]:
    if setup.kind is SetupKind.BREAKOUT:
        return (LevelSide.RESISTANCE,)
    if setup.kind in {
        SetupKind.BREAKDOWN,
        SetupKind.RECLAIM,
        SetupKind.PULLBACK,
    }:
        return (LevelSide.SUPPORT,)
    if setup.kind is SetupKind.RANGE:
        return (LevelSide.SUPPORT, LevelSide.RESISTANCE)
    return ()


def _weak_anchor_limitations(
    anchors: tuple[LevelAnchor, ...],
) -> tuple[str, ...]:
    if any(anchor.quality_band is LevelQualityBand.WEAK for anchor in anchors):
        return (_WEAK_INVALIDATION_LIMITATION,)
    return ()


def _unavailable_invalidation(reason: str) -> InvalidationCondition:
    return InvalidationCondition(
        anchor_price=None,
        condition=reason,
        timeframe="unavailable",
        derivation="unavailable",
        limitations=(reason,),
    )


def _dedupe_strings(values: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(value for value in values if value))


def _valid_number(value: float | None) -> bool:
    return value is not None and math.isfinite(value)
