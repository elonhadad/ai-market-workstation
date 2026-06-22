"""Deterministic confidence caps for MV-TIC context."""

from __future__ import annotations

import math

from ai_market_workstation.confidence import confidence_band
from ai_market_workstation.models import AnalysisResult, Freshness
from ai_market_workstation.trade_intel.models import (
    CatalystClassification,
    CatalystKind,
    ConfidenceCap,
    LevelQualityBand,
    SessionContext,
    SetupClassification,
    SetupKind,
    SetupStatus,
    SetupStructure,
    TradeIntelConfidence,
    VolumeConfirmation,
    VolumeState,
)

_CATALYST_SENSITIVE_SETUPS = {
    SetupKind.BREAKOUT,
    SetupKind.BREAKDOWN,
    SetupKind.RECLAIM,
}
_DIRECTIONAL_SETUPS = {
    SetupKind.BREAKOUT,
    SetupKind.BREAKDOWN,
    SetupKind.RECLAIM,
    SetupKind.PULLBACK,
}
_RECOGNIZED_CATALYST_CONTRADICTIONS = {
    "bearish_price_neutral_news",
}


def compute_trade_intel_confidence(
    analysis: AnalysisResult,
    setup: SetupClassification,
    structure: SetupStructure,
    volume: VolumeConfirmation,
    catalyst: CatalystClassification,
    session: SessionContext,
) -> TradeIntelConfidence:
    """Apply transparent MV-TIC caps without increasing base confidence."""

    base_score, base_valid = _base_score(analysis)
    caps: list[ConfidenceCap] = []

    if not base_valid:
        caps.append(ConfidenceCap(0, "Existing analysis confidence is unavailable or invalid."))

    if setup.status is SetupStatus.UNAVAILABLE:
        caps.append(ConfidenceCap(35, "Setup classification is unavailable."))

    if _required_anchor_missing(setup, structure):
        caps.append(
            ConfidenceCap(
                50,
                "A required observed setup anchor is unavailable.",
            )
        )

    if _weak_invalidation_anchor(setup, structure):
        caps.append(
            ConfidenceCap(
                60,
                "Invalidation relies on a weak observed level.",
            )
        )

    if volume.state is VolumeState.UNAVAILABLE:
        if (
            setup.kind in _DIRECTIONAL_SETUPS
            and setup.status is SetupStatus.PENDING_CONFIRMATION
        ):
            caps.append(
                ConfidenceCap(
                    60,
                    "Pending directional setup lacks reliable volume context.",
                )
            )
        elif setup.kind in _DIRECTIONAL_SETUPS:
            caps.append(
                ConfidenceCap(
                    70,
                    "Directional setup lacks reliable volume context.",
                )
            )
        elif setup.kind is SetupKind.RANGE:
            caps.append(
                ConfidenceCap(
                    80,
                    "Range context lacks reliable volume information.",
                )
            )

    if (
        catalyst.kind is CatalystKind.UNAVAILABLE
        and _catalyst_interpretation_required_or_attempted(analysis, setup)
    ):
        caps.append(
            ConfidenceCap(
                65,
                "Catalyst interpretation is required or already in use, but news is unavailable.",
            )
        )

    freshness, freshness_label, freshness_available = _setup_freshness(analysis)
    if freshness is Freshness.UNAVAILABLE or not freshness_available:
        caps.append(ConfidenceCap(30, f"{freshness_label} data is unavailable."))
    elif freshness is Freshness.HISTORICAL_ONLY:
        caps.append(
            ConfidenceCap(
                _freshness_cap(setup, directional=50, range_setup=55, no_clear=60),
                f"{freshness_label} context is historical-only for this setup type.",
            )
        )
    elif freshness is Freshness.STALE_CACHE:
        caps.append(
            ConfidenceCap(
                _freshness_cap(setup, directional=55, range_setup=65, no_clear=70),
                f"{freshness_label} context is stale for this setup type.",
            )
        )
    elif freshness is Freshness.DELAYED:
        caps.append(
            ConfidenceCap(
                _freshness_cap(setup, directional=70, range_setup=80, no_clear=85),
                f"{freshness_label} context is delayed for this setup type.",
            )
        )

    if _has_active_session_staleness(analysis):
        caps.append(
            ConfidenceCap(
                _freshness_cap(setup, directional=60, range_setup=70, no_clear=75),
                "Active-session candle context is stale or uncertain.",
            )
        )

    if session.abnormal_move is True and session.anchor_overlap is True:
        caps.append(
            ConfidenceCap(
                65,
                "Abnormal premarket movement overlaps the setup anchor.",
            )
        )

    if _recognized_catalyst_contradictions(analysis):
        caps.append(
            ConfidenceCap(
                65,
                "A recognized catalyst contradiction is present.",
            )
        )

    ordered_caps = _dedupe_caps(caps)
    final_score = base_score
    if ordered_caps:
        final_score = min(final_score, min(cap.maximum_score for cap in ordered_caps))
    final_score = max(0, min(100, final_score))

    limiting = min(ordered_caps, key=lambda cap: cap.maximum_score) if ordered_caps else None
    if limiting is None:
        reason = (
            f"MV-TIC confidence remains at the existing analysis confidence "
            f"of {base_score}% because no additional cap applies."
        )
    elif base_score <= limiting.maximum_score:
        reason = (
            f"MV-TIC confidence remains at the existing analysis confidence "
            f"of {base_score}%; additional caps do not reduce it further. "
            f"The tightest cap is {limiting.maximum_score}% because "
            f"{limiting.reason[0].lower() + limiting.reason[1:]}"
        )
    else:
        reason = (
            f"MV-TIC starts from existing analysis confidence {base_score}% and "
            f"is capped at {limiting.maximum_score}% because "
            f"{limiting.reason[0].lower() + limiting.reason[1:]}"
        )

    return TradeIntelConfidence(
        base_score=base_score,
        final_score=final_score,
        band=confidence_band(final_score),
        caps_applied=ordered_caps,
        reason=reason,
    )


