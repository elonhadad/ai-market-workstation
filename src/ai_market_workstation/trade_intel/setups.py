"""Pure MV-TIC setup classification from existing technical artifacts."""

from __future__ import annotations

import math

from ai_market_workstation.technical.models import (
    PatternSignal,
    PriceLevel,
    TechnicalAnalysis,
    TimeframeAnalysis,
)
from ai_market_workstation.trade_intel.models import (
    SetupClassification,
    SetupDirection,
    SetupKind,
    SetupStatus,
)

MIN_INTRADAY_CANDLES = 3
ANCHOR_PROXIMITY_ATR_MULTIPLE = 0.5
ANCHOR_PROXIMITY_PRICE_PCT = 0.5
RANGE_MIN_TOUCHES = 3
RANGE_MIN_ATR_WIDTH = 1.5
RANGE_MIN_PRICE_WIDTH_PCT = 1.0
STRONG_CONTRARY_PATTERN = 60

_VALID_TRENDS = {"up", "down", "sideways"}
_VALID_VOLATILITY_STATES = {"expanding", "contracting", "neutral"}
_TIMEFRAME_PRIORITY = {
    "5m": 0,
    "15m": 1,
    "1H": 2,
    "daily": 3,
}
_BREAK_CONFIRMATION_LIMITATION = (
    "Break confirmation is outside MV-TIC Phase 2 because prior cross-and-hold "
    "history is not preserved in TechnicalAnalysis."
)
_SIDEWAYS_HIGHER_TIMEFRAME_LIMITATION = (
    "Higher timeframe trend is sideways; directional conviction reduced."
)


