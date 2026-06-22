from __future__ import annotations

import sys
import unittest
from dataclasses import FrozenInstanceError, fields
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_market_workstation.models import (  # noqa: E402
    CostTier,
    DataStatus,
    Freshness,
    ProviderCapability,
    ProviderResult,
)
from ai_market_workstation.trade_intel import (  # noqa: E402
    BreakValidation,
    CatalystClassification,
    CatalystKind,
    ConfidenceCap,
    InvalidationCondition,
    SessionContext,
    SetupClassification,
    SetupDirection,
    SetupKind,
    SetupStatus,
    SetupStructure,
    TradeIntelConfidence,
    TradeIntelContext,
    TradeIntelRequest,
    TradeIntelResult,
    VolumeConfirmation,
    VolumeState,
)


def _unavailable_result(capability: ProviderCapability) -> ProviderResult:
    return ProviderResult(
        provider="fixture",
        capability=capability,
        data=None,
        timestamp=None,
        freshness=Freshness.UNAVAILABLE,
        latency_ms=0,
        cost_tier=CostTier.CACHE,
        cached=False,
        errors=("Unavailable in fixture.",),
    )


def _data_status() -> DataStatus:
    return DataStatus(
        price=_unavailable_result(ProviderCapability.QUOTE),
        news=_unavailable_result(ProviderCapability.NEWS),
        volume_reliable=False,
    )


class SetupCombinationTests(unittest.TestCase):
    def test_none_pairs_with_no_clear_setup(self) -> None:
        setup = SetupClassification(
            kind=SetupKind.NONE,
            status=SetupStatus.NO_CLEAR_SETUP,
            direction=SetupDirection.NEUTRAL,
        )
        self.assertIs(setup.status, SetupStatus.NO_CLEAR_SETUP)

    def test_none_pairs_with_unavailable(self) -> None:
        setup = SetupClassification(
            kind=SetupKind.NONE,
            status=SetupStatus.UNAVAILABLE,
            direction=SetupDirection.UNAVAILABLE,
        )
        self.assertIs(setup.status, SetupStatus.UNAVAILABLE)

    def test_none_rejects_active_setup_statuses(self) -> None:
        for status in (
            SetupStatus.DEVELOPING,
            SetupStatus.PENDING_CONFIRMATION,
            SetupStatus.CONFIRMED,
            SetupStatus.FAILED,
        ):
            with self.subTest(status=status):
                with self.assertRaises(ValueError):
                    SetupClassification(
                        kind=SetupKind.NONE,
                        status=status,
                        direction=SetupDirection.NEUTRAL,
                    )

    def test_non_none_kinds_reject_no_clear_setup(self) -> None:
        for kind in (
            SetupKind.BREAKOUT,
            SetupKind.BREAKDOWN,
            SetupKind.RECLAIM,
            SetupKind.PULLBACK,
            SetupKind.RANGE,
        ):
            with self.subTest(kind=kind):
                with self.assertRaises(ValueError):
                    SetupClassification(
                        kind=kind,
                        status=SetupStatus.NO_CLEAR_SETUP,
                        direction=SetupDirection.BULLISH,
                    )

    def test_unavailable_pairs_only_with_none(self) -> None:
        for kind in (
            SetupKind.BREAKOUT,
            SetupKind.BREAKDOWN,
            SetupKind.RECLAIM,
            SetupKind.PULLBACK,
            SetupKind.RANGE,
        ):
            with self.subTest(kind=kind):
                with self.assertRaises(ValueError):
                    SetupClassification(
                        kind=kind,
                        status=SetupStatus.UNAVAILABLE,
                        direction=SetupDirection.UNAVAILABLE,
                    )

    def test_pending_confirmed_and_failed_require_non_none_kind(self) -> None:
        for kind in (
            SetupKind.BREAKOUT,
            SetupKind.BREAKDOWN,
            SetupKind.RECLAIM,
            SetupKind.PULLBACK,
            SetupKind.RANGE,
        ):
            for status in (
                SetupStatus.PENDING_CONFIRMATION,
                SetupStatus.CONFIRMED,
                SetupStatus.FAILED,
            ):
                with self.subTest(kind=kind, status=status):
                    setup = SetupClassification(
                        kind=kind,
                        status=status,
                        direction=SetupDirection.BULLISH,
                    )
                    self.assertIs(setup.kind, kind)
                    self.assertIs(setup.status, status)

    def test_no_separate_no_clear_setup_kind_exists(self) -> None:
        self.assertNotIn("NO_CLEAR_SETUP", SetupKind.__members__)


