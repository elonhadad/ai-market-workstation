from __future__ import annotations

import unittest

from ai_market_workstation.daily_attention import AttentionLane
from ai_market_workstation.daily_state import (
    DailyStateResult,
    DailyStateSnapshot,
    DailyStateSymbolSnapshot,
    DailyStateTransition,
    DailyStateTransitionType,
    format_daily_state,
)
from ai_market_workstation.safety import validate_trade_intel_text
from ai_market_workstation.trade_intel import (
    CatalystKind,
    SetupKind,
    SetupStatus,
    VolumeState,
)


_DEFAULT_SNAPSHOT = object()


class DailyStateFormatterTests(unittest.TestCase):
    def test_missing_baseline_output(self) -> None:
        result = _result(
            available=False,
            baseline_snapshot=None,
            transitions=(),
            answer="Daily State baseline is unavailable; no transitions were inferred.",
            confidence=0,
            confidence_caps=("baseline_unavailable",),
            limitations=("No prior Daily State previous baseline snapshot is available.",),
        )

        output = format_daily_state(result)

        self.assertIn("Answer\n", output)
        self.assertIn(
            "Change detection is unavailable because no prior Daily State snapshot exists.",
            output,
        )
        self.assertIn("Changed\nChange detection unavailable.", output)
        self.assertIn("no prior Today baseline is available", output)
        self.assertNotIn("baseline_unavailable", output)

    def test_unavailable_current_output(self) -> None:
        result = _result(
            available=False,
            current_snapshot=_snapshot(available=False),
            baseline_snapshot=None,
            transitions=(),
            answer="Daily State is unavailable because current Daily Attention is unavailable.",
            confidence=0,
            confidence_caps=("current_daily_attention_unavailable",),
            limitations=(
                "Current Daily Attention is unavailable; no Daily State baseline comparison was attempted.",
            ),
        )

        output = format_daily_state(result)

        self.assertIn(
            "Daily State is unavailable because current Daily Attention is unavailable.",
            output,
        )
        self.assertIn("current attention data is unavailable", output)
        self.assertNotIn("current_daily_attention_unavailable", output)
        self.assertIn(
            "Current attention scan is unavailable; no Today baseline comparison was attempted.",
            output,
        )

    def test_stronger_section(self) -> None:
        output = format_daily_state(
            _result(transitions=(_transition(DailyStateTransitionType.STRONGER),))
        )

        self.assertIn("Got Stronger\n- RGTI: stronger", output)
        self.assertIn("Confidence score rose by 10 points.", output)

    def test_weaker_section(self) -> None:
        output = format_daily_state(
            _result(transitions=(_transition(DailyStateTransitionType.WEAKER),))
        )

        self.assertIn("Got Weaker\n- RGTI: weaker", output)

    def test_failed_section(self) -> None:
        output = format_daily_state(
            _result(
                transitions=(
                    _transition(
                        DailyStateTransitionType.FAILED,
                        current_setup_status=SetupStatus.FAILED,
                        current_lane=AttentionLane.FAILED_SETUP,
                    ),
                )
            )
        )

        self.assertIn("Failed\n- RGTI: failed", output)
        self.assertIn("status failed", output)

    def test_revived_section(self) -> None:
        output = format_daily_state(
            _result(transitions=(_transition(DailyStateTransitionType.REVIVED),))
        )

        self.assertIn("Revived\n- RGTI: revived", output)

    def test_near_confirmation_section(self) -> None:
        output = format_daily_state(
            _result(transitions=(_transition(DailyStateTransitionType.NEAR_CONFIRMATION),))
        )

        self.assertIn("Near Confirmation\n- RGTI: near confirmation", output)

    def test_data_limited_section(self) -> None:
        output = format_daily_state(
            _result(
                transitions=(
                    _transition(
                        DailyStateTransitionType.NEWLY_DATA_LIMITED,
                        current_setup_status=SetupStatus.UNAVAILABLE,
                        current_lane=AttentionLane.DATA_LIMITED,
                    ),
                    _transition(
                        DailyStateTransitionType.NO_LONGER_DATA_LIMITED,
                        symbol="QBTS",
                    ),
                )
            )
        )

        self.assertIn("Data Limited\n- RGTI: newly data-limited", output)
        self.assertIn("- QBTS: no longer data-limited", output)

    def test_unchanged_symbols_omitted_by_default(self) -> None:
        output = format_daily_state(
            _result(
                transitions=(
                    _transition(
                        DailyStateTransitionType.UNCHANGED,
                        evidence=("No material Daily State transition was detected.",),
                    ),
                ),
                answer=(
                    "Daily State compared current Daily Attention with the previous "
                    "baseline and found no material transitions."
                ),
            )
        )

        self.assertIn("Changed\nNo material Daily State transitions.", output)
        self.assertNotIn("- RGTI:", output)

    def test_failed_focused_answer_when_no_failed_transitions(self) -> None:
        output = format_daily_state(
            _result(
                question="What failed?",
                transitions=(
                    _transition(
                        DailyStateTransitionType.NO_LONGER_DATA_LIMITED,
                        symbol="MRVL",
                    ),
                ),
            )
        )

        answer = _answer(output)
        self.assertEqual(answer, "No failed setups detected.")
        self.assertIn("Data Limited\n- MRVL: no longer data-limited", output)

    def test_failed_focused_answer_with_failed_transition(self) -> None:
        output = format_daily_state(
            _result(
                question="What failed?",
                transitions=(
                    _transition(
                        DailyStateTransitionType.FAILED,
                        symbol="MRVL",
                        current_setup_status=SetupStatus.FAILED,
                        current_lane=AttentionLane.FAILED_SETUP,
                    ),
                    _transition(DailyStateTransitionType.STRONGER, symbol="RGTI"),
                ),
            )
        )

        answer = _answer(output)
        self.assertEqual(answer, "Failed setups detected: MRVL.")
        self.assertNotIn("RGTI", answer)

    def test_revived_focused_answer_when_no_revived_transitions(self) -> None:
        output = format_daily_state(
            _result(
                question="What revived?",
                transitions=(_transition(DailyStateTransitionType.WEAKER),),
            )
        )

        self.assertEqual(_answer(output), "No revived setups detected.")

    def test_stronger_focused_answer_ignores_weaker_transitions(self) -> None:
        output = format_daily_state(
            _result(
                question="What got stronger?",
                transitions=(
                    _transition(DailyStateTransitionType.WEAKER, symbol="MRVL"),
                    _transition(DailyStateTransitionType.STRONGER, symbol="RGTI"),
                ),
            )
        )

        answer = _answer(output)
        self.assertEqual(answer, "Stronger setups detected: RGTI.")
        self.assertNotIn("MRVL", answer)

    def test_weaker_focused_answer_ignores_stronger_transitions(self) -> None:
        output = format_daily_state(
            _result(
                question="What got weaker?",
                transitions=(
                    _transition(DailyStateTransitionType.STRONGER, symbol="RGTI"),
                    _transition(DailyStateTransitionType.WEAKER, symbol="MRVL"),
                ),
            )
        )

        answer = _answer(output)
        self.assertEqual(answer, "Weaker setups detected: MRVL.")
        self.assertNotIn("RGTI", answer)

    def test_data_limited_focused_answer_ignores_unrelated_transitions(self) -> None:
        output = format_daily_state(
            _result(
                question="What became data-limited?",
                transitions=(
                    _transition(DailyStateTransitionType.WEAKER, symbol="MRVL"),
                    _transition(
                        DailyStateTransitionType.NEWLY_DATA_LIMITED,
                        symbol="DRAM",
                        current_setup_status=SetupStatus.UNAVAILABLE,
                        current_lane=AttentionLane.DATA_LIMITED,
                    ),
                ),
            )
        )

        answer = _answer(output)
        self.assertEqual(answer, "Newly data-limited symbols: DRAM.")
        self.assertNotIn("MRVL", answer)

    def test_no_longer_data_limited_focused_answer(self) -> None:
        output = format_daily_state(
            _result(
                question="What is no longer data-limited?",
                transitions=(
                    _transition(DailyStateTransitionType.WEAKER, symbol="MRVL"),
                    _transition(
                        DailyStateTransitionType.NO_LONGER_DATA_LIMITED,
                        symbol="DRAM",
                    ),
                ),
            )
        )

        answer = _answer(output)
        self.assertEqual(answer, "No longer data-limited symbols: DRAM.")
        self.assertNotIn("MRVL", answer)

    def test_recheck_focused_answer_can_include_multiple_transition_types(self) -> None:
        output = format_daily_state(
            _result(
                question="What should I recheck?",
                transitions=(
                    _transition(DailyStateTransitionType.FAILED, symbol="MRVL"),
                    _transition(DailyStateTransitionType.REVIVED, symbol="RGTI"),
                    _transition(
                        DailyStateTransitionType.NEWLY_DATA_LIMITED,
                        symbol="DRAM",
                    ),
                    _transition(DailyStateTransitionType.UNCHANGED, symbol="NBIS"),
                ),
            )
        )

        answer = _answer(output)
        self.assertEqual(
            answer,
            "Recheck candidates: MRVL failed; RGTI revived; DRAM newly data-limited.",
        )
        self.assertNotIn("NBIS", answer)

    def test_generic_changed_answer_still_summarizes_all_material_transitions(self) -> None:
        output = format_daily_state(
            _result(
                question="What changed?",
                transitions=(
                    _transition(DailyStateTransitionType.WEAKER, symbol="MRVL"),
                    _transition(DailyStateTransitionType.STRONGER, symbol="RGTI"),
                ),
                answer=(
                    "Daily State compared current Daily Attention with the previous "
                    "baseline and found 2 material transition(s): MRVL: weaker, RGTI: stronger."
                ),
            )
        )

        answer = _answer(output)
        self.assertIn("MRVL: weaker", answer)
        self.assertIn("RGTI: stronger", answer)

    def test_confidence_caps_limitations_and_advisory_visible(self) -> None:
        output = format_daily_state(
            _result(
                transitions=(_transition(DailyStateTransitionType.STRONGER),),
                confidence_caps=("fallback_candles:75", "baseline_scope_mismatch"),
                limitations=("Candles are from a fallback provider.",),
            )
        )

        self.assertIn("Confidence\n64/100.", output)
        self.assertIn("candle data comes from fallback or historical sources", output)
        self.assertIn("the previous Today scope is not directly comparable", output)
        self.assertNotIn("fallback_candles:75", output)
        self.assertNotIn("baseline_scope_mismatch", output)
        self.assertIn("Limitations\n- Candles are from a fallback provider.", output)
        self.assertIn("Advisory\nResearch context, not an instruction to trade.", output)

    def test_scope_mismatch_visible(self) -> None:
        output = format_daily_state(
            _result(
                available=False,
                baseline_snapshot=_snapshot(),
                transitions=(),
                answer=(
                    "Daily State baseline scope differs from the current scope; "
                    "no transitions were inferred."
                ),
                confidence=0,
                confidence_caps=("baseline_scope_mismatch",),
                limitations=(
                    "Daily State baseline scope symbols differ from the current scope; transitions are not comparable.",
                ),
            )
        )

        self.assertIn("the previous Today scope is not directly comparable", output)
        self.assertNotIn("baseline_scope_mismatch", output)
        self.assertIn(
            "Today baseline scope symbols differ from the current scope; transitions are not comparable.",
            output,
        )

    def test_forbidden_trading_wording_absent(self) -> None:
        output = format_daily_state(
            _result(transitions=(_transition(DailyStateTransitionType.NEAR_CONFIRMATION),))
        )

        validate_trade_intel_text(output)
        lowered = output.lower()
        for phrase in (
            "buy",
            "sell",
            "hold this",
            "hold the position",
            "add to",
            "trim",
            "enter here",
            "exit here",
            "place an order",
            "stop-loss",
            "stop loss",
            "take-profit",
            "take profit",
        ):
            self.assertNotIn(phrase, lowered)
        self.assertIn("recheck", lowered)

    def test_deterministic_output(self) -> None:
        result = _result(transitions=(_transition(DailyStateTransitionType.STRONGER),))

        self.assertEqual(format_daily_state(result), format_daily_state(result))


