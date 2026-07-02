from __future__ import annotations

import ast
import inspect
import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import ai_market_workstation.today as today_module
from ai_market_workstation.daily_attention import AttentionLane
from ai_market_workstation.daily_state import (
    DailyStateResult,
    DailyStateSnapshot,
    DailyStateSymbolSnapshot,
    DailyStateTransition,
    DailyStateTransitionType,
)
from ai_market_workstation.today import (
    TodayResult,
    TodaySessionCache,
    analyze_today,
    format_today_follow_up,
    format_stale_today_session,
    format_today,
    format_today_with_disclosure,
)
from ai_market_workstation.trade_intel import (
    CatalystKind,
    SetupKind,
    SetupStatus,
    VolumeState,
)


class TodayCockpitTests(unittest.TestCase):
    def test_analyze_today_calls_daily_state_once_without_duplicate_analysis(self) -> None:
        state_result = _state_result()
        repository = object()
        router = object()

        with patch.object(
            today_module,
            "analyze_daily_state",
            return_value=state_result,
        ) as patched:
            result = analyze_today(
                "Today",
                router,
                repository=repository,
                persist_current=True,
            )

        patched.assert_called_once_with(
            "Today",
            router,
            repository=repository,
            portfolio_history_store=None,
            symbols_config_path="config/symbols.yaml",
            baseline="previous",
            persist_current=True,
        )
        self.assertIsInstance(result, TodayResult)
        self.assertLessEqual(len(result.top_priorities), 3)

    def test_top_summary_answers_morning_questions(self) -> None:
        result = analyze_today_from_state(
            _state_result(
                transitions=(
                    _transition(DailyStateTransitionType.NEAR_CONFIRMATION),
                )
            )
        )

        self.assertLessEqual(len(result.top_summary), 5)
        summary = " ".join(result.top_summary)
        self.assertIn("material change", summary)
        self.assertIn("Look first: RGTI", summary)
        self.assertIn("Changed:", summary)

    def test_all_data_limited_summary_is_explicit(self) -> None:
        result = analyze_today_from_state(
            _state_result(
                current_snapshot=_snapshot(
                    _symbol(
                        "RGTI",
                        attention_lane=AttentionLane.DATA_LIMITED,
                        setup_status=SetupStatus.UNAVAILABLE,
                        confidence_score=22,
                        confidence_band="Low confidence",
                    ),
                    _symbol(
                        "DRAM",
                        attention_lane=AttentionLane.DATA_LIMITED,
                        setup_status=SetupStatus.UNAVAILABLE,
                        confidence_score=25,
                        confidence_band="Low confidence",
                    ),
                ),
                baseline_snapshot=None,
                available=False,
                confidence_caps=("baseline_unavailable",),
                limitations=("No prior Daily State previous baseline snapshot is available.",),
            )
        )

        self.assertIn(
            "No high-confidence attention candidate is available today.",
            result.top_summary,
        )
        self.assertIn("Report is data-limited across all scoped symbols.", result.top_summary)

    def test_top_priorities_are_limited_to_three_symbols(self) -> None:
        result = analyze_today_from_state(
            _state_result(
                transitions=(
                    _transition(DailyStateTransitionType.FAILED, symbol="MRVL"),
                    _transition(DailyStateTransitionType.NO_LONGER_DATA_LIMITED, symbol="DRAM"),
                    _transition(DailyStateTransitionType.NEAR_CONFIRMATION, symbol="RGTI"),
                    _transition(DailyStateTransitionType.STRONGER, symbol="QBTS"),
                ),
                current_snapshot=_snapshot(
                    _symbol("MRVL", attention_lane=AttentionLane.FAILED_SETUP),
                    _symbol("DRAM", attention_lane=AttentionLane.PORTFOLIO_ATTENTION),
                    _symbol("RGTI", attention_lane=AttentionLane.NEAR_CONFIRMATION),
                    _symbol("QBTS", attention_lane=AttentionLane.DEVELOPING_SETUP),
                ),
            )
        )

        self.assertEqual(len(result.top_priorities), 3)
        self.assertTrue(result.top_priorities[0].startswith("MRVL — Failed setup."))

    def test_changed_section_uses_trader_language_not_internal_enum_names(self) -> None:
        result = analyze_today_from_state(
            _state_result(
                transitions=(
                    _transition(DailyStateTransitionType.NO_LONGER_DATA_LIMITED, symbol="DRAM"),
                    _transition(DailyStateTransitionType.REVIVED, symbol="RGTI"),
                    _transition(DailyStateTransitionType.NEWLY_DATA_LIMITED, symbol="MNTS"),
                )
            )
        )

        changed = "\n".join(result.changed_since_last_review)
        self.assertIn("DRAM: Data recovered.", changed)
        self.assertIn("RGTI: Revived.", changed)
        self.assertIn("MNTS: Newly data-limited.", changed)
        self.assertNotIn("NO_LONGER_DATA_LIMITED", changed)
        self.assertNotIn("newly_data_limited", changed)

    def test_missing_baseline_changed_section_fails_closed(self) -> None:
        result = analyze_today_from_state(
            _state_result(
                available=False,
                baseline_snapshot=None,
                transitions=(),
                confidence_caps=("baseline_unavailable",),
                limitations=("No prior Daily State previous baseline snapshot is available.",),
            )
        )

        self.assertEqual(
            result.changed_since_last_review,
            ("Unavailable: no prior Today snapshot exists yet.",),
        )
        self.assertIn("no prior Today baseline", result.confidence)
        self.assertIn(
            "No prior Today snapshot is available for the previous baseline.",
            result.limitations,
        )

    def test_format_today_renders_required_sections(self) -> None:
        result = TodayResult(
            top_summary=("Today has one priority.", "Look first: RGTI — Near confirmation."),
            top_priorities=("RGTI — Near confirmation. Setup is near confirmation. Confidence: 60% - Medium confidence.",),
            changed_since_last_review=("RGTI: Near confirmation. Setup moved from developing.",),
            confidence="Current read: 60% - Medium confidence.",
            limitations=("Fallback candles affect the current setup read.",),
            advisory="Research context, not an instruction to trade.",
        )

        output = format_today(result)

        self.assertTrue(output.startswith("Answer: Today has one priority."))
        self.assertIn("\n\nTop priorities:", output)
        self.assertIn("\n\nChanged since last review:", output)
        self.assertIn("\n\nConfidence:", output)
        self.assertIn("\n\nLimitations:", output)
        self.assertIn("\n\nAdvisory:", output)

    def test_formatter_preserves_confidence_limitations_and_advisory(self) -> None:
        result = analyze_today_from_state(
            _state_result(
                confidence_caps=("baseline_unavailable", "analysis:fallback_candles"),
                limitations=(
                    "No prior Daily State previous baseline snapshot is available.",
                    "Daily Attention analysis used fallback candles.",
                ),
            )
        )

        output = format_today(result)

        self.assertIn("no prior Today baseline", output)
        self.assertIn("candle data comes from fallback or historical sources", output)
        self.assertIn("No prior Today snapshot is available for the previous baseline.", output)
        self.assertIn("current attention scan analysis used fallback candles.", output)
        self.assertIn("Research context, not an instruction to trade.", output)

    def test_stale_portfolio_context_cap_is_visible(self) -> None:
        result = analyze_today_from_state(
            _state_result(
                confidence_caps=("portfolio_context_stale",),
                limitations=(
                    "Portfolio context is based on a previously captured holdings snapshot.",
                ),
            )
        )

        output = format_today(result)

        self.assertIn("data is stale", output)
        self.assertIn(
            "Portfolio context is based on a previously captured holdings snapshot.",
            output,
        )

    def test_formatter_is_deterministic(self) -> None:
        result = analyze_today_from_state(_state_result())

        self.assertEqual(format_today(result), format_today(result))

    def test_today_session_cache_reuses_warm_entry(self) -> None:
        now = datetime(2026, 6, 29, 14, 0, tzinfo=UTC)
        cache = TodaySessionCache(clock=lambda: now)
        result = _today_result()

        cache.store(("session",), result)
        lookup = cache.get(("session",))

        self.assertTrue(lookup.warm)
        self.assertIs(lookup.result, result)
        self.assertEqual(lookup.age_minutes, 0)

    def test_today_session_cache_marks_stale_after_regular_ttl(self) -> None:
        current = datetime(2026, 6, 29, 14, 0, tzinfo=UTC)
        cache = TodaySessionCache(clock=lambda: current)
        cache.store(("session",), _today_result())
        current = current + timedelta(minutes=6)

        lookup = cache.get(("session",))

        self.assertTrue(lookup.stale)
        self.assertEqual(lookup.age_minutes, 6)
        self.assertIn("older than", lookup.stale_reason)

    def test_today_session_cache_does_not_persist_across_instances(self) -> None:
        now = datetime(2026, 6, 29, 14, 0, tzinfo=UTC)
        first = TodaySessionCache(clock=lambda: now)
        second = TodaySessionCache(clock=lambda: now)

        first.store(("session",), _today_result())

        self.assertTrue(first.get(("session",)).warm)
        self.assertEqual(second.get(("session",)).state, "missing")

    def test_session_disclosure_wording(self) -> None:
        output = format_today_with_disclosure(
            _today_result(),
            "Using Today state from 2 minutes ago.",
        )

        self.assertTrue(output.startswith("Answer: Using Today state from 2 minutes ago."))

    def test_followup_why_top_rank_first_explains_rank_one(self) -> None:
        output = format_today_follow_up(
            _today_result(),
            "Why DRAM first?",
            "Using Today state from 0 minutes ago.",
        )

        self.assertTrue(output.startswith("Answer: Using Today state from 0 minutes ago."))
        self.assertIn("DRAM is #1 because it is near confirmation", output)
        self.assertIn("\n\nEvidence: DRAM", output)
        self.assertIn("\n\nConfidence:", output)
        self.assertIn("\n\nLimitations:", output)
        self.assertIn("\n\nAdvisory:", output)
        self.assertNotIn("\n\nTop priorities:", output)
        self.assertNotIn("\n\nChanged since last review:", output)

    def test_followup_why_second_rank_first_names_actual_first(self) -> None:
        output = format_today_follow_up(
            _today_result(
                top_priorities=(
                    "MNTS — Portfolio attention. Existing portfolio context marks this as attention-worthy. Confidence: 47% - Medium confidence.",
                    "DRAM — Developing setup. Setup is developing but confirmation is incomplete. Confidence: 58% - Medium confidence.",
                    "MRVL — Data-limited. Current setup interpretation is data-limited. Confidence: 59% - Medium confidence.",
                )
            ),
            "Why DRAM first?",
            "Using Today state from 0 minutes ago.",
        )

        self.assertIn(
            "DRAM is not first right now; MNTS is #1. DRAM is currently #2 because it is developing setup",
            output,
        )
        self.assertIn("confirmation is incomplete", output)
        self.assertNotIn("DRAM is #1", output)
        self.assertNotIn("\n\nTop priorities:", output)

    def test_followup_why_unknown_symbol_fails_closed_from_cache(self) -> None:
        output = format_today_follow_up(
            _today_result(),
            "Why QBTS first?",
            "Using Today state from 0 minutes ago.",
        )

        self.assertIn("QBTS is not currently in the top Today priorities.", output)
        self.assertIn("Current top Today priorities: DRAM.", output)
        self.assertNotIn("\n\nTop priorities:", output)

    def test_followup_natural_first_references_resolve_to_top_priority(self) -> None:
        for question in (
            "Why first?",
            "Why the first symbol?",
            "Why the top one?",
            "Why is it first?",
            "Why should I look there first?",
            "Why is that first?",
            "Why this one?",
            "Explain the first priority.",
            "Tell me more about the first one.",
        ):
            with self.subTest(question=question):
                output = format_today_follow_up(
                    _today_result(),
                    question,
                    "Using Today state from 0 minutes ago.",
                )

                self.assertIn("DRAM is #1 because it is near confirmation", output)
                self.assertIn("\n\nEvidence: DRAM", output)
                self.assertIn("\n\nConfidence:", output)
                self.assertIn("\n\nLimitations:", output)
                self.assertIn("\n\nAdvisory:", output)
                self.assertNotIn("THE is not currently", output)
                self.assertNotIn("\n\nTop priorities:", output)

    def test_followup_natural_second_and_third_references_resolve_by_rank(self) -> None:
        result = _today_result(
            top_priorities=(
                "DRAM — Developing setup. Setup is developing but confirmation is incomplete. Confidence: 58% - Medium confidence.",
                "MNTS — Data-limited. Current setup interpretation is data-limited. Confidence: 16% - Low confidence.",
                "MRVL — Failed setup. Setup is classified as failed from existing setup evidence. Confidence: 35% - Low confidence.",
            )
        )

        second_cases = ("Why the second one?", "Explain number two.")
        third_cases = ("Why the third one?", "Tell me more about #3.")
        for question in second_cases:
            with self.subTest(question=question):
                output = format_today_follow_up(
                    result,
                    question,
                    "Using Today state from 0 minutes ago.",
                )
                self.assertIn("MNTS is #2 because it is data-limited", output)
                self.assertIn("Evidence: MNTS", output)

        for question in third_cases:
            with self.subTest(question=question):
                output = format_today_follow_up(
                    result,
                    question,
                    "Using Today state from 0 minutes ago.",
                )
                self.assertIn("MRVL is #3 because it is failed setup", output)
                self.assertIn("Evidence: MRVL", output)

    def test_followup_unknown_ordinal_fails_closed_from_cache(self) -> None:
        output = format_today_follow_up(
            _today_result(),
            "Why the fourth one?",
            "Using Today state from 0 minutes ago.",
        )

        self.assertIn(
            "There is no current Today priority matching that reference.",
            output,
        )
        self.assertIn("Current top Today priorities: DRAM.", output)
        self.assertIn("Research context, not an instruction to trade.", output)

    def test_followup_recheck_returns_compact_review_list(self) -> None:
        output = format_today_follow_up(
            _today_result(),
            "What should I recheck?",
            "Using Today state from 0 minutes ago.",
        )

        self.assertIn("\n\nRecheck: DRAM", output)
        self.assertNotIn("\n\nTop priorities:", output)
        self.assertNotIn("\n\nChanged since last review:", output)

    def test_followup_confidence_caps_returns_confidence_only(self) -> None:
        result = _today_result(
            confidence=(
                "Current read: 40% - Low confidence. "
                "Confidence is limited mainly because:\n"
                "- candle data comes from fallback or historical sources\n"
                "- data is stale (confidence cap: 45%)"
            )
        )

        output = format_today_follow_up(
            result,
            "Show confidence caps.",
            "Using Today state from 0 minutes ago.",
        )

        self.assertIn("\n\nConfidence:", output)
        self.assertIn("Confidence is limited mainly because:", output)
        self.assertNotIn("\n\nTop priorities:", output)
        self.assertNotIn("\n\nLimitations:", output)
        self.assertNotIn("\n\nChanged since last review:", output)

    def test_followup_explain_limitations_returns_limitations_only(self) -> None:
        result = _today_result(
            limitations=(
                "Daily State baseline was unavailable.",
                "MV-TIC setup read used fallback candles.",
            )
        )

        output = format_today_follow_up(
            result,
            "Explain the limitations.",
            "Using Today state from 0 minutes ago.",
        )

        self.assertIn("\n\nLimitations:", output)
        self.assertIn("Today baseline was unavailable.", output)
        self.assertIn("setup read used fallback candles.", output)
        self.assertNotIn("Daily State", output)
        self.assertNotIn("MV-TIC", output)
        self.assertNotIn("\n\nTop priorities:", output)
        self.assertNotIn("\n\nConfidence:", output)

    def test_followup_changed_returns_changed_section_only(self) -> None:
        output = format_today_follow_up(
            _today_result(
                changed_since_last_review=(
                    "DRAM: Data recovered. Setup read is less data-limited.",
                )
            ),
            "What changed?",
            "Using Today state from 0 minutes ago.",
        )

        self.assertIn("\n\nChanged since last review:", output)
        self.assertIn("DRAM: Data recovered.", output)
        self.assertNotIn("\n\nTop priorities:", output)

    def test_followup_show_top_priorities_returns_priorities_only(self) -> None:
        output = format_today_follow_up(
            _today_result(),
            "Show top priorities again.",
            "Using Today state from 0 minutes ago.",
        )

        self.assertIn("\n\nTop priorities:", output)
        self.assertIn("DRAM", output)
        self.assertNotIn("\n\nChanged since last review:", output)

    def test_followup_data_limited_uses_cached_data_quality_details(self) -> None:
        result = _today_result(
            top_priorities=(
                "DRAM — Data-limited. Current setup interpretation is data-limited. Confidence: 27% - Low confidence.",
            ),
            limitations=(
                "Fallback candles affect the current setup read.",
                "Volume is unavailable.",
            ),
        )

        output = format_today_follow_up(
            result,
            "What is data-limited?",
            "Using Today state from 0 minutes ago.",
        )

        self.assertIn("\n\nData limited:", output)
        self.assertIn("DRAM", output)
        self.assertIn("Fallback candles", output)
        self.assertNotIn("\n\nTop priorities:", output)

    def test_followup_output_has_no_internal_engine_names_or_action_wording(self) -> None:
        result = _today_result(
            confidence="Current read: 45% - Low confidence. MV-TIC cap applied.",
            limitations=(
                "PI-1 context is unavailable.",
                "PI-2 baseline is unavailable.",
                "PI-3 review is unavailable.",
                "Daily Attention analysis used fallback candles.",
                "Daily State comparison is unavailable.",
            ),
        )

        output = format_today_follow_up(
            result,
            "Why DRAM first?",
            "Using Today state from 0 minutes ago.",
        )

        for internal_name in ("PI-1", "PI-2", "PI-3", "MV-TIC", "Daily Attention", "Daily State"):
            self.assertNotIn(internal_name, output)
        for forbidden in ("buy", "sell", "add to", "trim", "enter here", "exit here", "stop-loss", "take-profit"):
            self.assertNotIn(forbidden, output.lower())
        self.assertIn("Research context, not an instruction to trade.", output)

    def test_stale_session_output_fails_closed(self) -> None:
        output = format_stale_today_session(7)

        self.assertIn("Today state is stale (7 minutes old).", output)
        self.assertIn("Refresh Today for the latest state.", output)

    def test_today_module_has_no_provider_or_router_imports(self) -> None:
        tree = ast.parse(inspect.getsource(today_module))
        imported = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.append(node.module)

        forbidden = (
            "ai_market_workstation.analysis",
            "ai_market_workstation.cli",
            "ai_market_workstation.interaction",
            "ai_market_workstation.mcp_server",
            "ai_market_workstation.router",
            "ai_market_workstation.providers",
        )
        self.assertFalse(
            any(
                name == blocked or name.startswith(f"{blocked}.")
                for name in imported
                for blocked in forbidden
            )
        )


