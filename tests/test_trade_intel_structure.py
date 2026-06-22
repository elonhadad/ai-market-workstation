from __future__ import annotations

import ast
import inspect
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import ai_market_workstation.trade_intel.structure as structure_module  # noqa: E402
from ai_market_workstation.analysis import analyze_with_router, build_mock_router  # noqa: E402
from ai_market_workstation.models import AnalysisMode, AnalysisRequest  # noqa: E402
from ai_market_workstation.router import RouterMetrics  # noqa: E402
from ai_market_workstation.safety import validate_advisory_text  # noqa: E402
from ai_market_workstation.trade_intel import (  # noqa: E402
    LevelQualityBand,
    LevelSide,
    SetupDirection,
    SetupKind,
    SetupStatus,
    build_setup_structure,
    classify_setup,
    extract_level_anchors,
)
from tests.fixtures.trade_intel_fixtures import (  # noqa: E402
    pattern,
    price_level,
    setup_classification,
    technical_analysis,
)


def _setup(
    kind: SetupKind,
    status: SetupStatus,
    direction: SetupDirection,
):
    return setup_classification(kind, status, direction)


class AnchorExtractionTests(unittest.TestCase):
    def test_extracts_support_anchor(self) -> None:
        support, _ = extract_level_anchors(
            technical_analysis(
                support=price_level(
                    99.0,
                    "support",
                    source="swing_low",
                    touch_count=1,
                    strength=55,
                )
            )
        )
        self.assertIsNotNone(support)
        self.assertEqual(support.price, 99.0)
        self.assertIs(support.side, LevelSide.SUPPORT)
        self.assertEqual(support.source, "swing_low")

    def test_extracts_resistance_anchor(self) -> None:
        _, resistance = extract_level_anchors(
            technical_analysis(
                resistance=price_level(
                    101.0,
                    "resistance",
                    source="swing_high",
                    touch_count=1,
                    strength=55,
                )
            )
        )
        self.assertIsNotNone(resistance)
        self.assertEqual(resistance.price, 101.0)
        self.assertIs(resistance.side, LevelSide.RESISTANCE)

    def test_quality_band_weak(self) -> None:
        support, _ = extract_level_anchors(
            technical_analysis(
                support=price_level(
                    99.0,
                    "support",
                    touch_count=1,
                    strength=55,
                )
            )
        )
        self.assertIs(support.quality_band, LevelQualityBand.WEAK)

    def test_quality_band_usable_from_touches(self) -> None:
        support, _ = extract_level_anchors(
            technical_analysis(
                support=price_level(
                    99.0,
                    "support",
                    touch_count=3,
                    strength=55,
                )
            )
        )
        self.assertIs(support.quality_band, LevelQualityBand.USABLE)

    def test_quality_band_usable_from_strength(self) -> None:
        _, resistance = extract_level_anchors(
            technical_analysis(
                resistance=price_level(
                    101.0,
                    "resistance",
                    touch_count=1,
                    strength=60,
                )
            )
        )
        self.assertIs(resistance.quality_band, LevelQualityBand.USABLE)

    def test_quality_band_strong(self) -> None:
        _, resistance = extract_level_anchors(
            technical_analysis(
                resistance=price_level(
                    101.0,
                    "resistance",
                    touch_count=4,
                    strength=65,
                )
            )
        )
        self.assertIs(resistance.quality_band, LevelQualityBand.STRONG)

    def test_missing_or_invalid_level_returns_none(self) -> None:
        cases = (
            None,
            price_level(-1.0, "support"),
            price_level(math.nan, "support"),
            price_level(99.0, "resistance"),
            price_level(101.0, "support"),
            price_level(99.0, "support", source=""),
            price_level(99.0, "support", touch_count=0),
            price_level(99.0, "support", strength=101),
        )
        for level in cases:
            with self.subTest(level=level):
                support, _ = extract_level_anchors(
                    technical_analysis(support=level)
                )
                self.assertIsNone(support)

    def test_no_decision_timeframe_returns_no_anchors(self) -> None:
        support, resistance = extract_level_anchors(
            technical_analysis(
                five_minute_candles=0,
                fifteen_minute_candles=0,
            )
        )
        self.assertIsNone(support)
        self.assertIsNone(resistance)