def _result(
    *,
    question: str = "What changed?",
    available: bool = True,
    current_snapshot: DailyStateSnapshot | None | object = _DEFAULT_SNAPSHOT,
    baseline_snapshot: DailyStateSnapshot | None | object = _DEFAULT_SNAPSHOT,
    transitions: tuple[DailyStateTransition, ...] = (),
    answer: str = (
        "Daily State compared current Daily Attention with the previous baseline "
        "and found 1 material transition(s): RGTI: stronger."
    ),
    confidence: int = 64,
    confidence_caps: tuple[str, ...] = ("fallback_candles:75",),
    limitations: tuple[str, ...] = ("Candles are from a fallback provider.",),
) -> DailyStateResult:
    current = (
        _snapshot()
        if current_snapshot is _DEFAULT_SNAPSHOT
        else current_snapshot
    )
    baseline = (
        _snapshot()
        if baseline_snapshot is _DEFAULT_SNAPSHOT
        else baseline_snapshot
    )
    return DailyStateResult(
        question=question,
        available=available,
        current_snapshot=current,
        baseline_snapshot=baseline,
        transitions=transitions,
        answer=answer,
        confidence=confidence,
        confidence_caps=confidence_caps,
        limitations=limitations,
    )


def _answer(output: str) -> str:
    return output.split("Answer\n", 1)[1].split("\n\n", 1)[0]


