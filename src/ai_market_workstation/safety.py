"""Advisory-only safety guardrails."""

from __future__ import annotations

FORBIDDEN_API_NAMES = (
    "placeOrder",
    "cancelOrder",
    "reqGlobalCancel",
    "exerciseOptions",
)

FORBIDDEN_OUTPUT_PHRASES = (
    "buy now",
    "sell now",
    "place an order",
    "place this order",
    "set this stop order",
    "execute this trade",
    "buy shares",
    "sell the position",
    "enter here",
    "exit here",
    "stop loss at",
)


class SafetyViolation(ValueError):
    """Raised when output or code violates advisory-only rules."""


def validate_advisory_text(text: str) -> None:
    lower = text.lower()
    violations = [phrase for phrase in FORBIDDEN_OUTPUT_PHRASES if phrase in lower]
    if violations:
        raise SafetyViolation(f"Forbidden executable trading language: {', '.join(violations)}")


def validate_no_forbidden_api_names(source_text: str, *, allowlist: tuple[str, ...] = ()) -> None:
    violations = [
        name
        for name in FORBIDDEN_API_NAMES
        if name in source_text and name not in allowlist
    ]
    if violations:
        raise SafetyViolation(f"Forbidden order API names found: {', '.join(violations)}")


def assert_safe_response(sections: dict[str, str]) -> None:
    validate_advisory_text("\n".join(sections.values()))