class InvalidationTests(unittest.TestCase):
    def test_breakout_invalidation_uses_resistance(self) -> None:
        artifact = technical_analysis(
            resistance=price_level(100.3, "resistance"),
            atr=2.0,
        )
        structure = build_setup_structure(
            _setup(
                SetupKind.BREAKOUT,
                SetupStatus.PENDING_CONFIRMATION,
                SetupDirection.BULLISH,
            ),
            artifact,
        )
        self.assertEqual(structure.invalidation.anchor_price, 100.3)
        self.assertEqual(
            structure.invalidation.derivation,
            "observed_resistance",
        )
        self.assertIn("below observed resistance 100.30", structure.invalidation.condition)
        self.assertIn("0.25 ATR (0.50)", structure.invalidation.condition)

    def test_breakdown_invalidation_uses_support(self) -> None:
        artifact = technical_analysis(
            higher_trend="down",
            lower_trend="down",
            support=price_level(99.7, "support"),
        )
        structure = build_setup_structure(
            _setup(
                SetupKind.BREAKDOWN,
                SetupStatus.PENDING_CONFIRMATION,
                SetupDirection.BEARISH,
            ),
            artifact,
        )
        self.assertEqual(structure.invalidation.anchor_price, 99.7)
        self.assertIn("above observed support 99.70", structure.invalidation.condition)

    def test_reclaim_invalidation_uses_support(self) -> None:
        artifact = technical_analysis(
            support=price_level(99.8, "support"),
            patterns=(pattern("failed_breakdown", direction="bullish"),),
        )
        structure = build_setup_structure(
            _setup(
                SetupKind.RECLAIM,
                SetupStatus.PENDING_CONFIRMATION,
                SetupDirection.BULLISH,
            ),
            artifact,
        )
        self.assertEqual(structure.invalidation.anchor_price, 99.8)
        self.assertIn("below reclaimed support 99.80", structure.invalidation.condition)

    def test_pullback_invalidation_uses_support(self) -> None:
        artifact = technical_analysis(
            higher_trend="up",
            lower_trend="down",
            support=price_level(99.7, "support"),
        )
        structure = build_setup_structure(
            _setup(
                SetupKind.PULLBACK,
                SetupStatus.DEVELOPING,
                SetupDirection.BULLISH,
            ),
            artifact,
        )
        self.assertEqual(structure.invalidation.anchor_price, 99.7)
        self.assertIn("below observed support 99.70", structure.invalidation.condition)

    def test_missing_required_anchor_makes_invalidation_unavailable(self) -> None:
        structure = build_setup_structure(
            _setup(
                SetupKind.BREAKOUT,
                SetupStatus.PENDING_CONFIRMATION,
                SetupDirection.BULLISH,
            ),
            technical_analysis(resistance=None),
        )
        self.assertIsNone(structure.invalidation.anchor_price)
        self.assertEqual(structure.invalidation.derivation, "unavailable")
        self.assertIn("unavailable", structure.invalidation.condition.lower())

    def test_missing_atr_uses_close_through_anchor_and_limitation(self) -> None:
        structure = build_setup_structure(
            _setup(
                SetupKind.BREAKOUT,
                SetupStatus.PENDING_CONFIRMATION,
                SetupDirection.BULLISH,
            ),
            technical_analysis(
                resistance=price_level(100.3, "resistance"),
                atr=None,
            ),
        )
        self.assertNotIn("ATR (", structure.invalidation.condition)
        self.assertIn(
            "ATR is unavailable; invalidation uses a conservative "
            "close-through-anchor condition without a volatility buffer.",
            structure.invalidation.limitations,
        )

    def test_weak_anchor_adds_structural_confidence_limitation(self) -> None:
        structure = build_setup_structure(
            _setup(
                SetupKind.BREAKOUT,
                SetupStatus.PENDING_CONFIRMATION,
                SetupDirection.BULLISH,
            ),
            technical_analysis(
                resistance=price_level(
                    100.3,
                    "resistance",
                    touch_count=1,
                    strength=55,
                )
            ),
        )
        self.assertIn(
            "Invalidation relies on a weak observed level; structural "
            "confidence is reduced.",
            structure.invalidation.limitations,
        )

    def test_failed_breakout_explains_failure_and_repair(self) -> None:
        artifact = technical_analysis(
            resistance=price_level(100.2, "resistance"),
            patterns=(pattern("failed_breakout", direction="bearish"),),
        )
        structure = build_setup_structure(
            _setup(
                SetupKind.BREAKOUT,
                SetupStatus.FAILED,
                SetupDirection.BEARISH,
            ),
            artifact,
        )
        self.assertIn("already failed", structure.invalidation.condition)
        self.assertIn("failed to remain above", structure.confirmation_needed[0])
        self.assertIn("Structural repair requires", structure.confirmation_needed[1])

    def test_failed_setup_without_anchor_never_invents_price(self) -> None:
        artifact = technical_analysis(
            resistance=None,
            patterns=(pattern("failed_breakout", direction="bearish"),),
        )
        structure = build_setup_structure(
            _setup(
                SetupKind.BREAKOUT,
                SetupStatus.FAILED,
                SetupDirection.BEARISH,
            ),
            artifact,
        )
        self.assertIsNone(structure.invalidation.anchor_price)
        self.assertIn("Exact failed resistance is unavailable", " ".join(
            structure.invalidation.limitations
        ))

    def test_no_clear_setup_has_no_numeric_invalidation(self) -> None:
        setup = _setup(
            SetupKind.NONE,
            SetupStatus.NO_CLEAR_SETUP,
            SetupDirection.NEUTRAL,
        )
        structure = build_setup_structure(setup, technical_analysis())
        self.assertIsNone(structure.invalidation.anchor_price)
        self.assertEqual(structure.invalidation.derivation, "unavailable")

    def test_unavailable_setup_has_no_numeric_invalidation(self) -> None:
        setup = _setup(
            SetupKind.NONE,
            SetupStatus.UNAVAILABLE,
            SetupDirection.UNAVAILABLE,
        )
        structure = build_setup_structure(setup, None)
        self.assertIsNone(structure.invalidation.anchor_price)
        self.assertEqual(structure.invalidation.timeframe, "unavailable")