def analyze_today_from_state(state_result: DailyStateResult) -> TodayResult:
    with patch.object(
        today_module,
        "analyze_daily_state",
        return_value=state_result,
    ):
        return analyze_today("Today", object())


def _today_result(
    *,
    top_priorities: tuple[str, ...] | None = None,
    changed_since_last_review: tuple[str, ...] | None = None,
    confidence: str = "Current read: 60% - Medium confidence.",
    limitations: tuple[str, ...] = ("Fallback candles affect the current setup read.",),
) -> TodayResult:
    return TodayResult(
        top_summary=("Today has one priority.", "Look first: DRAM — Near confirmation."),
        top_priorities=top_priorities or (
            "DRAM — Near confirmation. Setup is near confirmation. "
            "Confidence: 60% - Medium confidence.",
        ),
        changed_since_last_review=changed_since_last_review or (
            "No material change detected since the last comparable review.",
        ),
        confidence=confidence,
        limitations=limitations,
        advisory="Research context, not an instruction to trade.",
    )


def _state_result(
    *,
    available: bool = True,
    current_snapshot: DailyStateSnapshot | None = None,
    baseline_snapshot: DailyStateSnapshot | None | object = object(),
    transitions: tuple[DailyStateTransition, ...] = (),
    confidence: int = 55,
    confidence_caps: tuple[str, ...] = (),
    limitations: tuple[str, ...] = (),
) -> DailyStateResult:
    current = current_snapshot or _snapshot(
        _symbol("RGTI", attention_lane=AttentionLane.NEAR_CONFIRMATION),
        _symbol("DRAM", attention_lane=AttentionLane.PORTFOLIO_ATTENTION),
    )
    if baseline_snapshot is None:
        baseline = None
    elif isinstance(baseline_snapshot, DailyStateSnapshot):
        baseline = baseline_snapshot
    else:
        baseline = _snapshot(
            _symbol("RGTI", attention_lane=AttentionLane.DEVELOPING_SETUP),
            _symbol("DRAM", attention_lane=AttentionLane.DATA_LIMITED),
            snapshot_id=1,
        )
    return DailyStateResult(
        question="Today",
        available=available,
        current_snapshot=current,
        baseline_snapshot=baseline,
        transitions=transitions,
        answer="Daily State compared current Daily Attention with the previous baseline.",
        confidence=confidence,
        confidence_caps=confidence_caps,
        limitations=limitations,
    )


