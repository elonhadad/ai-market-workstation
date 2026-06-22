"""Advisory-only safety guardrails."""

from __future__ import annotations

import re

FORBIDDEN_API_NAMES = (
    "placeOrder",
    "cancelOrder",
    "reqGlobalCancel",
    "exerciseOptions",
)

TRADE_INTEL_ACTION_PATTERNS = (
    ("buy", re.compile(r"\bbuy\b", re.IGNORECASE)),
    ("sell", re.compile(r"\bsell\b", re.IGNORECASE)),
    (
        "hold this",
        re.compile(
            r"(?:^|[.!?]\s+)(?:please\s+)?hold\s+this\b|"
            r"\byou\s+(?:should|must)\s+hold\s+this\b",
            re.IGNORECASE,
        ),
    ),
    ("hold the position", re.compile(r"\bhold\s+the\s+position\b", re.IGNORECASE)),
    ("keep holding", re.compile(r"\bkeep\s+holding\b", re.IGNORECASE)),
    ("continue holding", re.compile(r"\bcontinue\s+holding\b", re.IGNORECASE)),
    (
        "add",
        re.compile(
            r"(?:^|[.!?]\s+)(?:please\s+)?add\b|"
            r"\byou\s+(?:should|must)\s+add\b",
            re.IGNORECASE,
        ),
    ),
    (
        "add to",
        re.compile(
            r"\badd\s+to\s+(?:the|your|this)\s+(?:position|holding|trade)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "trim",
        re.compile(
            r"(?:^|[.!?]\s+)(?:please\s+)?trim\b|"
            r"\byou\s+(?:should|must)\s+trim\b|"
            r"\btrim\s+(?:the|your|this)\s+(?:position|holding|trade)\b",
            re.IGNORECASE,
        ),
    ),
    ("enter here", re.compile(r"\benter\s+here\b", re.IGNORECASE)),
    (
        "enter the trade",
        re.compile(r"\benter\s+(?:the|this|a)\s+(?:trade|position)\b", re.IGNORECASE),
    ),
    (
        "should enter",
        re.compile(r"\byou\s+(?:should|must)\s+enter\b", re.IGNORECASE),
    ),
    ("exit here", re.compile(r"\bexit\s+here\b", re.IGNORECASE)),
    (
        "exit the trade",
        re.compile(r"\bexit\s+(?:the|this|a)\s+(?:trade|position)\b", re.IGNORECASE),
    ),
    (
        "should exit",
        re.compile(r"\byou\s+(?:should|must)\s+exit\b", re.IGNORECASE),
    ),
    (
        "place an order",
        re.compile(
            r"\b(?:place|submit|send|execute)\s+(?:an?|the|this)\s+order\b",
            re.IGNORECASE,
        ),
    ),
    (
        "set a stop",
        re.compile(r"\b(?:set|place|use)\s+(?:an?|the|this)\s+stop\b", re.IGNORECASE),
    ),
    ("stop loss", re.compile(r"\bstop[-\s]+loss\b", re.IGNORECASE)),
    ("take profit", re.compile(r"\btake[-\s]+profit\b", re.IGNORECASE)),
    (
        "target price as an order target",
        re.compile(
            r"\btarget\s+price\s+as\s+an?\s+order\s+target\b",
            re.IGNORECASE,
        ),
    ),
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


def validate_trade_intel_text(text: str) -> None:
    """Reject action-oriented trade language without banning ordinary research terms."""

    violations = [
        label
        for label, pattern in TRADE_INTEL_ACTION_PATTERNS
        if pattern.search(text)
    ]
    if violations:
        raise SafetyViolation(
            "Forbidden MV-TIC action language: " + ", ".join(violations)
        )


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