class RangeInvalidationTests(unittest.TestCase):
    def _range_setup(self):
        return _setup(
            SetupKind.RANGE,
            SetupStatus.DEVELOPING,
            SetupDirection.NEUTRAL,
        )

    def test_range_invalidation_requires_both_anchors(self) -> None:
        structure = build_setup_structure(
            self._range_setup(),
            technical_analysis(
                support=price_level(98.0, "support"),
                resistance=None,
            ),
        )
        self.assertEqual(structure.invalidation.derivation, "unavailable")
        self.assertIsNone(structure.invalidation.anchor_price)

    def test_valid_range_uses_both_observed_boundaries(self) -> None:
        structure = build_setup_structure(
            self._range_setup(),
            technical_analysis(
                latest=100.0,
                higher_trend="sideways",
                lower_trend="sideways",
                support=price_level(98.0, "support"),
                resistance=price_level(102.0, "resistance"),
            ),
        )
        self.assertEqual(
            structure.invalidation.derivation,
            "observed_range_boundaries",
        )
        self.assertIn("support 98.00", structure.invalidation.condition)
        self.assertIn("resistance 102.00", structure.invalidation.condition)

    def test_support_equal_resistance_fails_closed(self) -> None:
        structure = build_setup_structure(
            self._range_setup(),
            technical_analysis(
                latest=100.0,
                support=price_level(100.0, "support"),
                resistance=price_level(100.0, "resistance"),
            ),
        )
        self.assertEqual(structure.invalidation.derivation, "unavailable")
        self.assertIsNone(structure.invalidation.anchor_price)
        self.assertIn("greater than zero", structure.invalidation.condition)

    def test_negative_range_width_fails_closed(self) -> None:
        structure = build_setup_structure(
            self._range_setup(),
            technical_analysis(
                latest=100.0,
                support=price_level(101.0, "support"),
                resistance=price_level(99.0, "resistance"),
            ),
        )
        self.assertEqual(structure.invalidation.derivation, "unavailable")
        self.assertIsNone(structure.invalidation.anchor_price)
        self.assertNotIn("observed_range_boundaries", structure.invalidation.derivation)