def classify_setup(technical: TechnicalAnalysis | None) -> SetupClassification:
    """Classify one MV-TIC setup without fetching or recomputing market data."""

    if technical is None:
        return _unavailable_setup("TechnicalAnalysis is unavailable.")

    primary = _select_primary_intraday(technical)
    if primary is None:
        return _unavailable_setup(
            "No usable 5m or 15m technical timeframe is available."
        )

    latest = primary.latest_close
    if not _valid_number(latest) or latest <= 0:
        return _unavailable_setup(
            f"{primary.timeframe} latest close is unavailable or invalid."
        )

    if not _has_any_usable_trend(technical):
        return _unavailable_setup(
            "Trend information is unavailable across all analyzed timeframes."
        )

    patterns = _collect_patterns(technical)
    failed_breakouts = _patterns_named(patterns, "failed_breakout")
    failed_breakdowns = _patterns_named(patterns, "failed_breakdown")
    base_evidence = _base_evidence(technical, primary)

    if failed_breakouts and failed_breakdowns:
        evidence = base_evidence + tuple(
            _pattern_evidence(pattern)
            for pattern in (failed_breakouts[0], failed_breakdowns[0])
        )
        return _no_clear_setup(
            evidence,
            (
                "Conflicting failed-breakout and failed-breakdown structure "
                "signals prevent a single setup classification.",
            ),
        )

    if failed_breakouts:
        pattern = failed_breakouts[0]
        return SetupClassification(
            kind=SetupKind.BREAKOUT,
            status=SetupStatus.FAILED,
            direction=SetupDirection.BEARISH,
            evidence=_dedupe_strings(
                base_evidence + (_pattern_evidence(pattern),)
            ),
            limitations=_dedupe_strings(
                _common_limitations(primary)
                + (
                    "The failed state comes from the existing structure pattern; "
                    "Phase 2 does not re-run pattern detection.",
                )
            ),
        )

    if failed_breakdowns:
        pattern = failed_breakdowns[0]
        return SetupClassification(
            kind=SetupKind.RECLAIM,
            status=SetupStatus.PENDING_CONFIRMATION,
            direction=SetupDirection.BULLISH,
            evidence=_dedupe_strings(
                base_evidence + (_pattern_evidence(pattern),)
            ),
            limitations=_dedupe_strings(
                _common_limitations(primary)
                + (
                    "Reclaim follow-through confirmation is outside MV-TIC Phase 2.",
                )
            ),
        )

    support, support_limitation = _select_valid_support(technical, latest)
    resistance, resistance_limitation = _select_valid_resistance(
        technical,
        latest,
    )
    atr_value = _valid_atr(primary)

    pullback = _classify_pullback(
        technical,
        primary,
        latest,
        support,
        atr_value,
        patterns,
        base_evidence,
    )
    if pullback is not None:
        return pullback

    breakout = _classify_breakout(
        technical,
        primary,
        latest,
        resistance,
        atr_value,
        patterns,
        base_evidence,
    )
    if breakout is not None:
        return breakout

    breakdown = _classify_breakdown(
        technical,
        primary,
        latest,
        support,
        atr_value,
        patterns,
        base_evidence,
    )
    if breakdown is not None:
        return breakdown

    range_setup = _classify_range(
        technical,
        primary,
        latest,
        support,
        resistance,
        atr_value,
        base_evidence,
    )
    if range_setup is not None:
        return range_setup

    limitations = list(_common_limitations(primary))
    if support_limitation:
        limitations.append(support_limitation)
    if resistance_limitation:
        limitations.append(resistance_limitation)
    if technical.alignment.status == "contradictory":
        limitations.append(
            technical.alignment.contradiction_description
            or "Higher and lower timeframe trends are contradictory."
        )
    if primary.trend not in _VALID_TRENDS:
        limitations.append(
            f"{primary.timeframe} trend is unavailable or unrecognized."
        )
    higher_trend = technical.alignment.higher_tf_trend
    lower_trend = technical.alignment.lower_tf_trend
    if higher_trend not in _VALID_TRENDS:
        limitations.append("Higher-timeframe trend is unavailable or unrecognized.")
    if lower_trend not in _VALID_TRENDS:
        limitations.append("Lower-timeframe trend is unavailable or unrecognized.")

    bullish_pattern = _strong_pattern(patterns, "bullish")
    bearish_pattern = _strong_pattern(patterns, "bearish")
    if bullish_pattern and bearish_pattern:
        limitations.append(
            "Strong bullish and bearish reversal evidence is conflicting."
        )
    elif bullish_pattern:
        limitations.append(
            f"Strong bullish reversal pattern {bullish_pattern.name} prevents "
            "a bearish setup classification."
        )
    elif bearish_pattern:
        limitations.append(
            f"Strong bearish reversal pattern {bearish_pattern.name} prevents "
            "a bullish setup classification."
        )

    if support is not None:
        near_support = _anchor_proximity(latest, support.price, atr_value)[0]
        if not near_support:
            limitations.append(
                "Latest close is not sufficiently close to the nearest support "
                "for a supported setup rule."
            )
    if resistance is not None:
        near_resistance = _anchor_proximity(
            latest,
            resistance.price,
            atr_value,
        )[0]
        if not near_resistance:
            limitations.append(
                "Latest close is not sufficiently close to the nearest "
                "resistance for a supported setup rule."
            )

    if (
        support is not None
        and resistance is not None
        and higher_trend == "sideways"
        and lower_trend == "sideways"
    ):
        if (
            support.touch_count < RANGE_MIN_TOUCHES
            or resistance.touch_count < RANGE_MIN_TOUCHES
        ):
            limitations.append(
                "Range classification requires at least three touches on both "
                "support and resistance."
            )
        elif primary.indicators.volatility_state == "expanding":
            limitations.append(
                "Expanding volatility prevents a stable range classification."
            )
        elif atr_value is not None:
            width = resistance.price - support.price
            minimum_width = max(
                RANGE_MIN_ATR_WIDTH * atr_value,
                latest * RANGE_MIN_PRICE_WIDTH_PCT / 100,
            )
            if width < minimum_width:
                limitations.append(
                    "Observed support/resistance width is too narrow for the "
                    "range rule."
                )
    if atr_value is None:
        limitations.append(
            "ATR is unavailable; only percentage-based anchor proximity can be assessed."
        )
    limitations.append(
        "No supported breakout, breakdown, reclaim, pullback, or range rule qualified."
    )
    return _no_clear_setup(base_evidence, tuple(limitations))


