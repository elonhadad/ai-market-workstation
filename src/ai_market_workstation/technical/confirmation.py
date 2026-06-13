"""Confirmation quality scoring v1.

Simple penalties and boosts based on signal agreement/disagreement.
"""

from __future__ import annotations

from ai_market_workstation.technical.models import (
    ConfirmationQuality,
    PatternSignal,
    TimeframeAlignment,
)


def compute_confirmation(
    patterns: tuple[PatternSignal, ...],
    alignment: TimeframeAlignment,
    volume_available: bool,
) -> ConfirmationQuality:
    if not patterns:
        return ConfirmationQuality(
            score=50,
            signal_count=0,
            confirmed_count=0,
            penalties=(),
            boosts=(),
            explanation="No pattern signals detected; baseline confidence applies.",
        )

    score = 50
    penalties: list[str] = []
    boosts: list[str] = []
    confirmed = 0

    # Multi-timeframe agreement boost
    if alignment.status == "aligned":
        boosts.append("multi_tf_agreement:+8")
        score += 8

    # Higher-timeframe contradiction penalty
    if alignment.status == "contradictory":
        penalties.append("htf_contradiction:-15")
        score -= 15

    for pat in patterns:
        # Volume confirmation boost
        if pat.volume_confirmed:
            confirmed += 1

        # Single-candle pattern penalty
        if pat.candle_count == 1:
            penalties.append(f"single_candle_{pat.name}:-8")
            score -= 8

        # Low-volume reversal penalty
        if pat.category == "reversal" and not pat.volume_confirmed:
            penalties.append(f"low_vol_reversal_{pat.name}:-12")
            score -= 12

    # Volume-confirmed signals boost
    if confirmed > 0:
        vol_boost = min(10, confirmed * 5)
        boosts.append(f"volume_confirmed_signals:+{vol_boost}")
        score += vol_boost

    # No volume data at all
    if not volume_available:
        penalties.append("no_volume_data:-6")
        score -= 6

    # Multiple agreeing signals boost
    directions = [p.direction for p in patterns if p.direction != "neutral"]
    if len(directions) >= 2:
        bullish = sum(1 for d in directions if d == "bullish")
        bearish = sum(1 for d in directions if d == "bearish")
        if bullish >= 2 and bearish == 0:
            boosts.append("multiple_bullish_signals:+6")
            score += 6
        elif bearish >= 2 and bullish == 0:
            boosts.append("multiple_bearish_signals:+6")
            score += 6
        elif bullish > 0 and bearish > 0:
            penalties.append("conflicting_pattern_directions:-8")
            score -= 8

    score = max(0, min(100, score))

    explanation = _build_explanation(score, patterns, alignment)

    return ConfirmationQuality(
        score=score,
        signal_count=len(patterns),
        confirmed_count=confirmed,
        penalties=tuple(penalties),
        boosts=tuple(boosts),
        explanation=explanation,
    )


def _build_explanation(
    score: int,
    patterns: tuple[PatternSignal, ...],
    alignment: TimeframeAlignment,
) -> str:
    parts: list[str] = []
    if score >= 70:
        parts.append("Strong technical confirmation")
    elif score >= 50:
        parts.append("Moderate technical confirmation")
    else:
        parts.append("Weak technical confirmation")

    if alignment.status == "contradictory":
        parts.append("with higher-timeframe contradiction")
    elif alignment.status == "aligned":
        parts.append("with timeframe alignment")

    vol_confirmed = sum(1 for p in patterns if p.volume_confirmed)
    if vol_confirmed:
        parts.append(f"({vol_confirmed}/{len(patterns)} volume-confirmed)")
    else:
        parts.append("(no volume confirmation)")

    return " ".join(parts) + "."