class ConfirmationNeededTests(unittest.TestCase):
    def test_breakout_confirmation_is_ordered(self) -> None:
        structure = build_setup_structure(
            _setup(
                SetupKind.BREAKOUT,
                SetupStatus.PENDING_CONFIRMATION,
                SetupDirection.BULLISH,
            ),
            technical_analysis(
                resistance=price_level(100.3, "resistance"),
            ),
        )
        self.assertIn("close is needed above", structure.confirmation_needed[0])
        self.assertIn("subsequent", structure.confirmation_needed[1])
        self.assertIn("failed_breakout", structure.confirmation_needed[2])

    def test_breakdown_confirmation_is_ordered(self) -> None:
        structure = build_setup_structure(
            _setup(
                SetupKind.BREAKDOWN,
                SetupStatus.PENDING_CONFIRMATION,
                SetupDirection.BEARISH,
            ),
            technical_analysis(
                support=price_level(99.7, "support"),
            ),
        )
        self.assertIn("close is needed below", structure.confirmation_needed[0])
        self.assertIn("subsequent", structure.confirmation_needed[1])
        self.assertIn("failed_breakdown", structure.confirmation_needed[2])

    def test_reclaim_confirmation(self) -> None:
        structure = build_setup_structure(
            _setup(
                SetupKind.RECLAIM,
                SetupStatus.PENDING_CONFIRMATION,
                SetupDirection.BULLISH,
            ),
            technical_analysis(
                support=price_level(99.8, "support"),
            ),
        )
        self.assertEqual(len(structure.confirmation_needed), 3)
        self.assertIn("remain above reclaimed support", structure.confirmation_needed[0])

    def test_pullback_confirmation_without_reversal_pattern(self) -> None:
        structure = build_setup_structure(
            _setup(
                SetupKind.PULLBACK,
                SetupStatus.DEVELOPING,
                SetupDirection.BULLISH,
            ),
            technical_analysis(
                support=price_level(99.7, "support"),
            ),
        )
        self.assertEqual(len(structure.confirmation_needed), 2)
        self.assertIn("bullish reversal pattern", structure.confirmation_needed[1])

    def test_pullback_confirmation_with_reversal_pattern(self) -> None:
        structure = build_setup_structure(
            _setup(
                SetupKind.PULLBACK,
                SetupStatus.DEVELOPING,
                SetupDirection.BULLISH,
            ),
            technical_analysis(
                support=price_level(99.7, "support"),
                patterns=(
                    pattern(
                        "hammer",
                        direction="bullish",
                        category="reversal",
                    ),
                ),
            ),
        )
        self.assertIn("hammer", structure.confirmation_needed[0])

    def test_range_confirmation_requires_distinct_boundaries(self) -> None:
        structure = build_setup_structure(
            _setup(
                SetupKind.RANGE,
                SetupStatus.DEVELOPING,
                SetupDirection.NEUTRAL,
            ),
            technical_analysis(
                latest=100.0,
                support=price_level(100.0, "support"),
                resistance=price_level(100.0, "resistance"),
            ),
        )
        self.assertEqual(len(structure.confirmation_needed), 1)
        self.assertIn("distinct", structure.confirmation_needed[0])

    def test_no_clear_setup_confirmation(self) -> None:
        structure = build_setup_structure(
            _setup(
                SetupKind.NONE,
                SetupStatus.NO_CLEAR_SETUP,
                SetupDirection.NEUTRAL,
            ),
            technical_analysis(),
        )
        self.assertEqual(len(structure.confirmation_needed), 1)
        self.assertIn("No setup-specific confirmation", structure.confirmation_needed[0])

    def test_unavailable_setup_confirmation(self) -> None:
        structure = build_setup_structure(
            _setup(
                SetupKind.NONE,
                SetupStatus.UNAVAILABLE,
                SetupDirection.UNAVAILABLE,
            ),
            None,
        )
        self.assertEqual(len(structure.confirmation_needed), 1)
        self.assertIn("unavailable", structure.confirmation_needed[0])

    def test_confirmation_never_exceeds_three_items(self) -> None:
        cases = (
            (
                _setup(
                    SetupKind.BREAKOUT,
                    SetupStatus.PENDING_CONFIRMATION,
                    SetupDirection.BULLISH,
                ),
                technical_analysis(
                    resistance=price_level(100.3, "resistance"),
                ),
            ),
            (
                _setup(
                    SetupKind.RECLAIM,
                    SetupStatus.PENDING_CONFIRMATION,
                    SetupDirection.BULLISH,
                ),
                technical_analysis(
                    support=price_level(99.8, "support"),
                ),
            ),
        )
        for setup, artifact in cases:
            with self.subTest(setup=setup):
                structure = build_setup_structure(setup, artifact)
                self.assertLessEqual(len(structure.confirmation_needed), 3)


