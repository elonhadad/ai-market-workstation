"""Response formatting for Phase 1 mock analysis."""

from __future__ import annotations

from ai_market_workstation.models import AnalysisResult, Freshness
from ai_market_workstation.safety import assert_safe_response


def format_analysis(result: AnalysisResult) -> str:
    assert_safe_response(result.sections)
    lines: list[str] = []
    for title, body in result.sections.items():
        lines.append(title)
        lines.append(body)
        lines.append("")
    return "\n".join(lines).rstrip()


def freshness_label(freshness: Freshness) -> str:
    return freshness.value.replace("_", " ")
