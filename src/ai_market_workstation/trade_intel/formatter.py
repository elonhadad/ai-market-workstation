"""Compact internal formatter for minimum viable Trade Intelligence."""

from __future__ import annotations

import re

from ai_market_workstation.safety import (
    assert_safe_response,
    validate_trade_intel_text,
)
from ai_market_workstation.models import Freshness
from ai_market_workstation.trade_intel.models import (
    CatalystKind,
    LevelAnchor,
    SetupKind,
    SetupStatus,
    TradeIntelQuestionFocus,
    TradeIntelResult,
    VolumeState,
)


def format_trade_intel(result: TradeIntelResult) -> str:
    """Render a compact advisory report from an already-assembled result."""

    sections = {
        "Setup": _format_setup(result),
        "Evidence": _format_evidence(result),
        "Confirmation needed": _format_items(
            result.confirmation_needed,
            empty="No setup-specific confirmation is available.",
        ),
        "Invalidation": _format_invalidation(result),
        "Volume": _format_volume(result),
        "Catalyst": _format_catalyst(result),
        "Session context": _format_session(result),
        "Confidence": _format_confidence(result),
        "Limitations": _format_items(
            result.limitations,
            empty="No additional MV-TIC limitations were reported.",
        ),
        "Advisory note": result.advisory_note,
    }
    rendered = "\n".join(
        f"{title}\n{body}\n"
        for title, body in sections.items()
    ).rstrip()
    assert_safe_response(sections)
    validate_trade_intel_text(rendered)
    return rendered


def format_trade_intel_answer(
    result: TradeIntelResult,
    focus: TradeIntelQuestionFocus,
) -> str:
    """Render a focused MV-TIC answer without recomputing engine results."""

    sections = {
        "Answer": _format_focused_answer(result, focus),
        "Evidence": _format_focused_evidence(result, focus),
        "Confidence and limitations": _format_focused_confidence(result),
        "Advisory note": result.advisory_note,
    }
    rendered = "\n".join(
        f"{title}\n{body}\n"
        for title, body in sections.items()
    ).rstrip()
    assert_safe_response(sections)
    validate_trade_intel_text(rendered)
    return rendered


def _format_setup(result: TradeIntelResult) -> str:
    setup = result.setup
    if setup.status is SetupStatus.NO_CLEAR_SETUP:
        answer = (
            f"{result.symbol}: NO_CLEAR_SETUP — no supported breakout, breakdown, "
            "reclaim, pullback, or range setup currently qualifies."
        )
    elif setup.status is SetupStatus.UNAVAILABLE:
        reason = setup.limitations[0] if setup.limitations else (
            "required technical setup data is missing."
        )
        answer = f"{result.symbol}: Setup unavailable — {_sentence(reason)}"
    else:
        answer = (
            f"{result.symbol}: {_label(setup.kind.value)} — "
            f"{_label(setup.status.value).lower()} "
            f"({_label(setup.direction.value).lower()})."
        )

    data_context = _setup_data_context(result)
    if data_context:
        answer += f" Data context: {data_context}."
    return answer


def _format_focused_answer(
    result: TradeIntelResult,
    focus: TradeIntelQuestionFocus,
) -> str:
    if focus is TradeIntelQuestionFocus.INVALIDATION:
        return _format_focused_invalidation_answer(result)
    if focus is TradeIntelQuestionFocus.CONFIRMATION:
        return _format_focused_confirmation_answer(result)
    return _format_focused_setup_answer(result)