class SafetyDeterminismAndDependencyTests(unittest.TestCase):
    def test_generated_text_has_no_trade_action_wording(self) -> None:
        structures = (
            build_setup_structure(
                _setup(
                    SetupKind.BREAKOUT,
                    SetupStatus.PENDING_CONFIRMATION,
                    SetupDirection.BULLISH,
                ),
                technical_analysis(
                    resistance=price_level(100.3, "resistance"),
                ),
            ),
            build_setup_structure(
                _setup(
                    SetupKind.RANGE,
                    SetupStatus.DEVELOPING,
                    SetupDirection.NEUTRAL,
                ),
                technical_analysis(
                    support=price_level(98.0, "support"),
                    resistance=price_level(102.0, "resistance"),
                ),
            ),
        )
        for structure in structures:
            text = "\n".join(
                tuple(
                    item
                    for anchor in (
                        structure.support_anchor,
                        structure.resistance_anchor,
                    )
                    if anchor is not None
                    for item in anchor.evidence + anchor.limitations
                )
                + (structure.invalidation.condition,)
                + structure.invalidation.limitations
                + structure.confirmation_needed
                + structure.limitations
            )
            validate_advisory_text(text)
            lowered = text.lower()
            for forbidden in (
                "buy",
                "sell",
                "enter",
                "exit",
                "stop loss",
                "take profit",
                "target",
                "place an order",
            ):
                with self.subTest(forbidden=forbidden):
                    self.assertNotIn(forbidden, lowered)

    def test_same_inputs_produce_identical_ordered_output(self) -> None:
        artifact = technical_analysis(
            resistance=price_level(
                100.3,
                "resistance",
                touch_count=1,
                strength=55,
            ),
            atr=None,
        )
        setup = _setup(
            SetupKind.BREAKOUT,
            SetupStatus.PENDING_CONFIRMATION,
            SetupDirection.BULLISH,
        )
        expected = build_setup_structure(setup, artifact)
        for _ in range(20):
            actual = build_setup_structure(setup, artifact)
            self.assertEqual(actual, expected)
            self.assertEqual(
                actual.confirmation_needed,
                expected.confirmation_needed,
            )
            self.assertEqual(actual.limitations, expected.limitations)

    def test_structure_module_has_no_disallowed_imports(self) -> None:
        tree = ast.parse(inspect.getsource(structure_module))
        imported = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.append(node.module)
        self.assertFalse(
            any(
                name
                in {
                    "ai_market_workstation.analysis",
                    "ai_market_workstation.router",
                    "ai_market_workstation.trade_intel.setups",
                    "ai_market_workstation.technical.indicators",
                    "ai_market_workstation.technical.levels",
                    "ai_market_workstation.technical.patterns",
                }
                or name.startswith("ai_market_workstation.providers")
                for name in imported
            )
        )

    def test_structure_build_adds_no_provider_calls(self) -> None:
        router = build_mock_router()
        router.metrics = RouterMetrics(enabled=True)
        analysis = analyze_with_router(
            AnalysisRequest("INTC", AnalysisMode.DEEP),
            router,
        )
        setup = classify_setup(analysis.technical_analysis)
        before = tuple(router.metrics.records)
        structure = build_setup_structure(
            setup,
            analysis.technical_analysis,
        )
        after = tuple(router.metrics.records)
        self.assertIsNotNone(structure)
        self.assertEqual(after, before)

    def test_public_signatures_are_narrow(self) -> None:
        self.assertEqual(
            tuple(inspect.signature(extract_level_anchors).parameters),
            ("technical",),
        )
        self.assertEqual(
            tuple(inspect.signature(build_setup_structure).parameters),
            ("setup", "technical"),
        )


if __name__ == "__main__":
    unittest.main()
