"""Trader-facing wording for confidence caps and data-quality limitations.

The confidence model intentionally keeps stable internal cap identifiers.  This
module translates those identifiers at the final presentation boundary so normal
answers stay readable without changing any confidence calculation.
"""

from __future__ import annotations

import re
from collections.abc import Iterable


_SCORE_SUFFIX_RE = re.compile(r":(?P<score>\d{1,3})$")
_RAW_CAP_IN_TEXT_RE = re.compile(r"\b[a-z][a-z0-9_]*:\d{1,3}\b")
_MAXIMUM_RE = re.compile(r"(?P<score>\d{1,3})%\s+maximum", re.IGNORECASE)


def trader_confidence_limit(value: str) -> str:
    """Return a plain-English confidence limiter for a raw cap identifier."""

    reason, score = _extract_reason_and_score(value)
    phrase = _plain_reason(reason)
    if score is not None:
        return f"{phrase} (confidence cap: {score}%)"
    return phrase


def format_trader_confidence_limits(
    values: Iterable[str],
    *,
    empty: str = "",
) -> str:
    """Render cap causes as a compact trader-readable bullet list."""

    translated = tuple(
        dict.fromkeys(
            phrase
            for phrase in (trader_confidence_limit(value) for value in values)
            if phrase
        )
    )
    if not translated:
        return empty
    return "Confidence is limited mainly because:\n" + "\n".join(
        f"- {phrase}" for phrase in translated
    )


def trader_limitation(value: str) -> str:
    """Translate raw limitation/cap-like strings without hiding the fact."""

    if _looks_like_raw_cap(value):
        return _sentence(trader_confidence_limit(value))
    return _sentence(_public_text(value))


def trader_limitations(values: Iterable[str]) -> tuple[str, ...]:
    """Translate and dedupe limitations for normal user output."""

    return tuple(
        dict.fromkeys(
            limitation
            for limitation in (trader_limitation(value) for value in values)
            if limitation
        )
    )


def compress_trader_limitations(
    values: Iterable[str],
    *,
    max_items: int = 3,
    overflow: str = "Other limitations are present, but the items above are the main blockers.",
) -> tuple[str, ...]:
    """Return the primary trader-readable limitations without repeated causes."""

    primary: list[str] = []
    seen_keys: set[str] = set()
    total = 0
    for value in values:
        if not value:
            continue
        total += 1
        limitation = trader_limitation(value)
        key = _limitation_key(limitation)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        primary.append(limitation)
    if len(primary) <= max_items:
        return tuple(primary)
    return (*primary[:max_items], overflow)


def trader_text(value: str) -> str:
    """Hide internal engine names in otherwise-normal user-facing text."""

    return _public_text(value)


def trader_provider_label(provider: str | None) -> str:
    """Translate provider identifiers into product-language provenance."""

    normalized = (provider or "").strip().lower().replace("-", "_")
    if not normalized:
        return "unavailable"
    if "yahoo" in normalized:
        return "fallback market data"
    if "ibkr" in normalized or "interactive" in normalized:
        return "broker market data"
    if "finnhub" in normalized:
        return "news feed"
    if "mock" in normalized:
        return "test market data"
    if "fallback" in normalized:
        return "fallback market data"
    return provider.replace("_", " ")


def format_read_quality(
    score: int | None,
    band: str | None,
    blockers: Iterable[str] = (),
    *,
    context: str = "Use this as a triage read, then verify fresh price, volume, and chart context before relying on it.",
) -> str:
    """Render confidence as a trader-facing read-quality block."""

    if score is None:
        lines = ["Read quality: unavailable."]
    else:
        lines = [f"Read quality: {score}% - {band}."] if band else [f"Read quality: {score}%."]
    blocker_text = format_trader_confidence_limits(blockers).replace(
        "Confidence is limited mainly because:",
        "Main confidence blockers:",
        1,
    )
    if blocker_text:
        lines.append(blocker_text)
    lines.append(f"How to use this: {context}")
    return "\n".join(lines)


def _extract_reason_and_score(value: str) -> tuple[str, str | None]:
    raw = " ".join(value.strip().split())
    score: str | None = None

    if raw.startswith("analysis:"):
        raw = raw.removeprefix("analysis:")

    if raw.startswith("mv_tic:"):
        parts = raw.split(":", 2)
        if len(parts) == 3:
            score = parts[1]
            raw = parts[2]

    score_match = _SCORE_SUFFIX_RE.search(raw)
    if score_match:
        score = score_match.group("score")
        raw = raw[: score_match.start()]

    maximum_match = _MAXIMUM_RE.search(raw)
    if maximum_match:
        score = score or maximum_match.group("score")
        if " because " in raw.lower():
            raw = re.split(r"\bbecause\b", raw, maxsplit=1, flags=re.IGNORECASE)[1]
        else:
            raw = _MAXIMUM_RE.sub("", raw)

    if " because " in raw.lower() and (
        "capped" in raw.lower() or "cap" in raw.lower()
    ):
        raw = re.split(r"\bbecause\b", raw, maxsplit=1, flags=re.IGNORECASE)[1]

    return raw.strip(" .;:-"), score


