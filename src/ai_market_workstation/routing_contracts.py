"""Deterministic ownership contracts for question-aware routing.

This module defines routing ownership only. It does not execute engines, call
providers, or change the current interaction router.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class QuestionCategory(str, Enum):
    TODAY = "today"
    EVENT_MODE = "event_mode"
    GENERAL_SYMBOL_ANALYSIS = "general_symbol_analysis"
    MV_TIC_SETUP_VALIDATION = "mv_tic_setup_validation"
    MV_TIC_INVALIDATION = "mv_tic_invalidation"
    MV_TIC_CONFIRMATION_NEEDED = "mv_tic_confirmation_needed"
    MULTI_SYMBOL_COMPARISON = "multi_symbol_comparison"
    RAW_POSITIONS = "raw_positions"
    PORTFOLIO_CURRENT_STATE = "portfolio_current_state"
    DAILY_ATTENTION = "daily_attention"
    DAILY_STATE = "daily_state"
    PI2_CHANGE_HISTORY = "pi2_change_history"
    PI3_TREND = "pi3_trend"
    PI3_WEEKLY_SUMMARY = "pi3_weekly_summary"
    PI3_REVIEW = "pi3_review"
    PI3_HEALTH = "pi3_health"
    PI3_RECURRING_RISK = "pi3_recurring_risk"
    SESSION_CONTEXT = "session_context"
    UNKNOWN = "unknown"


class RoutingOwner(str, Enum):
    TODAY = "today"
    EVENT_MODE = "event_mode"
    SYMBOL_ANALYSIS = "symbol_analysis"
    MV_TIC = "mv_tic"
    SYMBOL_COMPARISON = "symbol_comparison"
    POSITIONS = "positions"
    PI1 = "pi1"
    DAILY_ATTENTION = "daily_attention"
    DAILY_STATE = "daily_state"
    PI2 = "pi2"
    PI3 = "pi3"
    SESSION = "session"
    SAFE_FALLBACK = "safe_fallback"


class RoutingDestination(str, Enum):
    TODAY = "today"
    EVENT_MODE = "event_mode"
    SYMBOL_ANALYSIS = "symbol_analysis"
    MV_TIC_SETUP_VALIDATION = "mv_tic_setup_validation"
    MV_TIC_INVALIDATION = "mv_tic_invalidation"
    MV_TIC_CONFIRMATION_NEEDED = "mv_tic_confirmation_needed"
    SYMBOL_COMPARISON = "symbol_comparison"
    RAW_POSITIONS = "raw_positions"
    PI1_CURRENT_STATE = "pi1_current_state"
    DAILY_ATTENTION = "daily_attention"
    DAILY_STATE = "daily_state"
    PI2_CHANGE_HISTORY = "pi2_change_history"
    PI3_TREND = "pi3_trend"
    PI3_WEEKLY_SUMMARY = "pi3_weekly_summary"
    PI3_REVIEW = "pi3_review"
    PI3_HEALTH = "pi3_health"
    PI3_RECURRING_RISK = "pi3_recurring_risk"
    SESSION_CONTEXT = "session_context"
    UNKNOWN_SAFE_FALLBACK = "unknown_safe_fallback"


@dataclass(frozen=True)
class RoutingContract:
    category: QuestionCategory
    owner: RoutingOwner
    destination: RoutingDestination
    description: str


@dataclass(frozen=True)
class RoutingResolution:
    contract: RoutingContract
    normalized_query: str
    symbols: tuple[str, ...]
    reason: str

    @property
    def fail_closed(self) -> bool:
        return self.contract.owner is RoutingOwner.SAFE_FALLBACK


class RoutingContractConflict(ValueError):
    """Raised when the static contract registry is incomplete or ambiguous."""


ROUTING_CONTRACTS = (
    RoutingContract(
        QuestionCategory.TODAY,
        RoutingOwner.TODAY,
        RoutingDestination.TODAY,
        "Primary one-screen Today Cockpit briefing over existing portfolio and setup state.",
    ),
    RoutingContract(
        QuestionCategory.EVENT_MODE,
        RoutingOwner.EVENT_MODE,
        RoutingDestination.EVENT_MODE,
        "Single-symbol incident briefing for urgent move, setup, or data-quality events.",
    ),
    RoutingContract(
        QuestionCategory.GENERAL_SYMBOL_ANALYSIS,
        RoutingOwner.SYMBOL_ANALYSIS,
        RoutingDestination.SYMBOL_ANALYSIS,
        "General current-state research for one or more identified symbols.",
    ),
    RoutingContract(
        QuestionCategory.MV_TIC_SETUP_VALIDATION,
        RoutingOwner.MV_TIC,
        RoutingDestination.MV_TIC_SETUP_VALIDATION,
        "Current setup classification or validation for exactly one symbol.",
    ),
    RoutingContract(
        QuestionCategory.MV_TIC_INVALIDATION,
        RoutingOwner.MV_TIC,
        RoutingDestination.MV_TIC_INVALIDATION,
        "Current invalidation context for exactly one symbol.",
    ),
    RoutingContract(
        QuestionCategory.MV_TIC_CONFIRMATION_NEEDED,
        RoutingOwner.MV_TIC,
        RoutingDestination.MV_TIC_CONFIRMATION_NEEDED,
        "Current confirmation-needed context for exactly one symbol.",
    ),
    RoutingContract(
        QuestionCategory.MULTI_SYMBOL_COMPARISON,
        RoutingOwner.SYMBOL_COMPARISON,
        RoutingDestination.SYMBOL_COMPARISON,
        "Explicit current-state comparison of at least two identified symbols.",
    ),
    RoutingContract(
        QuestionCategory.RAW_POSITIONS,
        RoutingOwner.POSITIONS,
        RoutingDestination.RAW_POSITIONS,
        "Raw held-position inventory without portfolio interpretation.",
    ),
    RoutingContract(
        QuestionCategory.PORTFOLIO_CURRENT_STATE,
        RoutingOwner.PI1,
        RoutingDestination.PI1_CURRENT_STATE,
        "Current portfolio risk, strength, weakness, or ranking context.",
    ),
    RoutingContract(
        QuestionCategory.DAILY_ATTENTION,
        RoutingOwner.DAILY_ATTENTION,
        RoutingDestination.DAILY_ATTENTION,
        "Current bounded attention across holdings and explicitly enabled local watchlists.",
    ),
    RoutingContract(
        QuestionCategory.DAILY_STATE,
        RoutingOwner.DAILY_STATE,
        RoutingDestination.DAILY_STATE,
        "Local Daily Attention state transition questions over stored Daily State snapshots.",
    ),
    RoutingContract(
        QuestionCategory.PI2_CHANGE_HISTORY,
        RoutingOwner.PI2,
        RoutingDestination.PI2_CHANGE_HISTORY,
        "Stored-snapshot change, rank movement, or portfolio history.",
    ),
    RoutingContract(
        QuestionCategory.PI3_TREND,
        RoutingOwner.PI3,
        RoutingDestination.PI3_TREND,
        "Multi-snapshot portfolio trends over an explicit lookback.",
    ),
    RoutingContract(
        QuestionCategory.PI3_WEEKLY_SUMMARY,
        RoutingOwner.PI3,
        RoutingDestination.PI3_WEEKLY_SUMMARY,
        "Stored-snapshot week-to-date or completed-week portfolio summary.",
    ),
    RoutingContract(
        QuestionCategory.PI3_REVIEW,
        RoutingOwner.PI3,
        RoutingDestination.PI3_REVIEW,
        "Portfolio review priority and review-queue questions.",
    ),
    RoutingContract(
        QuestionCategory.PI3_HEALTH,
        RoutingOwner.PI3,
        RoutingDestination.PI3_HEALTH,
        "Stored-snapshot portfolio health questions.",
    ),
    RoutingContract(
        QuestionCategory.PI3_RECURRING_RISK,
        RoutingOwner.PI3,
        RoutingDestination.PI3_RECURRING_RISK,
        "Recurring or persistent portfolio risk questions.",
    ),
    RoutingContract(
        QuestionCategory.SESSION_CONTEXT,
        RoutingOwner.SESSION,
        RoutingDestination.SESSION_CONTEXT,
        "Premarket, after-hours, overnight, or extended-hours context.",
    ),
    RoutingContract(
        QuestionCategory.UNKNOWN,
        RoutingOwner.SAFE_FALLBACK,
        RoutingDestination.UNKNOWN_SAFE_FALLBACK,
        "Unsupported, underspecified, or conflicting questions fail closed.",
    ),
)


_COMPARISON_HINTS = (
    "compare",
    " versus ",
    " vs ",
    "which setup",
    "which of these symbols",
    "rank these symbols",
    "rank the symbols",
)
_SESSION_HINTS = (
    "premarket",
    "pre-market",
    "after-hours",
    "after hours",
    "extended-hours",
    "extended hours",
    "overnight",
    "outside regular",
    "session activity",
    "abnormal_move",
    "abnormal move",
)
_TODAY_HINTS = (
    "today's briefing",
    "todays briefing",
    "what should i know today",
    "morning briefing",
    "daily briefing",
    "refresh today",
    "update today",
    "rerun today",
    "latest today",
    "today now",
    "current today",
    "ignore cache",
    "new today",
)
_EVENT_HINTS = (
    "what happened to",
    "why is",
    "moving",
    "dropped",
    "drop hard",
    "dropped hard",
    "gap up",
    "gaps up",
    "gapped up",
    "gap down",
    "gapped down",
    "move serious",
    "this move serious",
    "setup break",
    "setup broke",
    "setup failed",
    "did the setup break",
    "did the setup fail",
    "did it break",
    "did it fail",
    "did it revive",
    "revived",
    "revive",
    "what changed on",
)
_MV_TIC_INVALIDATION_HINTS = (
    "invalidate",
    "invalidates",
    "invalidation",
    "setup invalid",
)
_MV_TIC_CONFIRMATION_HINTS = (
    "confirmation",
    "confirmation needed",
    "what confirmation",
    "what confirms",
    "which confirmation",
    "would confirm",
    " confirms ",
    "need to confirm",
    "needs to confirm",
    "setup confirmed",
    "confirmed setup",
    "confirm the setup",
)
_MV_TIC_SETUP_HINTS = (
    "setup",
    "breakout",
    "breakdown",
    "reclaim",
    "pullback",
    "range",
)
_PI2_HISTORY_HINTS = (
    "what changed",
    "changed since",
    "since yesterday",
    "since last review",
    "since the last review",
    "since my last review",
    "moved up in",
    "moved down in",
    "rank movement",
    "ranking movement",
    "improving or deteriorating",
    "improved or deteriorated",
    "what got worse",
    "what got better",
    "what improved",
    "what deteriorated",
    "portfolio history",
    "snapshot history",
    "previous snapshot",
    "prior snapshot",
)
_PI3_TREND_HINTS = (
    "portfolio trend",
    "portfolio trends",
    "trend over time",
    "trending over time",
    "since last week",
    "over the last week",
    "over the past week",
    "this week",
    "past 7 days",
    "last 7 days",
    "got riskier",
    "getting riskier",
    "getting worse",
    "getting better",
    "got stronger this week",
    "got weaker this week",
)
_PI3_WEEKLY_SUMMARY_HINTS = (
    "summarize my portfolio week",
    "summarize the portfolio week",
    "summarize portfolio week",
    "portfolio weekly summary",
    "weekly portfolio summary",
    "portfolio week in review",
    "summarize last week",
    "summarize this week",
)
_PI3_REVIEW_HINTS = (
    "review first",
    "review priority",
    "review priorities",
    "review queue",
)
_DAILY_ATTENTION_HINTS = (
    "deserves my attention today",
    "deserves attention today",
    "deserves attention first",
    "needs my attention today",
    "needs attention today",
    "near confirmation",
    "data limited",
    "data-limited",
    "failed setups",
    "developing setups",
    "holding deserves attention first",
    "position deserves attention first",
)
_DAILY_STATE_HINTS = (
    "what changed",
    "what changed?",
    "what changed since yesterday",
    "what got stronger",
    "what got weaker",
    "what failed",
    "what revived",
    "what became data-limited",
    "what became data limited",
    "what should i recheck",
    "why should i care today",
)
_DAILY_STATE_NO_LONGER_DATA_LIMITED_HINTS = (
    "no longer data-limited",
    "no longer data limited",
    "less data-limited",
    "less data limited",
    "recovered from being data-limited",
    "recovered from being data limited",
)
_PORTFOLIO_HISTORY_OWNERSHIP_HINTS = (
    "portfolio",
    "holding",
    "holdings",
    "position",
    "positions",
    "rank",
    "ranking",
    "pnl",
    "p&l",
    "profit",
    "loss",
    "broker",
    "allocation",
    "concentration",
)
_PI3_HEALTH_HINTS = (
    "portfolio health",
    "health of my portfolio",
    "healthy is my portfolio",
    "healthy is the portfolio",
)
_PI3_RECURRING_HINTS = (
    "recurring risk",
    "recurring risks",
    "risks keep recurring",
    "risk keeps recurring",
    "persistent risk",
    "persistent risks",
    "keeps coming back",
)
_RAW_POSITION_HINTS = (
    "check my positions",
    "show my positions",
    "list my positions",
    "what are my positions",
    "check positions",
    "show positions",
    "list positions",
)
_PORTFOLIO_CURRENT_STATE_HINTS = (
    "biggest risk",
    "hurting my portfolio",
    "carrying my portfolio",
    "strongest holding",
    "strongest position",
    "weakest holding",
    "weakest position",
    "closest to support",
    "rank my holdings",
    "rank my positions",
    "portfolio risk",
    "portfolio strength",
    "worry about my positions",
    "worry about my portfolio",
)


def validate_routing_contracts(
    contracts: tuple[RoutingContract, ...] = ROUTING_CONTRACTS,
) -> None:
    """Reject missing, duplicated, or multiply-owned contract definitions."""

    categories = tuple(contract.category for contract in contracts)
    destinations = tuple(contract.destination for contract in contracts)
    missing = set(QuestionCategory) - set(categories)
    duplicated_categories = _duplicates(categories)
    duplicated_destinations = _duplicates(destinations)
    fallback_contracts = tuple(
        contract
        for contract in contracts
        if contract.owner is RoutingOwner.SAFE_FALLBACK
    )

    problems: list[str] = []
    if missing:
        problems.append(
            "missing categories: "
            + ", ".join(sorted(category.value for category in missing))
        )
    if duplicated_categories:
        problems.append(
            "duplicated categories: "
            + ", ".join(
                sorted(category.value for category in duplicated_categories)
            )
        )
    if duplicated_destinations:
        problems.append(
            "duplicated destinations: "
            + ", ".join(
                sorted(destination.value for destination in duplicated_destinations)
            )
        )
    if len(fallback_contracts) != 1:
        problems.append("exactly one safe-fallback contract is required")
    elif fallback_contracts[0].category is not QuestionCategory.UNKNOWN:
        problems.append("the safe-fallback owner must belong to UNKNOWN")

    if problems:
        raise RoutingContractConflict("; ".join(problems))


def resolve_routing_contract(
    query: str,
    *,
    symbols: tuple[str, ...] = (),
) -> RoutingResolution:
    """Resolve one primary owner without executing the current runtime router."""

    normalized_query = " ".join(query.lower().split())
    normalized_symbols = _normalize_symbols(symbols)
    symbol_count = len(normalized_symbols)

    if not normalized_query:
        return _resolution(
            QuestionCategory.UNKNOWN,
            normalized_query,
            normalized_symbols,
            "The question is empty.",
        )

    comparison_requested = _contains_any(normalized_query, _COMPARISON_HINTS)
    session_requested = _contains_any(normalized_query, _SESSION_HINTS)
    invalidation_requested = _contains_any(
        normalized_query,
        _MV_TIC_INVALIDATION_HINTS,
    )
    confirmation_requested = _contains_any(
        normalized_query,
        _MV_TIC_CONFIRMATION_HINTS,
    )
    setup_requested = _contains_any(normalized_query, _MV_TIC_SETUP_HINTS)
    history_requested = _contains_any(normalized_query, _PI2_HISTORY_HINTS)
    trend_requested = _contains_any(normalized_query, _PI3_TREND_HINTS)
    weekly_summary_requested = _contains_any(
        normalized_query,
        _PI3_WEEKLY_SUMMARY_HINTS,
    )
    review_requested = _contains_any(normalized_query, _PI3_REVIEW_HINTS)
    health_requested = _contains_any(normalized_query, _PI3_HEALTH_HINTS)
    recurring_requested = _contains_any(normalized_query, _PI3_RECURRING_HINTS)
    daily_attention_requested = _contains_any(
        normalized_query,
        _DAILY_ATTENTION_HINTS,
    )
    daily_state_requested = _looks_like_daily_state_question(normalized_query)
    today_requested = _looks_like_today_question(normalized_query)
    event_requested = _looks_like_event_mode_question(normalized_query)

    if comparison_requested:
        if symbol_count < 2:
            return _resolution(
                QuestionCategory.UNKNOWN,
                normalized_query,
                normalized_symbols,
                "Explicit comparison requires at least two identified symbols.",
            )
        if session_requested or history_requested or any(
            (review_requested, health_requested, recurring_requested)
        ):
            return _resolution(
                QuestionCategory.UNKNOWN,
                normalized_query,
                normalized_symbols,
                "Mixed comparison and portfolio/session ownership is unsupported.",
            )
        return _resolution(
            QuestionCategory.MULTI_SYMBOL_COMPARISON,
            normalized_query,
            normalized_symbols,
            "Explicit comparison with at least two symbols has comparison ownership.",
        )

    if session_requested:
        return _resolution(
            QuestionCategory.SESSION_CONTEXT,
            normalized_query,
            normalized_symbols,
            "Explicit session language has session-workflow ownership.",
        )

    if today_requested:
        if symbol_count:
            return _resolution(
                QuestionCategory.UNKNOWN,
                normalized_query,
                normalized_symbols,
                "Today Cockpit uses the bounded portfolio and enabled-watchlist scope, not explicit symbols.",
            )
        return _resolution(
            QuestionCategory.TODAY,
            normalized_query,
            normalized_symbols,
            "Primary Today Cockpit language has Today ownership.",
        )

    if event_requested and symbol_count == 1:
        return _resolution(
            QuestionCategory.EVENT_MODE,
            normalized_query,
            normalized_symbols,
            "Single-symbol event language has Event Mode ownership.",
        )
    if event_requested and not daily_state_requested:
        if symbol_count != 1:
            return _resolution(
                QuestionCategory.UNKNOWN,
                normalized_query,
                normalized_symbols,
                "Event Mode requires exactly one identified symbol.",
            )

    pi3_specific_matches = tuple(
        category
        for requested, category in (
            (weekly_summary_requested, QuestionCategory.PI3_WEEKLY_SUMMARY),
            (review_requested, QuestionCategory.PI3_REVIEW),
            (health_requested, QuestionCategory.PI3_HEALTH),
            (recurring_requested, QuestionCategory.PI3_RECURRING_RISK),
        )
        if requested
    )
    if len(pi3_specific_matches) > 1:
        return _resolution(
            QuestionCategory.UNKNOWN,
            normalized_query,
            normalized_symbols,
            "Multiple PI-3 workflows were requested in one question.",
        )
    if (
        history_requested
        and pi3_specific_matches
        and _has_explicit_multi_workflow_join(normalized_query)
    ):
        return _resolution(
            QuestionCategory.UNKNOWN,
            normalized_query,
            normalized_symbols,
            "Mixed PI-2 and PI-3 workflows were explicitly requested.",
        )
    if pi3_specific_matches:
        return _resolution(
            pi3_specific_matches[0],
            normalized_query,
            normalized_symbols,
            "Explicit PI-3 workflow language determines ownership.",
        )

    if trend_requested:
        return _resolution(
            QuestionCategory.PI3_TREND,
            normalized_query,
            normalized_symbols,
            "Explicit multi-snapshot or trend language has PI-3 ownership.",
        )

    if daily_state_requested:
        if symbol_count:
            return _resolution(
                QuestionCategory.UNKNOWN,
                normalized_query,
                normalized_symbols,
                "Daily State uses the bounded portfolio and enabled-watchlist scope, not explicit symbols.",
            )
        return _resolution(
            QuestionCategory.DAILY_STATE,
            normalized_query,
            normalized_symbols,
            "Setup-state transition language has Daily State ownership.",
        )

    if daily_attention_requested:
        if symbol_count:
            return _resolution(
                QuestionCategory.UNKNOWN,
                normalized_query,
                normalized_symbols,
                "Daily Attention uses the bounded portfolio and enabled-watchlist scope, not explicit symbols.",
            )
        return _resolution(
            QuestionCategory.DAILY_ATTENTION,
            normalized_query,
            normalized_symbols,
            "Explicit current Daily Attention language has bounded orchestration ownership.",
        )

    if history_requested:
        return _resolution(
            QuestionCategory.PI2_CHANGE_HISTORY,
            normalized_query,
            normalized_symbols,
            "Explicit stored-change or history language has PI-2 ownership.",
        )

    mv_tic_focus_count = sum(
        (
            invalidation_requested,
            confirmation_requested,
        )
    )
    if mv_tic_focus_count > 1:
        return _resolution(
            QuestionCategory.UNKNOWN,
            normalized_query,
            normalized_symbols,
            "The question requests multiple focused MV-TIC workflows.",
        )
    if invalidation_requested or confirmation_requested or setup_requested:
        if symbol_count != 1:
            return _resolution(
                QuestionCategory.UNKNOWN,
                normalized_query,
                normalized_symbols,
                "Focused MV-TIC ownership requires exactly one identified symbol.",
            )
        if invalidation_requested:
            category = QuestionCategory.MV_TIC_INVALIDATION
        elif confirmation_requested:
            category = QuestionCategory.MV_TIC_CONFIRMATION_NEEDED
        else:
            category = QuestionCategory.MV_TIC_SETUP_VALIDATION
        return _resolution(
            category,
            normalized_query,
            normalized_symbols,
            "Exactly one focused MV-TIC workflow was requested.",
        )

    if _contains_any(normalized_query, _RAW_POSITION_HINTS):
        return _resolution(
            QuestionCategory.RAW_POSITIONS,
            normalized_query,
            normalized_symbols,
            "Explicit raw-position inventory language has positions ownership.",
        )

    if _contains_any(normalized_query, _PORTFOLIO_CURRENT_STATE_HINTS):
        return _resolution(
            QuestionCategory.PORTFOLIO_CURRENT_STATE,
            normalized_query,
            normalized_symbols,
            "Current portfolio interpretation has PI-1 ownership.",
        )

    if symbol_count:
        return _resolution(
            QuestionCategory.GENERAL_SYMBOL_ANALYSIS,
            normalized_query,
            normalized_symbols,
            "Identified symbols without a more specific owner use general analysis.",
        )

    return _resolution(
        QuestionCategory.UNKNOWN,
        normalized_query,
        normalized_symbols,
        "No supported routing contract matched the question.",
    )


def _resolution(
    category: QuestionCategory,
    normalized_query: str,
    symbols: tuple[str, ...],
    reason: str,
) -> RoutingResolution:
    return RoutingResolution(
        contract=_CONTRACT_BY_CATEGORY[category],
        normalized_query=normalized_query,
        symbols=symbols,
        reason=reason,
    )


def _normalize_symbols(symbols: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(symbol.strip().upper() for symbol in symbols if symbol.strip()))


def _contains_any(query: str, hints: tuple[str, ...]) -> bool:
    return any(hint in query for hint in hints)


def _looks_like_today_question(query: str) -> bool:
    return query == "today" or _contains_any(query, _TODAY_HINTS)


def _looks_like_event_mode_question(query: str) -> bool:
    if not _contains_any(query, _EVENT_HINTS):
        return False
    if "why is" in query and " moving" not in query:
        return False
    return True


def _looks_like_daily_state_question(query: str) -> bool:
    if _contains_any(query, _DAILY_STATE_NO_LONGER_DATA_LIMITED_HINTS):
        return True
    if not _contains_any(query, _DAILY_STATE_HINTS):
        return False
    if _contains_any(query, _PORTFOLIO_HISTORY_OWNERSHIP_HINTS):
        return False
    if "since last review" in query or "since my last review" in query:
        return False
    return True


def has_temporal_routing_signal(query: str) -> bool:
    normalized_query = " ".join(query.lower().split())
    hint_groups = (
        _PI2_HISTORY_HINTS,
        _PI3_TREND_HINTS,
        _PI3_WEEKLY_SUMMARY_HINTS,
        _PI3_REVIEW_HINTS,
        _PI3_HEALTH_HINTS,
        _PI3_RECURRING_HINTS,
    )
    return any(_contains_any(normalized_query, hints) for hints in hint_groups)


def _has_explicit_multi_workflow_join(query: str) -> bool:
    return any(joiner in query for joiner in (" and what ", " and how ", " as well as "))


def _duplicates(values: tuple[Enum, ...]) -> set[Enum]:
    seen: set[Enum] = set()
    duplicates: set[Enum] = set()
    for value in values:
        if value in seen:
            duplicates.add(value)
        seen.add(value)
    return duplicates


validate_routing_contracts()
_CONTRACT_BY_CATEGORY = {
    contract.category: contract for contract in ROUTING_CONTRACTS
}
