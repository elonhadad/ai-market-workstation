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
            "No prior Today previous baseline snapshot is available.",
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
        self.assertIn("analysis fallback candles", output)
        self.assertIn("No prior Today previous baseline snapshot is available.", output)
        self.assertIn("current attention scan analysis used fallback candles.", output)
        self.assertIn("Research context, not an instruction to trade.", output)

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


def _today_result() -> TodayResult:
    return TodayResult(
        top_summary=("Today has one priority.", "Look first: DRAM — Near confirmation."),
        top_priorities=(
            "DRAM — Near confirmation. Setup is near confirmation. Confidence: 60% - Medium confidence.",
        ),
        changed_since_last_review=("No material change detected since the last comparable review.",),
        confidence="Current read: 60% - Medium confidence.",
        limitations=("Fallback candles affect the current setup read.",),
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
