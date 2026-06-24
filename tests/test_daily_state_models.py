from __future__ import annotations

import unittest
from dataclasses import FrozenInstanceError, fields, is_dataclass

from ai_market_workstation.daily_attention import AttentionLane
from ai_market_workstation.daily_state import (
    DAILY_STATE_TRANSITION_PRIORITY,
    DailyStateResult,
    DailyStateSnapshot,
    DailyStateSymbolSnapshot,
    DailyStateTransition,
    DailyStateTransitionType,
)
from ai_market_workstation.trade_intel import (
    CatalystKind,
    SetupKind,
    SetupStatus,
    VolumeState,
)


def _symbol_snapshot(symbol: str = "RGTI") -> DailyStateSymbolSnapshot:
    return DailyStateSymbolSnapshot(
        symbol=symbol,
        sources=("portfolio", "watchlist:focus"),
        attention_lane=AttentionLane.NEAR_CONFIRMATION,
        setup_kind=SetupKind.BREAKOUT,
        setup_status=SetupStatus.PENDING_CONFIRMATION,
        confidence_score=64,
        confidence_band="Medium confidence",
        confidence_caps=("stale_price:70",),
        support_anchor_price=10.25,
        support_anchor_quality="usable",
        resistance_anchor_price=12.0,
        resistance_anchor_quality="strong",
        invalidation_available=True,
        volume_state=VolumeState.ALIGNED,
        catalyst_kind=CatalystKind.COMPANY_SPECIFIC,
        session_state="regular",
        limitations=("Candles are from a fallback provider.",),
        provider_provenance=(
            "quote:ibkr:recent_cache",
            "candles:yahoo:historical_only",
        ),
        captured_at_utc="2026-06-24T13:30:00Z",
        captured_at_israel="2026-06-24T16:30:00+03:00",
        market_date_et="2026-06-24",
        market_session="regular",
    )


def _snapshot(snapshot_id: int | None = 1) -> DailyStateSnapshot:
    symbol_state = _symbol_snapshot()
    return DailyStateSnapshot(
        snapshot_id=snapshot_id,
        question="What deserves my attention today?",
        scope_symbols=(symbol_state.symbol,),
        enabled_watchlists=("focus",),
        captured_at_utc=symbol_state.captured_at_utc,
        captured_at_israel=symbol_state.captured_at_israel,
        market_date_et=symbol_state.market_date_et,
        market_session=symbol_state.market_session,
        available=True,
        symbols=(symbol_state,),
        limitations=("Fixture limitation.",),
    )


class DailyStateDataContractTests(unittest.TestCase):
    def test_transition_enum_matches_approved_contract(self) -> None:
        self.assertEqual(
            tuple(item.value for item in DailyStateTransitionType),
            (
                "newly_data_limited",
                "failed",
                "no_longer_data_limited",
                "revived",
                "near_confirmation",
                "weaker",
                "stronger",
                "unchanged",
            ),
        )

    def test_transition_priority_matches_approved_contract(self) -> None:
        self.assertEqual(
            DAILY_STATE_TRANSITION_PRIORITY,
            (
                DailyStateTransitionType.NEWLY_DATA_LIMITED,
                DailyStateTransitionType.FAILED,
                DailyStateTransitionType.NO_LONGER_DATA_LIMITED,
                DailyStateTransitionType.REVIVED,
                DailyStateTransitionType.NEAR_CONFIRMATION,
                DailyStateTransitionType.WEAKER,
                DailyStateTransitionType.STRONGER,
                DailyStateTransitionType.UNCHANGED,
            ),
        )

    def test_symbol_snapshot_contains_required_persisted_state(self) -> None:
        self.assertEqual(
            {field.name for field in fields(DailyStateSymbolSnapshot)},
            {
                "symbol",
                "sources",
                "attention_lane",
                "setup_kind",
                "setup_status",
                "confidence_score",
                "confidence_band",
                "confidence_caps",
                "support_anchor_price",
                "support_anchor_quality",
                "resistance_anchor_price",
                "resistance_anchor_quality",
                "invalidation_available",
                "volume_state",
                "catalyst_kind",
                "session_state",
                "limitations",
                "provider_provenance",
                "captured_at_utc",
                "captured_at_israel",
                "market_date_et",
                "market_session",
            },
        )

    def test_snapshot_contains_scope_time_availability_and_symbols(self) -> None:
        self.assertEqual(
            {field.name for field in fields(DailyStateSnapshot)},
            {
                "snapshot_id",
                "question",
                "scope_symbols",
                "enabled_watchlists",
                "captured_at_utc",
                "captured_at_israel",
                "market_date_et",
                "market_session",
                "available",
                "symbols",
                "limitations",
            },
        )

    def test_transition_contract_contains_one_primary_transition(self) -> None:
        self.assertEqual(
            {field.name for field in fields(DailyStateTransition)},
            {
                "symbol",
                "transition_type",
                "previous_lane",
                "current_lane",
                "previous_setup_status",
                "current_setup_status",
                "previous_confidence_score",
                "current_confidence_score",
                "evidence",
                "confidence",
                "confidence_caps",
                "limitations",
            },
        )

    def test_result_preserves_baseline_current_confidence_and_limitations(self) -> None:
        self.assertEqual(
            {field.name for field in fields(DailyStateResult)},
            {
                "question",
                "available",
                "current_snapshot",
                "baseline_snapshot",
                "transitions",
                "answer",
                "confidence",
                "confidence_caps",
                "limitations",
                "advisory_note",
            },
        )

    def test_contract_does_not_add_opportunity_or_recommendation_scores(self) -> None:
        prohibited = {
            "opportunity_score",
            "ranking_score",
            "trade_score",
            "buy_score",
            "recommendation_score",
        }
        all_field_names = {
            field.name
            for model in (
                DailyStateSymbolSnapshot,
                DailyStateSnapshot,
                DailyStateTransition,
                DailyStateResult,
            )
            for field in fields(model)
        }
        self.assertTrue(prohibited.isdisjoint(all_field_names))

    def test_phase_one_does_not_expose_engines_or_formatters(self) -> None:
        import ai_market_workstation.daily_state as daily_state

        self.assertFalse(hasattr(daily_state, "analyze_daily_state"))
        self.assertFalse(hasattr(daily_state, "compare_daily_state_snapshots"))
        self.assertFalse(hasattr(daily_state, "format_daily_state"))