class TradeIntelContractTests(unittest.TestCase):
    def test_contract_is_frozen(self) -> None:
        request = TradeIntelRequest(symbol="INTC", question="Is there a setup?")
        with self.assertRaises(FrozenInstanceError):
            request.symbol = "MU"  # type: ignore[misc]

    def test_setup_structure_contract_is_frozen_and_lean(self) -> None:
        setup = SetupClassification(
            kind=SetupKind.NONE,
            status=SetupStatus.NO_CLEAR_SETUP,
            direction=SetupDirection.NEUTRAL,
        )
        structure = SetupStructure(
            setup=setup,
            support_anchor=None,
            resistance_anchor=None,
            invalidation=InvalidationCondition(
                anchor_price=None,
                condition="Invalidation unavailable.",
                timeframe="unavailable",
                derivation="unavailable",
            ),
            confirmation_needed=("No setup-specific confirmation is available.",),
        )
        with self.assertRaises(FrozenInstanceError):
            structure.confirmation_needed = ()  # type: ignore[misc]

        field_names = {item.name for item in fields(SetupStructure)}
        self.assertEqual(
            field_names,
            {
                "setup",
                "support_anchor",
                "resistance_anchor",
                "invalidation",
                "confirmation_needed",
                "limitations",
            },
        )

    def test_trade_intel_context_rejects_mismatched_setup(self) -> None:
        setup = SetupClassification(
            kind=SetupKind.NONE,
            status=SetupStatus.NO_CLEAR_SETUP,
            direction=SetupDirection.NEUTRAL,
        )
        other_setup = SetupClassification(
            kind=SetupKind.RANGE,
            status=SetupStatus.DEVELOPING,
            direction=SetupDirection.NEUTRAL,
        )
        structure = SetupStructure(
            setup=other_setup,
            support_anchor=None,
            resistance_anchor=None,
            invalidation=InvalidationCondition(
                anchor_price=None,
                condition="Unavailable.",
                timeframe="unavailable",
                derivation="unavailable",
            ),
            confirmation_needed=(),
        )
        with self.assertRaises(ValueError):
            TradeIntelContext(
                setup=setup,
                structure=structure,
                volume_confirmation=VolumeConfirmation(
                    state=VolumeState.UNAVAILABLE,
                    relative_volume=None,
                    relative_volume_required=1.5,
                    direction_aligned=None,
                    reliable=False,
                ),
                catalyst=CatalystClassification(
                    kind=CatalystKind.UNAVAILABLE,
                    latest_age_hours=None,
                ),
                session_context=SessionContext(
                    current_session="unavailable",
                    premarket_detected=None,
                    after_hours_detected=None,
                    premarket_change_pct=None,
                    abnormal_move=None,
                    overnight_support=None,
                    overnight_resistance=None,
                    anchor_overlap=None,
                ),
                confidence=TradeIntelConfidence(
                    base_score=0,
                    final_score=0,
                    band="Low confidence",
                ),
            )

    def test_result_contains_only_mv_tic_fields(self) -> None:
        result_field_names = {item.name for item in fields(TradeIntelResult)}
        required = {
            "request",
            "symbol",
            "setup",
            "support_anchor",
            "resistance_anchor",
            "break_validation",
            "volume_confirmation",
            "catalyst",
            "session_context",
            "confirmation_needed",
            "invalidation",
            "confidence",
            "data_status",
            "limitations",
            "advisory_note",
        }
        excluded = {
            "entry_zone",
            "target",
            "risk_reward",
            "management",
            "monitoring",
            "exit_conditions",
            "priority",
            "history",
            "portfolio_ranking",
            "setup_score",
        }
        self.assertEqual(result_field_names, required)
        self.assertTrue(result_field_names.isdisjoint(excluded))

    def test_catalyst_unavailable_is_distinct_from_none_found(self) -> None:
        self.assertIsNot(CatalystKind.UNAVAILABLE, CatalystKind.NONE_FOUND)
        self.assertNotEqual(CatalystKind.UNAVAILABLE.value, CatalystKind.NONE_FOUND.value)

    def test_unavailable_result_does_not_invent_values(self) -> None:
        request = TradeIntelRequest(symbol="INTC")
        setup = SetupClassification(
            kind=SetupKind.NONE,
            status=SetupStatus.UNAVAILABLE,
            direction=SetupDirection.UNAVAILABLE,
            limitations=("Primary candle data unavailable.",),
        )
        result = TradeIntelResult(
            request=request,
            symbol="INTC",
            setup=setup,
            support_anchor=None,
            resistance_anchor=None,
            break_validation=BreakValidation(
                direction=SetupDirection.UNAVAILABLE,
                anchor=None,
                status=SetupStatus.UNAVAILABLE,
                closed_through=None,
                held_through=None,
                failed_pattern=None,
                limitations=("Break validation unavailable.",),
            ),
            volume_confirmation=VolumeConfirmation(
                state=VolumeState.UNAVAILABLE,
                relative_volume=None,
                relative_volume_required=1.5,
                direction_aligned=None,
                reliable=False,
                limitations=("Volume unavailable.",),
            ),
            catalyst=CatalystClassification(
                kind=CatalystKind.UNAVAILABLE,
                latest_age_hours=None,
                limitations=("News unavailable.",),
            ),
            session_context=SessionContext(
                current_session="unavailable",
                premarket_detected=False,
                after_hours_detected=False,
                premarket_change_pct=None,
                abnormal_move=None,
                overnight_support=None,
                overnight_resistance=None,
                anchor_overlap=None,
                limitations=("Session context unavailable.",),
            ),
            confirmation_needed=(),
            invalidation=InvalidationCondition(
                anchor_price=None,
                condition="Unavailable because no setup thesis was established.",
                timeframe="unavailable",
                derivation="unavailable",
                limitations=("No usable anchor.",),
            ),
            confidence=TradeIntelConfidence(
                base_score=40,
                final_score=40,
                band="Low confidence",
                caps_applied=(ConfidenceCap(40, "Primary candles unavailable."),),
                reason="Insufficient data for setup classification.",
            ),
            data_status=_data_status(),
            limitations=("MV-TIC failed closed.",),
        )

        self.assertIsNone(result.support_anchor)
        self.assertIsNone(result.resistance_anchor)
        self.assertIsNone(result.invalidation.anchor_price)
        self.assertIs(result.setup.kind, SetupKind.NONE)
        self.assertIs(result.setup.status, SetupStatus.UNAVAILABLE)


if __name__ == "__main__":
    unittest.main()