def _plain_reason(value: str) -> str:
    normalized = _normalize(value)

    if not normalized:
        return ""

    if "baseline unavailable" in normalized or "prior today baseline" in normalized:
        return "no prior Today baseline is available"
    if "baseline scope mismatch" in normalized or "scope mismatch" in normalized:
        return "the previous Today scope is not directly comparable"
    if "snapshot persistence failed" in normalized:
        return "the local Today snapshot could not be saved"
    if "current daily attention unavailable" in normalized:
        return "current attention data is unavailable"

    if "stale cache" in normalized or "stale price" in normalized:
        return "price data is stale or cached"
    if "delayed data" in normalized or "delayed price" in normalized:
        return "price data is delayed"
    if "historical only" in normalized and "candle" in normalized:
        return "candle data is historical-only"
    if "historical only" in normalized:
        return "market data is historical-only"
    if "fallback" in normalized and "candle" in normalized:
        return "candle data comes from fallback or historical sources"
    if "fallback" in normalized and "price" in normalized:
        return "price data comes from a fallback source"
    if "fallback" in normalized:
        return "data comes from fallback sources"

    if "no fresh volume" in normalized:
        return "volume confirmation is incomplete"
    if "volume" in normalized and any(
        marker in normalized
        for marker in ("unreliable", "missing", "incomplete", "unavailable")
    ):
        return "volume confirmation is incomplete"
    if "volume" in normalized and "lacks reliable" in normalized:
        return "volume confirmation is incomplete"

    if "missing news" in normalized or "sector context" in normalized:
        return "news or sector context is incomplete"
    if "news" in normalized or "catalyst" in normalized:
        return "catalyst or news context is incomplete"
    if "provider disagreement" in normalized:
        return "data providers disagree materially"
    if "technical levels" in normalized:
        return "technical levels are incomplete"
    if "technicalanalysis" in normalized:
        return "technical chart context is incomplete"
    if "phase 2" in normalized:
        return "the current setup read does not include that confirmation history"

    if "portfolio unavailable" in normalized or "live portfolio verification is unavailable" in normalized:
        return "live portfolio context is unavailable"
    if "portfolio context is based on" in normalized:
        return "portfolio context is based on a prior local snapshot"
    if "stale data in portfolio" in normalized:
        return "portfolio data may be stale"
    if "no positions" in normalized:
        return "no current positions were available"
    if "premarket movement unavailable" in normalized:
        return "premarket movement context is unavailable"
    if "pnl unavailable" in normalized:
        return "portfolio PnL context is unavailable"
    if "support unavailable" in normalized:
        return "support and proximity context is unavailable"

    if "candle context is delayed" in normalized:
        return "candle data is delayed for this setup"
    if "active session candle context is stale" in normalized:
        return "active-session candle context is stale or uncertain"
    if "abnormal premarket" in normalized or "abnormal move" in normalized:
        return "abnormal session movement may distort the setup read"
    if "weak observed level" in normalized or "weak anchor" in normalized:
        return "invalidation relies on a weak observed level"
    if "missing setup" in normalized or "no clear setup" in normalized:
        return "no clear setup is available"
    if "anchor" in normalized and ("missing" in normalized or "unavailable" in normalized):
        return "setup anchor context is incomplete"

    if "stale" in normalized:
        return "data is stale"
    if "delayed" in normalized:
        return "data is delayed"
    if "unavailable" in normalized:
        return "required data is unavailable"

    return normalized


def _looks_like_raw_cap(value: str) -> bool:
    raw = value.strip()
    if raw.startswith(("analysis:", "mv_tic:")):
        return True
    return bool(_SCORE_SUFFIX_RE.search(raw)) or "_" in raw


def _limitation_key(value: str) -> str:
    normalized = _normalize(value)
    if any(marker in normalized for marker in ("portfolio", "position context", "holdings")):
        return "portfolio_context"
    if any(marker in normalized for marker in ("volume", "fresh volume")):
        return "volume"
    if any(marker in normalized for marker in ("price", "quote", "stale", "delayed")):
        return "price"
    if any(marker in normalized for marker in ("candle", "historical")):
        return "candles"
    if any(marker in normalized for marker in ("news", "catalyst")):
        return "catalyst"
    if any(marker in normalized for marker in ("support", "resistance", "anchor", "invalidation")):
        return "setup_structure"
    if any(marker in normalized for marker in ("concentration", "correlation")):
        return "portfolio_context"
    return normalized


def _public_text(value: str) -> str:
    clean = " ".join(
        value.replace("MV-TIC setup read", "setup read")
        .replace("MV-TIC setup:", "Setup read:")
        .replace("MV-TIC caps:", "Setup confidence blockers:")
        .replace("Analysis caps:", "Analysis confidence blockers:")
        .replace("TechnicalAnalysis", "technical chart context")
        .replace("Phase 2", "current setup read")
        .replace("current Daily Attention", "current attention scan")
        .replace("Current Daily Attention", "Current attention scan")
        .replace("Daily State", "Today")
        .replace("Daily Attention", "current attention scan")
        .replace("MV-TIC", "setup read")
        .replace("setup read caps:", "setup confidence blockers:")
        .replace("PI-1", "portfolio context")
        .replace("PI-2", "stored portfolio history")
        .replace("PI-3", "portfolio review")
        .replace("material transition(s)", "material change(s)")
        .replace("material transitions", "material changes")
        .replace("transitions were inferred", "changes were inferred")
        .replace("transitions are not comparable", "changes are not comparable")
        .replace(
            "No prior Today previous baseline snapshot is available.",
            "No prior Today snapshot is available for the previous baseline.",
        )
        .replace("current current attention scan", "current attention scan")
        .replace("Current current attention scan", "Current attention scan")
        .split()
    )
    return _RAW_CAP_IN_TEXT_RE.sub(lambda match: trader_confidence_limit(match.group(0)), clean)


def _normalize(value: str) -> str:
    return " ".join(
        value.replace("MV-TIC", "setup read")
        .replace("mv_tic", "setup read")
        .replace("_", " ")
        .replace("-", " ")
        .strip(" .;:-")
        .lower()
        .split()
    )


def _sentence(value: str) -> str:
    clean = " ".join(value.split())
    if not clean:
        return ""
    return clean if clean.endswith((".", "!", "?")) else clean + "."