def _transition(
    transition_type: DailyStateTransitionType,
    *,
    symbol: str = "RGTI",
    current_lane: AttentionLane = AttentionLane.NEAR_CONFIRMATION,
    current_setup_status: SetupStatus = SetupStatus.PENDING_CONFIRMATION,
    evidence: tuple[str, ...] = ("Confidence score rose by 10 points.",),
) -> DailyStateTransition:
    return DailyStateTransition(
        symbol=symbol,
        transition_type=transition_type,
        previous_lane=AttentionLane.DEVELOPING_SETUP,
        current_lane=current_lane,
        previous_setup_status=SetupStatus.DEVELOPING,
        current_setup_status=current_setup_status,
        previous_confidence_score=54,
        current_confidence_score=64,
        evidence=evidence,
        confidence=64,
        confidence_caps=("fallback_candles:75",),
        limitations=("Candles are from a fallback provider.",),
    )


def _snapshot(*, available: bool = True) -> DailyStateSnapshot:
    symbol = _symbol()
    return DailyStateSnapshot(
        snapshot_id=1,
        question="What changed?",
        scope_symbols=(symbol.symbol,),
        enabled_watchlists=("focus",),
        captured_at_utc=symbol.captured_at_utc,
        captured_at_israel=symbol.captured_at_israel,
        market_date_et=symbol.market_date_et,
        market_session=symbol.market_session,
        available=available,
        symbols=(symbol,),
        limitations=("Snapshot fixture limitation.",),
    )


def _symbol(symbol: str = "RGTI") -> DailyStateSymbolSnapshot:
    return DailyStateSymbolSnapshot(
        symbol=symbol,
        sources=("portfolio", "watchlist:focus"),
        attention_lane=AttentionLane.NEAR_CONFIRMATION,
        setup_kind=SetupKind.BREAKOUT,
        setup_status=SetupStatus.PENDING_CONFIRMATION,
        confidence_score=64,
        confidence_band="Medium confidence",
        confidence_caps=("fallback_candles:75",),
        support_anchor_price=10.25,
        support_anchor_quality="usable",
        resistance_anchor_price=12.0,
        resistance_anchor_quality="strong",
        invalidation_available=True,
        volume_state=VolumeState.ALIGNED,
        catalyst_kind=CatalystKind.COMPANY_SPECIFIC,
        session_state="regular",
        limitations=("Candles are from a fallback provider.",),
        provider_provenance=("candles:yahoo:historical_only",),
        captured_at_utc="2026-06-24T13:30:00Z",
        captured_at_israel="2026-06-24T16:30:00+03:00",
        market_date_et="2026-06-24",
        market_session="regular",
    )


if __name__ == "__main__":
    unittest.main()
