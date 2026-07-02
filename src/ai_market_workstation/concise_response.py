"""Presentation-only concise response composition.

The composer reorganizes existing formatted output. It does not compute,
strengthen, or reinterpret engine conclusions.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

from ai_market_workstation.safety import assert_safe_response


class ConciseResponseKind(str, Enum):
    PI1 = "pi1"
    SESSION = "session"
    DAILY_ATTENTION = "daily_attention"
    DAILY_STATE = "daily_state"
    PI2 = "pi2"
    PI3_TREND = "pi3_trend"
    PI3_WEEKLY_SUMMARY = "pi3_weekly_summary"
    PI3_RECURRING_RISK = "pi3_recurring_risk"
    PI3_HEALTH = "pi3_health"
    PI3_REVIEW = "pi3_review"
    MV_TIC = "mv_tic"
    SYMBOL_COMPARISON = "symbol_comparison"


@dataclass(frozen=True)
class _ResponsePolicy:
    answer_sections: tuple[str, ...]
    confidence_sections: tuple[str, ...]
    limitation_sections: tuple[str, ...]
    advisory_sections: tuple[str, ...]


_POLICIES = {
    ConciseResponseKind.PI1: _ResponsePolicy(
        answer_sections=(
            "Biggest risk",
            "Attention first",
            "Strongest holding",
            "Portfolio summary",
        ),
        confidence_sections=("Confidence",),
        limitation_sections=("Data quality and limitations",),
        advisory_sections=("Advisory note",),
    ),
    ConciseResponseKind.SESSION: _ResponsePolicy(
        answer_sections=("Portfolio session summary",),
        confidence_sections=("Confidence",),
        limitation_sections=("Data quality and limitations",),
        advisory_sections=("Advisory note",),
    ),
    ConciseResponseKind.DAILY_ATTENTION: _ResponsePolicy(
        answer_sections=("Answer",),
        confidence_sections=("Confidence",),
        limitation_sections=("Limitations",),
        advisory_sections=("Advisory",),
    ),
    ConciseResponseKind.DAILY_STATE: _ResponsePolicy(
        answer_sections=("Answer",),
        confidence_sections=("Confidence",),
        limitation_sections=("Limitations",),
        advisory_sections=("Advisory",),
    ),
    ConciseResponseKind.PI2: _ResponsePolicy(
        answer_sections=("Portfolio health direction", "Comparison summary"),
        confidence_sections=("Confidence",),
        limitation_sections=("Data/compatibility limitations",),
        advisory_sections=("Advisory note",),
    ),
    ConciseResponseKind.PI3_TREND: _ResponsePolicy(
        answer_sections=("Stored-history trends", "Portfolio trend report"),
        confidence_sections=("Confidence",),
        limitation_sections=("Limitations",),
        advisory_sections=("Risk-review note",),
    ),
    ConciseResponseKind.PI3_WEEKLY_SUMMARY: _ResponsePolicy(
        answer_sections=(
            "Market/technical changes",
            "No-material-change outcomes",
            "Weekly portfolio summary",
        ),
        confidence_sections=("Confidence",),
        limitation_sections=("Limitations",),
        advisory_sections=("Risk-review note",),
    ),
    ConciseResponseKind.PI3_RECURRING_RISK: _ResponsePolicy(
        answer_sections=("Current-state risks", "Recurring risk report"),
        confidence_sections=("Confidence",),
        limitation_sections=("Limitations",),
        advisory_sections=("Risk-review note",),
    ),
    ConciseResponseKind.PI3_HEALTH: _ResponsePolicy(
        answer_sections=("Portfolio health report",),
        confidence_sections=("Confidence",),
        limitation_sections=("Limitations",),
        advisory_sections=("Risk-review note",),
    ),
    ConciseResponseKind.PI3_REVIEW: _ResponsePolicy(
        answer_sections=("Review queue", "Portfolio review assistant"),
        confidence_sections=("Confidence",),
        limitation_sections=("Limitations",),
        advisory_sections=("Risk-review note",),
    ),
    ConciseResponseKind.MV_TIC: _ResponsePolicy(
        answer_sections=("Answer",),
        confidence_sections=("Confidence and limitations", "Confidence"),
        limitation_sections=("Limitations",),
        advisory_sections=("Advisory note",),
    ),
    ConciseResponseKind.SYMBOL_COMPARISON: _ResponsePolicy(
        answer_sections=("Answer",),
        confidence_sections=("Confidence comparison",),
        limitation_sections=("Limitations",),
        advisory_sections=("Advisory",),
    ),
}

_LIMITATIONS_MARKER = re.compile(r"(?:^|\s)Limitations:\s*", re.IGNORECASE)


def format_concise_response(
    formatted_output: str,
    kind: ConciseResponseKind,
    *,
    answer_sections: tuple[str, ...] | None = None,
) -> str:
    """Reorganize an existing report into four conclusion-first sections."""

    sections = _parse_sections(formatted_output)
    if not sections:
        return _format_unstructured(formatted_output)

    policy = _POLICIES[kind]
    answer_title, answer_body = _first_section(
        sections,
        answer_sections or policy.answer_sections,
    )
    answer, answer_limitations = _split_embedded_limitations(answer_body)
    answer, answer_remainder = _condense_answer(kind, answer)
    confidence, embedded_limitations = _confidence_and_embedded_limitations(
        sections,
        policy.confidence_sections,
    )
    limitations = _collect_bodies(sections, policy.limitation_sections)
    if answer_limitations:
        limitations = _dedupe_blocks((*limitations, answer_limitations))
    if embedded_limitations:
        limitations = _dedupe_blocks((*limitations, embedded_limitations))
    advisory = _collect_bodies(sections, policy.advisory_sections)

    excluded = {
        answer_title,
        *policy.confidence_sections,
        *policy.limitation_sections,
        *policy.advisory_sections,
    }
    evidence = tuple(
        (title, body)
        for title, body in sections
        if title not in excluded
    )
    if answer_remainder:
        evidence = (
            (f"{answer_title} details", answer_remainder),
            *evidence,
        )

    rendered_sections = {
        "Answer": answer or "A direct answer is unavailable from the existing report.",
        "Evidence": _format_evidence(evidence),
        "Confidence": confidence or "Confidence is unavailable from the existing report.",
        "Limitations": _format_limitations(limitations, advisory),
    }
    assert_safe_response(rendered_sections)
    return _render(rendered_sections)


def _parse_sections(formatted_output: str) -> tuple[tuple[str, str], ...]:
    blocks = tuple(
        block.strip()
        for block in re.split(r"\n\s*\n", formatted_output.strip())
        if block.strip()
    )
    parsed: list[tuple[str, str]] = []
    for block in blocks:
        title, separator, body = block.partition("\n")
        if not separator or not title.strip() or not body.strip():
            return ()
        parsed.append((title.strip(), body.strip()))
    return tuple(parsed)


def _first_section(
    sections: tuple[tuple[str, str], ...],
    titles: tuple[str, ...],
) -> tuple[str, str]:
    by_title = dict(sections)
    for title in titles:
        body = by_title.get(title)
        if body:
            return title, body
    return "", ""


def _confidence_and_embedded_limitations(
    sections: tuple[tuple[str, str], ...],
    titles: tuple[str, ...],
) -> tuple[str, str]:
    _, body = _first_section(sections, titles)
    if not body:
        return "", ""
    marker = _LIMITATIONS_MARKER.search(body)
    if marker is None:
        return body, ""
    confidence = body[: marker.start()].strip()
    limitations = body[marker.end() :].strip()
    return confidence, limitations


def _split_embedded_limitations(body: str) -> tuple[str, str]:
    if not body:
        return "", ""
    marker = _LIMITATIONS_MARKER.search(body)
    if marker is None:
        return body, ""
    answer = body[: marker.start()].strip()
    limitations = body[marker.end() :].strip()
    return answer, limitations


def _condense_answer(
    kind: ConciseResponseKind,
    answer: str,
) -> tuple[str, str]:
    if not answer:
        return "", ""
    if kind is ConciseResponseKind.PI1:
        sentences = re.split(r"(?<=[.!?])\s+", answer)
        if len(sentences) <= 2:
            return answer, ""
        return " ".join(sentences[:2]), " ".join(sentences[2:])
    if kind in {
        ConciseResponseKind.PI3_TREND,
        ConciseResponseKind.PI3_RECURRING_RISK,
        ConciseResponseKind.PI3_REVIEW,
    }:
        lines = answer.splitlines()
        if len(lines) <= 1:
            return answer, ""
        lead = lines[0].removeprefix("- ").strip()
        return lead, "\n".join(lines[1:])
    return answer, ""


def _collect_bodies(
    sections: tuple[tuple[str, str], ...],
    titles: tuple[str, ...],
) -> tuple[str, ...]:
    selected = tuple(body for title, body in sections if title in titles)
    return _dedupe_blocks(selected)


def _format_evidence(evidence: tuple[tuple[str, str], ...]) -> str:
    if not evidence:
        return "No additional supporting evidence was reported."
    return "\n".join(_label_block(title, body) for title, body in evidence)


def _format_limitations(
    limitations: tuple[str, ...],
    advisory: tuple[str, ...],
) -> str:
    parts = list(limitations)
    parts.extend(f"Advisory: {body}" for body in advisory)
    if not parts:
        return "No limitations were reported."
    return "\n".join(_dedupe_blocks(tuple(parts)))


def _label_block(title: str, body: str) -> str:
    body = _nested_section_labels(body)
    if title.lower() == "evidence":
        return body
    lines = body.splitlines()
    if len(lines) > 1 or lines[0].startswith(("-", "*")):
        continuation = "\n".join(f"  {line}" for line in lines)
        return f"- {title}:\n{continuation}"
    first = f"- {title}: {lines[0]}"
    return first


def _nested_section_labels(body: str) -> str:
    return re.sub(
        r"\b(Confidence|Limitations):",
        lambda match: f"{match.group(1)} detail:",
        body,
    )


def _dedupe_blocks(values: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(value.strip() for value in values if value.strip()))


def _format_unstructured(formatted_output: str) -> str:
    answer = formatted_output.strip() or "No answer is available."
    sections = {
        "Answer": answer,
        "Evidence": "No additional supporting evidence was reported.",
        "Confidence": "Confidence is unavailable from the existing report.",
        "Limitations": answer,
    }
    assert_safe_response(sections)
    return _render(sections)


def _render(sections: dict[str, str]) -> str:
    return "\n\n".join(
        f"{title}: {body}"
        for title, body in sections.items()
    )