def _format_focused_setup_answer(result: TradeIntelResult) -> str:
    setup = result.setup
    requested_kind = _requested_setup_kind(result.request.question)
    if setup.status is SetupStatus.UNAVAILABLE:
        reason = setup.limitations[0] if setup.limitations else (
            "required technical setup data is missing."
        )
        return f"{result.symbol}: Setup validation is unavailable — {_sentence(reason)}"

    if setup.status is SetupStatus.NO_CLEAR_SETUP:
        if requested_kind is not None:
            return (
                f"{result.symbol} does not have a supported "
                f"{requested_kind.value} setup. No clear setup currently qualifies."
            )
        return (
            f"{result.symbol} has no clear supported breakout, breakdown, reclaim, "
            "pullback, or range setup."
        )

    if requested_kind is not None and setup.kind is not requested_kind:
        return (
            f"{result.symbol} does not have a supported {requested_kind.value} setup. "
            f"MV-TIC classifies the current structure as {_article(setup.kind.value)} "
            f"{setup.kind.value} setup with status "
            f"{setup.status.value.replace('_', ' ')}."
        )

    kind = setup.kind.value
    direction = setup.direction.value
    if setup.status is SetupStatus.CONFIRMED:
        return f"{result.symbol} has a confirmed {kind} setup ({direction})."
    if setup.status is SetupStatus.PENDING_CONFIRMATION:
        return (
            f"{result.symbol} does not have a confirmed {kind} setup. "
            f"MV-TIC classifies it as a {direction} {kind} pending confirmation."
        )
    if setup.status is SetupStatus.FAILED:
        return (
            f"{result.symbol}'s {kind} setup has failed under the current "
            "observed structure."
        )
    return (
        f"{result.symbol} has a developing {direction} {kind} setup; "
        "confirmation is not complete."
    )


def _format_focused_invalidation_answer(result: TradeIntelResult) -> str:
    invalidation = result.invalidation
    if invalidation.derivation == "unavailable":
        return f"{result.symbol}: {_sentence(invalidation.condition)}"
    return f"{result.symbol} setup invalidation: {_sentence(invalidation.condition)}"


def _format_focused_confirmation_answer(result: TradeIntelResult) -> str:
    setup = result.setup
    if setup.status is SetupStatus.UNAVAILABLE:
        return (
            f"{result.symbol}: Confirmation requirements are unavailable because "
            "the setup classification is unavailable."
        )
    if setup.status is SetupStatus.NO_CLEAR_SETUP:
        return (
            f"{result.symbol} has no setup-specific confirmation requirement "
            "until a supported structure qualifies."
        )
    if setup.status is SetupStatus.CONFIRMED:
        return (
            f"{result.symbol}'s {setup.kind.value} setup is classified as confirmed; "
            "MV-TIC identifies no additional structural confirmation."
        )
    return (
        f"{result.symbol}'s {setup.kind.value} setup still needs the listed "
        "structural confirmation."
    )


def _format_focused_evidence(
    result: TradeIntelResult,
    focus: TradeIntelQuestionFocus,
) -> str:
    if focus is TradeIntelQuestionFocus.INVALIDATION:
        items = [
            (
                f"Setup classification: {result.setup.kind.value}; status "
                f"{result.setup.status.value}; direction {result.setup.direction.value}."
            ),
            f"Decision timeframe: {result.invalidation.timeframe}.",
            f"Invalidation derivation: {result.invalidation.derivation}.",
        ]
        if result.invalidation.anchor_price is not None:
            items.append(
                f"Observed invalidation anchor: {result.invalidation.anchor_price:.2f}."
            )
        elif result.invalidation.derivation == "observed_range_boundaries":
            items.append("Invalidation uses both observed range boundaries.")
        return _format_items(tuple(items), empty="Invalidation evidence is unavailable.")

    if focus is TradeIntelQuestionFocus.CONFIRMATION:
        items = list(result.confirmation_needed)
        items.append(
            f"Setup classification: {result.setup.kind.value}; status "
            f"{result.setup.status.value}; direction {result.setup.direction.value}."
        )
        items.append(_volume_evidence_line(result))
        return _format_items(
            tuple(items),
            empty="No setup-specific confirmation evidence is available.",
        )

    evidence = list(result.setup.evidence)
    if result.support_anchor is not None:
        evidence.append(_anchor_summary(result.support_anchor))
    if result.resistance_anchor is not None:
        evidence.append(_anchor_summary(result.resistance_anchor))
    evidence.append(_volume_evidence_line(result))
    return _format_items(
        tuple(dict.fromkeys(evidence)),
        empty="No qualifying setup evidence is available.",
    )