def _classify_pullback(
    technical: TechnicalAnalysis,
    primary: TimeframeAnalysis,
    latest: float,
    support: PriceLevel | None,
    atr_value: float | None,
    patterns: tuple[PatternSignal, ...],
    base_evidence: tuple[str, ...],
) -> SetupClassification | None:
    higher = technical.alignment.higher_tf_trend
    lower = technical.alignment.lower_tf_trend
    if higher != "up" or lower not in {"down", "sideways"}:
        return None
    if support is None or _strong_pattern(patterns, "bearish") is not None:
        return None
    if technical.alignment.status == "contradictory" and not (
        higher == "up" and lower == "down"
    ):
        return None

    proximity = _anchor_proximity(latest, support.price, atr_value)
    if not proximity[0]:
        return None

    limitations = list(_common_limitations(primary))
    limitations.extend(proximity[2])
    if technical.alignment.status == "contradictory":
        limitations.append(
            "Intraday trend is down against the higher-timeframe uptrend; "
            "the pullback remains developing."
        )

    return SetupClassification(
        kind=SetupKind.PULLBACK,
        status=SetupStatus.DEVELOPING,
        direction=SetupDirection.BULLISH,
        evidence=_dedupe_strings(
            base_evidence
            + (
                _anchor_evidence(latest, support, proximity[1]),
                "Higher-timeframe uptrend remains present while the lower "
                f"timeframe trend is {lower}.",
            )
        ),
        limitations=_dedupe_strings(tuple(limitations)),
    )


def _classify_breakout(
    technical: TechnicalAnalysis,
    primary: TimeframeAnalysis,
    latest: float,
    resistance: PriceLevel | None,
    atr_value: float | None,
    patterns: tuple[PatternSignal, ...],
    base_evidence: tuple[str, ...],
) -> SetupClassification | None:
    higher = technical.alignment.higher_tf_trend
    lower = technical.alignment.lower_tf_trend
    if higher not in {"up", "sideways"} or lower != "up":
        return None
    if technical.alignment.status == "contradictory":
        return None
    if resistance is None or _strong_pattern(patterns, "bearish") is not None:
        return None

    proximity = _anchor_proximity(latest, resistance.price, atr_value)
    if not proximity[0]:
        return None

    limitations = list(_common_limitations(primary))
    limitations.extend(proximity[2])
    limitations.append(_BREAK_CONFIRMATION_LIMITATION)
    if higher == "sideways":
        limitations.append(_SIDEWAYS_HIGHER_TIMEFRAME_LIMITATION)

    return SetupClassification(
        kind=SetupKind.BREAKOUT,
        status=SetupStatus.PENDING_CONFIRMATION,
        direction=SetupDirection.BULLISH,
        evidence=_dedupe_strings(
            base_evidence
            + (
                _anchor_evidence(latest, resistance, proximity[1]),
                "Lower-timeframe trend is up into resistance.",
            )
        ),
        limitations=_dedupe_strings(tuple(limitations)),
    )


def _classify_breakdown(
    technical: TechnicalAnalysis,
    primary: TimeframeAnalysis,
    latest: float,
    support: PriceLevel | None,
    atr_value: float | None,
    patterns: tuple[PatternSignal, ...],
    base_evidence: tuple[str, ...],
) -> SetupClassification | None:
    higher = technical.alignment.higher_tf_trend
    lower = technical.alignment.lower_tf_trend
    if higher not in {"down", "sideways"} or lower != "down":
        return None
    if technical.alignment.status == "contradictory":
        return None
    if support is None or _strong_pattern(patterns, "bullish") is not None:
        return None

    proximity = _anchor_proximity(latest, support.price, atr_value)
    if not proximity[0]:
        return None

    limitations = list(_common_limitations(primary))
    limitations.extend(proximity[2])
    limitations.append(_BREAK_CONFIRMATION_LIMITATION)
    if higher == "sideways":
        limitations.append(_SIDEWAYS_HIGHER_TIMEFRAME_LIMITATION)

    return SetupClassification(
        kind=SetupKind.BREAKDOWN,
        status=SetupStatus.PENDING_CONFIRMATION,
        direction=SetupDirection.BEARISH,
        evidence=_dedupe_strings(
            base_evidence
            + (
                _anchor_evidence(latest, support, proximity[1]),
                "Lower-timeframe trend is down into support.",
            )
        ),
        limitations=_dedupe_strings(tuple(limitations)),
    )


