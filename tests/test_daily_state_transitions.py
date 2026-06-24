from __future__ import annotations

import unittest

from ai_market_workstation.daily_attention import AttentionLane
from ai_market_workstation.daily_state import (
    DailyStateSnapshot,
    DailyStateSymbolSnapshot,
    DailyStateTransitionType,
    compare_daily_state_snapshots,
)
from ai_market_workstation.trade_intel import (
    CatalystKind,
    SetupKind,
    SetupStatus,
    VolumeState,
)


class DailyStateTransitionClassifierTests(unittest.TestCase):
    def test_newly_data_limited(self) -> None:
        transition = _single_transition(
            current=_symbol(
                attention_lane=AttentionLane.DATA_LIMITED,
                setup_kind=SetupKind.NONE,
                setup_status=SetupStatus.UNAVAILABLE,
                confidence_score=None,
                confidence_band="unavailable",
            ),
            baseline=_symbol(),
        )

        self.assertIs(transition.transition_type, DailyStateTransitionType.NEWLY_DATA_LIMITED)

    def test_failed(self) -> None:
        transition = _single_transition(
            current=_symbol(
                attention_lane=AttentionLane.FAILED_SETUP,
                setup_status=SetupStatus.FAILED,
                confidence_score=54,
            ),
            baseline=_symbol(setup_status=SetupStatus.PENDING_CONFIRMATION),
        )

        self.assertIs(transition.transition_type, DailyStateTransitionType.FAILED)
        self.assertEqual(len((transition,)), 1)

    def test_no_longer_data_limited(self) -> None:
        transition = _single_transition(
            current=_symbol(setup_status=SetupStatus.PENDING_CONFIRMATION),
            baseline=_symbol(
                attention_lane=AttentionLane.DATA_LIMITED,
                setup_kind=SetupKind.NONE,
                setup_status=SetupStatus.UNAVAILABLE,
                confidence_score=None,
                confidence_band="unavailable",
            ),
        )

        self.assertIs(transition.transition_type, DailyStateTransitionType.NO_LONGER_DATA_LIMITED)

    def test_revived(self) -> None:
        transition = _single_transition(
            current=_symbol(setup_status=SetupStatus.DEVELOPING),
            baseline=_symbol(
                attention_lane=AttentionLane.FAILED_SETUP,
                setup_status=SetupStatus.FAILED,
            ),
        )

        self.assertIs(transition.transition_type, DailyStateTransitionType.REVIVED)

    def test_near_confirmation(self) -> None:
        transition = _single_transition(
            current=_symbol(
                attention_lane=AttentionLane.NEAR_CONFIRMATION,
                setup_status=SetupStatus.PENDING_CONFIRMATION,
            ),
            baseline=_symbol(
                attention_lane=AttentionLane.DEVELOPING_SETUP,
                setup_status=SetupStatus.DEVELOPING,
            ),
        )

        self.assertIs(transition.transition_type, DailyStateTransitionType.NEAR_CONFIRMATION)

    def test_weaker(self) -> None:
        transition = _single_transition(
            current=_symbol(setup_status=SetupStatus.DEVELOPING),
            baseline=_symbol(setup_status=SetupStatus.PENDING_CONFIRMATION),
        )

        self.assertIs(transition.transition_type, DailyStateTransitionType.WEAKER)

    def test_stronger(self) -> None:
        transition = _single_transition(
            current=_symbol(setup_status=SetupStatus.CONFIRMED),
            baseline=_symbol(setup_status=SetupStatus.PENDING_CONFIRMATION),
        )

        self.assertIs(transition.transition_type, DailyStateTransitionType.STRONGER)

    def test_unchanged(self) -> None:
        transition = _single_transition(current=_symbol(), baseline=_symbol())

        self.assertIs(transition.transition_type, DailyStateTransitionType.UNCHANGED)

    def test_confidence_plus_three_is_ignored(self) -> None:
        transition = _single_transition(
            current=_symbol(confidence_score=63),
            baseline=_symbol(confidence_score=60),
        )

        self.assertIs(transition.transition_type, DailyStateTransitionType.UNCHANGED)

    def test_confidence_plus_ten_is_material(self) -> None:
        transition = _single_transition(
            current=_symbol(confidence_score=70),
            baseline=_symbol(confidence_score=60),
        )

        self.assertIs(transition.transition_type, DailyStateTransitionType.STRONGER)
        self.assertIn("Confidence score rose by 10 points.", transition.evidence)

    def test_confidence_band_change_is_material(self) -> None:
        transition = _single_transition(
            current=_symbol(confidence_score=60, confidence_band="Medium confidence"),
            baseline=_symbol(confidence_score=60, confidence_band="Low confidence"),
        )

        self.assertIs(transition.transition_type, DailyStateTransitionType.STRONGER)

    def test_anchor_quality_change_is_material(self) -> None:
        transition = _single_transition(
            current=_symbol(support_anchor_quality="usable"),
            baseline=_symbol(support_anchor_quality="weak"),
        )

        self.assertIs(transition.transition_type, DailyStateTransitionType.STRONGER)
        self.assertIn(
            "Support anchor quality improved from weak to usable.",
            transition.evidence,
        )

    def test_anchor_price_movement_is_ignored(self) -> None:
        transition = _single_transition(
            current=_symbol(support_anchor_price=11.0, resistance_anchor_price=13.0),
            baseline=_symbol(support_anchor_price=10.0, resistance_anchor_price=12.0),
        )

        self.assertIs(transition.transition_type, DailyStateTransitionType.UNCHANGED)

    def test_catalyst_kind_alone_is_ignored(self) -> None:
        transition = _single_transition(
            current=_symbol(catalyst_kind=CatalystKind.COMPANY_SPECIFIC),
            baseline=_symbol(catalyst_kind=CatalystKind.NONE_FOUND),
        )

        self.assertIs(transition.transition_type, DailyStateTransitionType.UNCHANGED)

    def test_volume_aligned_is_stronger_for_active_setup(self) -> None:
        transition = _single_transition(
            current=_symbol(volume_state=VolumeState.ALIGNED),
            baseline=_symbol(volume_state=VolumeState.NEUTRAL),
        )

        self.assertIs(transition.transition_type, DailyStateTransitionType.STRONGER)

    def test_volume_contradictory_is_weaker(self) -> None:
        transition = _single_transition(
            current=_symbol(volume_state=VolumeState.CONTRADICTORY),
            baseline=_symbol(volume_state=VolumeState.NEUTRAL),
        )

        self.assertIs(transition.transition_type, DailyStateTransitionType.WEAKER)

    def test_direction_flip_is_weaker_with_precise_evidence(self) -> None:
        transition = _single_transition(
            current=_symbol(setup_kind=SetupKind.BREAKDOWN),
            baseline=_symbol(setup_kind=SetupKind.BREAKOUT),
        )

        self.assertIs(transition.transition_type, DailyStateTransitionType.WEAKER)
        self.assertIn("prior setup thesis is no longer comparable", transition.evidence[0])

    def test_new_and_removed_symbols_are_not_classified(self) -> None:
        current = _snapshot(
            _symbol("RGTI", confidence_score=70),
            _symbol("NEW", confidence_score=70),
        )
        baseline = _snapshot(
            _symbol("RGTI", confidence_score=60),
            _symbol("REMOVED", confidence_score=60),
        )

        transitions = compare_daily_state_snapshots(current, baseline)

        self.assertEqual(tuple(transition.symbol for transition in transitions), ("RGTI",))

    def test_deterministic_ordering_uses_current_symbol_order(self) -> None:
        current = _snapshot(
            _symbol("QBTS", confidence_score=70),
            _symbol("RGTI", confidence_score=70),
        )
        baseline = _snapshot(
            _symbol("RGTI", confidence_score=60),
            _symbol("QBTS", confidence_score=60),
        )

        transitions = compare_daily_state_snapshots(current, baseline)

        self.assertEqual(tuple(transition.symbol for transition in transitions), ("QBTS", "RGTI"))
        self.assertEqual(
            tuple(transition.transition_type for transition in transitions),
            (DailyStateTransitionType.STRONGER, DailyStateTransitionType.STRONGER),
        )

    def test_one_transition_per_symbol_even_with_multiple_matching_rules(self) -> None:
        transition = _single_transition(
            current=_symbol(
                attention_lane=AttentionLane.FAILED_SETUP,
                setup_status=SetupStatus.FAILED,
                confidence_score=40,
                confidence_band="Low confidence",
                volume_state=VolumeState.CONTRADICTORY,
            ),
            baseline=_symbol(
                setup_status=SetupStatus.PENDING_CONFIRMATION,
                confidence_score=70,
                confidence_band="High confidence",
                volume_state=VolumeState.ALIGNED,
            ),
        )

        self.assertIs(transition.transition_type, DailyStateTransitionType.FAILED)