def _snapshot(
    *symbols: DailyStateSymbolSnapshot,
    snapshot_id: int = 2,
    available: bool = True,
) -> DailyStateSnapshot:
    return DailyStateSnapshot(
        snapshot_id=snapshot_id,
        question="Today",
        scope_symbols=tuple(symbol.symbol for symbol in symbols),
        enabled_watchlists=(),
        captured_at_utc="2026-06-29T13:30:00Z",
        captured_at_israel="2026-06-29T16:30:00+03:00",
        market_date_et="2026-06-29",
        market_session="regular",
        available=available,
        symbols=symbols,
        limitations=(),
    )


def _symbol(
    symbol: str = "RGTI",
    *,
    attention_lane: AttentionLane = AttentionLane.NEAR_CONFIRMATION,
    setup_status: SetupStatus = SetupStatus.PENDING_CONFIRMATION,
    confidence_score: int | None = 60,
    confidence_band: str = "Medium confidence",
) -> DailyStateSymbolSnapshot:
    return DailyStateSymbolSnapshot(
        symbol=symbol,
        sources=("portfolio",),
        attention_lane=attention_lane,
        setup_kind=SetupKind.RECLAIM,
        setup_status=setup_status,
        confidence_score=confidence_score,
        confidence_band=confidence_band,
        confidence_caps=(),
        support_anchor_price=10.0,
        support_anchor_quality="usable",
        resistance_anchor_price=12.0,
        resistance_anchor_quality="usable",
        invalidation_available=True,
        volume_state=VolumeState.ALIGNED,
        catalyst_kind=CatalystKind.NONE_FOUND,
        session_state="regular",
        limitations=(),
        provider_provenance=("candles:mock:delayed",),
        captured_at_utc="2026-06-29T13:30:00Z",
        captured_at_israel="2026-06-29T16:30:00+03:00",
        market_date_et="2026-06-29",
        market_session="regular",
    )


def _transition(
    transition_type: DailyStateTransitionType,
    *,
    symbol: str = "RGTI",
) -> DailyStateTransition:
    return DailyStateTransition(
        symbol=symbol,
        transition_type=transition_type,
        previous_lane=AttentionLane.DEVELOPING_SETUP,
        current_lane=AttentionLane.NEAR_CONFIRMATION,
        previous_setup_status=SetupStatus.DEVELOPING,
        current_setup_status=SetupStatus.PENDING_CONFIRMATION,
        previous_confidence_score=50,
        current_confidence_score=60,
        evidence=("Setup moved from developing to pending confirmation.",),
        confidence=60,
        confidence_caps=(),
        limitations=(),
    )