def _classify_range(
    technical: TechnicalAnalysis,
    primary: TimeframeAnalysis,
    latest: float,
    support: PriceLevel | None,
    resistance: PriceLevel | None,
    atr_value: float | None,
    base_evidence: tuple[str, ...],
) -> SetupClassification | None:
    if support is None or resistance is None or atr_value is None:
        return None
    if not support.price <= latest <= resistance.price:
        return None
    if (
        support.touch_count < RANGE_MIN_TOUCHES
        or resistance.touch_count < RANGE_MIN_TOUCHES
    ):
        return None
    if (
        technical.alignment.higher_tf_trend != "sideways"
        or technical.alignment.lower_tf_trend != "sideways"
    ):
        return None
    if primary.indicators.volatility_state not in {"neutral", "contracting"}:
        return None

    width = resistance.price - support.price
    minimum_width = max(
        RANGE_MIN_ATR_WIDTH * atr_value,
        latest * RANGE_MIN_PRICE_WIDTH_PCT / 100,
    )
    if width < minimum_width:
        return None

    width_pct = width / latest * 100
    return SetupClassification(
        kind=SetupKind.RANGE,
        status=SetupStatus.DEVELOPING,
        direction=SetupDirection.NEUTRAL,
        evidence=_dedupe_strings(
            base_evidence
            + (
                _level_evidence(support),
                _level_evidence(resistance),
                f"Observed range width is {width_pct:.2f}% with "
                f"{primary.indicators.volatility_state} volatility.",
            )
        ),
        limitations=_dedupe_strings(_common_limitations(primary)),
    )


def _select_primary_intraday(
    technical: TechnicalAnalysis,
) -> TimeframeAnalysis | None:
    by_timeframe = {item.timeframe: item for item in technical.intraday}
    for timeframe in ("5m", "15m"):
        item = by_timeframe.get(timeframe)
        if (
            item is not None
            and item.candle_count >= MIN_INTRADAY_CANDLES
            and _valid_number(item.latest_close)
            and item.latest_close > 0
        ):
            return item
    return None


def _has_any_usable_trend(technical: TechnicalAnalysis) -> bool:
    return any(
        item.trend in _VALID_TRENDS
        for item in technical.higher_tf + technical.intraday
        if item.candle_count >= MIN_INTRADAY_CANDLES
    )


def _collect_patterns(
    technical: TechnicalAnalysis,
) -> tuple[PatternSignal, ...]:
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


def _patterns_named(
    patterns: tuple[PatternSignal, ...],
    name: str,
) -> tuple[PatternSignal, ...]:
    return tuple(pattern for pattern in patterns if pattern.name == name)


def _strong_pattern(
    patterns: tuple[PatternSignal, ...],
    direction: str,
) -> PatternSignal | None:
    return next(
        (
            pattern
            for pattern in patterns
            if pattern.category == "reversal"
            and pattern.direction == direction
            and pattern.strength >= STRONG_CONTRARY_PATTERN
        ),
        None,
    )


def _select_valid_support(
    technical: TechnicalAnalysis,
    latest: float,
) -> tuple[PriceLevel | None, str | None]:
    support = technical.levels.nearest_support
    if support is None:
        return None, "No usable support anchor is available."
    if (
        not _valid_level(support)
        or support.level_type != "support"
        or support.price > latest
    ):
        return None, "Nearest support anchor is invalid for the latest close."
    return support, None