def _single_transition(
    *,
    current: DailyStateSymbolSnapshot,
    baseline: DailyStateSymbolSnapshot,
):
    transitions = compare_daily_state_snapshots(
        _snapshot(current),
        _snapshot(baseline),
    )
    assert len(transitions) == 1
    return transitions[0]


def _snapshot(*symbols: DailyStateSymbolSnapshot) -> DailyStateSnapshot:
    return DailyStateSnapshot(
        snapshot_id=None,
        question="What changed?",
        scope_symbols=tuple(symbol.symbol for symbol in symbols),
        enabled_watchlists=("focus",),
        captured_at_utc="2026-06-24T13:30:00Z",
        captured_at_israel="2026-06-24T16:30:00+03:00",
        market_date_et="2026-06-24",
        market_session="regular",
        available=True,
        symbols=symbols,
    )


def _symbol(
    symbol: str = "RGTI",
    *,
    attention_lane: AttentionLane = AttentionLane.NEAR_CONFIRMATION,
    setup_kind: SetupKind = SetupKind.BREAKOUT,
    setup_status: SetupStatus = SetupStatus.PENDING_CONFIRMATION,
    confidence_score: int | None = 60,
    confidence_band: str = "Medium confidence",
    confidence_caps: tuple[str, ...] = (),
    support_anchor_price: float | None = 10.25,
    support_anchor_quality: str | None = "usable",
    resistance_anchor_price: float | None = 12.0,
    resistance_anchor_quality: str | None = "strong",
    invalidation_available: bool = True,
    volume_state: VolumeState = VolumeState.NEUTRAL,
    catalyst_kind: CatalystKind = CatalystKind.NONE_FOUND,
) -> DailyStateSymbolSnapshot:
    return DailyStateSymbolSnapshot(
        symbol=symbol,
        sources=("portfolio",),
        attention_lane=attention_lane,
        setup_kind=setup_kind,
        setup_status=setup_status,
        confidence_score=confidence_score,
        confidence_band=confidence_band,
        confidence_caps=confidence_caps,
        support_anchor_price=support_anchor_price,
        support_anchor_quality=support_anchor_quality,
        resistance_anchor_price=resistance_anchor_price,
        resistance_anchor_quality=resistance_anchor_quality,
        invalidation_available=invalidation_available,
        volume_state=volume_state,
        catalyst_kind=catalyst_kind,
        session_state="regular",
        limitations=(),
        provider_provenance=(),
        captured_at_utc="2026-06-24T13:30:00Z",
        captured_at_israel="2026-06-24T16:30:00+03:00",
        market_date_et="2026-06-24",
        market_session="regular",
    )


if __name__ == "__main__":
    unittest.main()