class DailyStateModelTests(unittest.TestCase):
    def test_symbol_snapshot_preserves_required_values(self) -> None:
        state = _symbol_snapshot()

        self.assertEqual(state.symbol, "RGTI")
        self.assertEqual(state.sources, ("portfolio", "watchlist:focus"))
        self.assertIs(state.attention_lane, AttentionLane.NEAR_CONFIRMATION)
        self.assertIs(state.setup_kind, SetupKind.BREAKOUT)
        self.assertIs(state.setup_status, SetupStatus.PENDING_CONFIRMATION)
        self.assertEqual(state.confidence_caps, ("stale_price:70",))
        self.assertEqual(
            state.provider_provenance,
            ("quote:ibkr:recent_cache", "candles:yahoo:historical_only"),
        )

    def test_result_can_represent_fail_closed_unavailable_state(self) -> None:
        result = DailyStateResult(
            question="What changed?",
            available=False,
            current_snapshot=None,
            baseline_snapshot=None,
            transitions=(),
            answer="Daily State is unavailable because no baseline exists.",
            confidence=0,
            confidence_caps=("baseline_unavailable",),
            limitations=("No prior Daily State snapshot is available.",),
        )

        self.assertFalse(result.available)
        self.assertIsNone(result.current_snapshot)
        self.assertEqual(result.transitions, ())
        self.assertIn("baseline_unavailable", result.confidence_caps)

    def test_transition_preserves_previous_and_current_state(self) -> None:
        transition = DailyStateTransition(
            symbol="RGTI",
            transition_type=DailyStateTransitionType.NEAR_CONFIRMATION,
            previous_lane=AttentionLane.DEVELOPING_SETUP,
            current_lane=AttentionLane.NEAR_CONFIRMATION,
            previous_setup_status=SetupStatus.DEVELOPING,
            current_setup_status=SetupStatus.PENDING_CONFIRMATION,
            previous_confidence_score=55,
            current_confidence_score=64,
            evidence=("Setup moved from developing to pending confirmation.",),
            confidence=64,
            confidence_caps=("fallback_candles:75",),
            limitations=("Candles are from a fallback provider.",),
        )

        self.assertIs(
            transition.transition_type,
            DailyStateTransitionType.NEAR_CONFIRMATION,
        )
        self.assertIs(
            transition.previous_setup_status,
            SetupStatus.DEVELOPING,
        )
        self.assertIs(
            transition.current_setup_status,
            SetupStatus.PENDING_CONFIRMATION,
        )


class DailyStateImmutabilityTests(unittest.TestCase):
    def test_dataclasses_are_frozen(self) -> None:
        for model in (
            DailyStateSymbolSnapshot,
            DailyStateSnapshot,
            DailyStateTransition,
            DailyStateResult,
        ):
            self.assertTrue(is_dataclass(model))
            self.assertTrue(model.__dataclass_params__.frozen)

    def test_symbol_snapshot_is_immutable(self) -> None:
        state = _symbol_snapshot()

        with self.assertRaises(FrozenInstanceError):
            state.symbol = "QBTS"  # type: ignore[misc]

    def test_snapshot_is_immutable(self) -> None:
        snapshot = _snapshot()

        with self.assertRaises(FrozenInstanceError):
            snapshot.available = False  # type: ignore[misc]

    def test_transition_is_immutable(self) -> None:
        transition = DailyStateTransition(
            symbol="RGTI",
            transition_type=DailyStateTransitionType.UNCHANGED,
            previous_lane=AttentionLane.NEAR_CONFIRMATION,
            current_lane=AttentionLane.NEAR_CONFIRMATION,
            previous_setup_status=SetupStatus.PENDING_CONFIRMATION,
            current_setup_status=SetupStatus.PENDING_CONFIRMATION,
            previous_confidence_score=64,
            current_confidence_score=64,
            evidence=("No material Daily State transition was detected.",),
            confidence=64,
        )

        with self.assertRaises(FrozenInstanceError):
            transition.transition_type = DailyStateTransitionType.STRONGER  # type: ignore[misc]

    def test_result_is_immutable(self) -> None:
        result = DailyStateResult(
            question="What changed?",
            available=True,
            current_snapshot=_snapshot(2),
            baseline_snapshot=_snapshot(1),
            transitions=(),
            answer="No material Daily State transition was detected.",
            confidence=64,
        )

        with self.assertRaises(FrozenInstanceError):
            result.confidence = 80  # type: ignore[misc]


if __name__ == "__main__":
    unittest.main()