def _select_valid_resistance(
    technical: TechnicalAnalysis,
    latest: float,
) -> tuple[PriceLevel | None, str | None]:
    resistance = technical.levels.nearest_resistance
    if resistance is None:
        return None, "No usable resistance anchor is available."
    if (
        not _valid_level(resistance)
        or resistance.level_type != "resistance"
        or resistance.price < latest
    ):
        return None, "Nearest resistance anchor is invalid for the latest close."
    return resistance, None


def _valid_level(level: PriceLevel) -> bool:
    return (
        _valid_number(level.price)
        and level.price > 0
        and level.touch_count >= 1
        and level.strength > 0
        and bool(level.source)
    )


def _valid_atr(primary: TimeframeAnalysis) -> float | None:
    value = primary.indicators.atr_14
    if not _valid_number(value) or value <= 0:
        return None
    return value


def _anchor_proximity(
    latest: float,
    anchor: float,
    atr_value: float | None,
) -> tuple[bool, float, tuple[str, ...]]:
    distance = abs(latest - anchor)
    price_threshold = latest * ANCHOR_PROXIMITY_PRICE_PCT / 100
    limitations: tuple[str, ...] = ()
    if atr_value is None:
        threshold = price_threshold
        limitations = (
            "ATR is unavailable; percentage-only anchor proximity was used.",
        )
    else:
        threshold = max(
            atr_value * ANCHOR_PROXIMITY_ATR_MULTIPLE,
            price_threshold,
        )
    return distance <= threshold, distance / latest * 100, limitations


def _base_evidence(
    technical: TechnicalAnalysis,
    primary: TimeframeAnalysis,
) -> tuple[str, ...]:
    return (
        f"{primary.timeframe} trend is {primary.trend}.",
        "Higher-timeframe trend is "
        f"{technical.alignment.higher_tf_trend}; lower-timeframe trend is "
        f"{technical.alignment.lower_tf_trend}; alignment is "
        f"{technical.alignment.status}.",
    )


def _anchor_evidence(
    latest: float,
    level: PriceLevel,
    distance_pct: float,
) -> str:
    if level.price > latest:
        relation = "below"
    elif level.price < latest:
        relation = "above"
    else:
        relation = "at"
    return (
        f"Latest close is {distance_pct:.2f}% {relation} {level.level_type} "
        f"{level.price:.2f} from {level.source} "
        f"({level.touch_count} touches; strength {level.strength})."
    )


def _level_evidence(level: PriceLevel) -> str:
    return (
        f"{level.level_type.title()} {level.price:.2f} comes from "
        f"{level.source} with {level.touch_count} touches and strength "
        f"{level.strength}."
    )


def _pattern_evidence(pattern: PatternSignal) -> str:
    return (
        f"Existing {pattern.name} structure signal is present on "
        f"{pattern.timeframe} with strength {pattern.strength}."
    )


def _common_limitations(
    primary: TimeframeAnalysis,
) -> tuple[str, ...]:
    limitations: list[str] = []
    if primary.indicators.relative_volume is None:
        limitations.append(
            "Relative volume is unavailable and was not used for classification."
        )
    if primary.indicators.volatility_state not in _VALID_VOLATILITY_STATES:
        limitations.append(
            f"{primary.timeframe} volatility state is unavailable or unrecognized."
        )
    return tuple(limitations)


def _unavailable_setup(reason: str) -> SetupClassification:
    return SetupClassification(
        kind=SetupKind.NONE,
        status=SetupStatus.UNAVAILABLE,
        direction=SetupDirection.UNAVAILABLE,
        evidence=(),
        limitations=(reason,),
    )


def _no_clear_setup(
    evidence: tuple[str, ...],
    limitations: tuple[str, ...],
) -> SetupClassification:
    return SetupClassification(
        kind=SetupKind.NONE,
        status=SetupStatus.NO_CLEAR_SETUP,
        direction=SetupDirection.NEUTRAL,
        evidence=_dedupe_strings(evidence),
        limitations=_dedupe_strings(limitations),
    )


def _dedupe_strings(values: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(value for value in values if value))


def _valid_number(value: float | None) -> bool:
    return value is not None and math.isfinite(value)