def _format_focused_confidence(result: TradeIntelResult) -> str:
    lines = [
        f"MV-TIC confidence: {result.confidence.final_score}% — "
        f"{result.confidence.band}.",
        f"Base analysis confidence: {result.confidence.base_score}%.",
    ]
    if result.analysis_confidence_caps:
        lines.append(
            "Analysis confidence caps: "
            + "; ".join(result.analysis_confidence_caps)
            + "."
        )
    if result.confidence.caps_applied:
        lines.append("MV-TIC confidence caps:")
        lines.extend(
            f"- {cap.maximum_score}% maximum — {_sentence(cap.reason)}"
            for cap in result.confidence.caps_applied
        )
    if result.limitations:
        lines.append("Limitations:")
        lines.extend(
            f"- {_sentence(limitation)}"
            for limitation in result.limitations
        )
    else:
        lines.append("Limitations: none reported.")
    return "\n".join(lines)


def _format_evidence(result: TradeIntelResult) -> str:
    evidence = list(result.setup.evidence)
    if result.support_anchor is not None:
        evidence.append(_anchor_summary(result.support_anchor))
    if result.resistance_anchor is not None:
        evidence.append(_anchor_summary(result.resistance_anchor))
    return _format_items(
        tuple(dict.fromkeys(evidence)),
        empty="No qualifying setup evidence is available.",
    )


def _format_invalidation(result: TradeIntelResult) -> str:
    invalidation = result.invalidation
    lines = [invalidation.condition]
    if invalidation.anchor_price is not None:
        lines.append(f"Observed anchor: {invalidation.anchor_price:.2f}.")
    elif invalidation.derivation == "observed_range_boundaries":
        lines.append("Observed anchors: support and resistance range boundaries.")
    lines.append(f"Timeframe: {_label(invalidation.timeframe).lower()}.")
    lines.append(f"Derivation: {_label(invalidation.derivation).lower()}.")
    return "\n".join(lines)


def _format_volume(result: TradeIntelResult) -> str:
    volume = result.volume_confirmation
    if volume.state is VolumeState.UNAVAILABLE:
        reason = volume.limitations[0] if volume.limitations else (
            "relative-volume context is unavailable."
        )
        return f"Unavailable — {_sentence(reason)}"

    relative = (
        f"{volume.relative_volume:.2f}x"
        if volume.relative_volume is not None
        else "unavailable"
    )
    aligned = _optional_bool(volume.direction_aligned)
    return (
        f"{_label(volume.state.value)}. Relative volume: {relative}; "
        f"comparison threshold: {volume.relative_volume_required:.2f}x; "
        f"directional alignment: {aligned}."
    )


def _format_catalyst(result: TradeIntelResult) -> str:
    catalyst = result.catalyst
    if catalyst.kind is CatalystKind.UNAVAILABLE:
        reason = catalyst.limitations[0] if catalyst.limitations else (
            "catalyst context is unavailable."
        )
        return f"Unavailable — {_sentence(reason)}"

    age = (
        f"{catalyst.latest_age_hours:.1f} hours"
        if catalyst.latest_age_hours is not None
        else "unavailable"
    )
    summary = f"{_label(catalyst.kind.value)}. Latest relevant item age: {age}."
    if catalyst.evidence:
        summary += "\n" + _format_items(catalyst.evidence, empty="")
    return summary


def _format_session(result: TradeIntelResult) -> str:
    session = result.session_context
    if (
        session.premarket_detected is None
        and session.after_hours_detected is None
    ):
        return (
            "Extended-hours context unavailable. "
            f"Price-timestamp session: {_label(session.current_session).lower()}."
        )

    premarket_change = (
        f"{session.premarket_change_pct:+.2f}%"
        if session.premarket_change_pct is not None
        else "unavailable"
    )
    parts = [
        f"Price-timestamp session: {_label(session.current_session).lower()}",
        f"premarket detected: {_optional_bool(session.premarket_detected)}",
        f"after-hours detected: {_optional_bool(session.after_hours_detected)}",
        f"premarket change: {premarket_change}",
        f"abnormal move: {_optional_bool(session.abnormal_move)}",
        f"setup-anchor overlap: {_optional_bool(session.anchor_overlap)}",
        f"overnight support: {_optional_price(session.overnight_support)}",
        f"overnight resistance: {_optional_price(session.overnight_resistance)}",
    ]
    return "; ".join(parts) + "."