def recognized_catalyst_contradictions(
    analysis: AnalysisResult,
) -> tuple[str, ...]:
    """Return only explicit contradiction kinds recognized by MV-TIC."""

    return _recognized_catalyst_contradictions(analysis)


def _base_score(analysis: AnalysisResult) -> tuple[int, bool]:
    value = analysis.confidence.final_score if analysis.confidence is not None else None
    if not isinstance(value, (int, float)) or not math.isfinite(value):
        return 0, False
    return max(0, min(100, int(value))), True


def _required_anchor_missing(
    setup: SetupClassification,
    structure: SetupStructure,
) -> bool:
    if setup.kind is SetupKind.BREAKOUT:
        return structure.resistance_anchor is None
    if setup.kind in {
        SetupKind.BREAKDOWN,
        SetupKind.RECLAIM,
        SetupKind.PULLBACK,
    }:
        return structure.support_anchor is None
    if setup.kind is SetupKind.RANGE:
        return (
            structure.support_anchor is None
            or structure.resistance_anchor is None
            or structure.resistance_anchor.price <= structure.support_anchor.price
        )
    return False


def _weak_invalidation_anchor(
    setup: SetupClassification,
    structure: SetupStructure,
) -> bool:
    anchors = []
    if setup.kind is SetupKind.BREAKOUT and structure.resistance_anchor is not None:
        anchors.append(structure.resistance_anchor)
    elif setup.kind in {
        SetupKind.BREAKDOWN,
        SetupKind.RECLAIM,
        SetupKind.PULLBACK,
    } and structure.support_anchor is not None:
        anchors.append(structure.support_anchor)
    elif setup.kind is SetupKind.RANGE:
        anchors.extend(
            anchor
            for anchor in (
                structure.support_anchor,
                structure.resistance_anchor,
            )
            if anchor is not None
        )
    return any(anchor.quality_band is LevelQualityBand.WEAK for anchor in anchors)


def _catalyst_interpretation_required_or_attempted(
    analysis: AnalysisResult,
    setup: SetupClassification,
) -> bool:
    if setup.kind in _CATALYST_SENSITIVE_SETUPS:
        return True
    if _recognized_catalyst_contradictions(analysis):
        return True
    primary = analysis.narrative_summary.primary if analysis.narrative_summary else None
    if primary is None:
        return False
    return bool(
        set(primary.evidence_types).intersection({"news", "earnings_events", "macro"})
    )


def _freshness_cap(
    setup: SetupClassification,
    *,
    directional: int,
    range_setup: int,
    no_clear: int,
) -> int:
    if setup.kind in _DIRECTIONAL_SETUPS:
        return directional
    if setup.kind is SetupKind.RANGE:
        return range_setup
    return no_clear


def _setup_freshness(
    analysis: AnalysisResult,
) -> tuple[Freshness, str, bool]:
    candles = analysis.data_status.candles
    if analysis.technical_analysis is not None and candles is not None:
        return candles.freshness, "Candle", candles.available
    price = analysis.data_status.price
    return price.freshness, "Price", price.available


def _has_active_session_staleness(analysis: AnalysisResult) -> bool:
    text = " ".join(analysis.data_status.limitations).lower()
    return "active-session data may be stale" in text or (
        "timestamp could not be parsed" in text
        and "active-session" in text
    )


def _recognized_catalyst_contradictions(
    analysis: AnalysisResult,
) -> tuple[str, ...]:
    return tuple(
        contradiction.kind
        for contradiction in analysis.contradictions
        if contradiction.kind in _RECOGNIZED_CATALYST_CONTRADICTIONS
    )


def _dedupe_caps(caps: list[ConfidenceCap]) -> tuple[ConfidenceCap, ...]:
    seen: set[tuple[int, str]] = set()
    ordered: list[ConfidenceCap] = []
    for cap in caps:
        key = (cap.maximum_score, cap.reason)
        if key in seen:
            continue
        seen.add(key)
        ordered.append(cap)
    return tuple(ordered)