def _format_confidence(result: TradeIntelResult) -> str:
    confidence = result.confidence
    lines = [
        f"MV-TIC confidence: {confidence.final_score}% — {confidence.band}.",
        f"Base analysis confidence: {confidence.base_score}%.",
    ]
    if result.analysis_confidence_caps:
        lines.append(
            "Analysis confidence caps: "
            + "; ".join(result.analysis_confidence_caps)
            + "."
        )
    else:
        lines.append("Analysis confidence caps: none reported.")

    if confidence.caps_applied:
        lines.append("MV-TIC confidence caps:")
        lines.extend(
            f"- {cap.maximum_score}% maximum — {_sentence(cap.reason)}"
            for cap in confidence.caps_applied
        )
    else:
        lines.append("MV-TIC confidence caps: none applied.")
    if confidence.reason:
        lines.append(f"Reason: {_sentence(confidence.reason)}")
    return "\n".join(lines)


def _anchor_summary(anchor: LevelAnchor) -> str:
    return (
        f"Observed {anchor.side.value}: {anchor.price:.2f}; source "
        f"{anchor.source}; {anchor.touch_count} touches; "
        f"{anchor.quality_band.value} quality."
    )


def _volume_evidence_line(result: TradeIntelResult) -> str:
    volume = result.volume_confirmation
    relative = (
        f"{volume.relative_volume:.2f}x"
        if volume.relative_volume is not None
        else "unavailable"
    )
    return (
        f"Volume state: {volume.state.value}; relative volume {relative}; "
        f"reliable {str(volume.reliable).lower()}."
    )


def _requested_setup_kind(question: str) -> SetupKind | None:
    lowered = question.lower()
    for kind in (
        SetupKind.BREAKOUT,
        SetupKind.BREAKDOWN,
        SetupKind.RECLAIM,
        SetupKind.PULLBACK,
        SetupKind.RANGE,
    ):
        if re.search(rf"\b{re.escape(kind.value)}\b", lowered):
            return kind
    return None


def _article(value: str) -> str:
    return "an" if value[:1].lower() in {"a", "e", "i", "o", "u"} else "a"


def _format_items(items: tuple[str, ...], *, empty: str) -> str:
    cleaned = tuple(dict.fromkeys(item.strip() for item in items if item.strip()))
    if not cleaned:
        return empty
    return "\n".join(f"- {_sentence(item)}" for item in cleaned)


def _sentence(value: str) -> str:
    cleaned = value.strip()
    if not cleaned or cleaned.endswith((".", "!", "?")):
        return cleaned
    return cleaned + "."


def _label(value: str) -> str:
    return value.replace("_", " ").strip().capitalize()


def _optional_bool(value: bool | None) -> str:
    if value is None:
        return "unavailable"
    return "yes" if value else "no"


def _optional_price(value: float | None) -> str:
    return "unavailable" if value is None else f"{value:.2f}"


def _setup_data_context(result: TradeIntelResult) -> str:
    labels: list[str] = []
    price_freshness = result.data_status.price.freshness
    if price_freshness in {
        Freshness.DELAYED,
        Freshness.STALE_CACHE,
        Freshness.HISTORICAL_ONLY,
        Freshness.UNAVAILABLE,
    }:
        labels.append(f"price {_label(price_freshness.value).lower()}")

    candles = result.data_status.candles
    if candles is not None and candles.freshness in {
        Freshness.DELAYED,
        Freshness.STALE_CACHE,
        Freshness.HISTORICAL_ONLY,
        Freshness.UNAVAILABLE,
    }:
        labels.append(f"candles {_label(candles.freshness.value).lower()}")
    return "; ".join(labels)
