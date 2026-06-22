from __future__ import annotations

import ast
import inspect
import math
import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import ai_market_workstation.trade_intel.setups as setups_module  # noqa: E402
from ai_market_workstation.analysis import analyze_with_router, build_mock_router  # noqa: E402
from ai_market_workstation.models import AnalysisMode, AnalysisRequest  # noqa: E402
from ai_market_workstation.router import RouterMetrics  # noqa: E402
from ai_market_workstation.trade_intel import (  # noqa: E402
    SetupDirection,
    SetupKind,
    SetupStatus,
    classify_setup,
)
from tests.fixtures.trade_intel_fixtures import (  # noqa: E402
    pattern,
    price_level,
    technical_analysis,
)


class CanonicalClassificationTests(unittest.TestCase):
    def test_missing_artifact_is_unavailable(self) -> None:
        result = classify_setup(None)
        self.assertEqual(
            (result.kind, result.status, result.direction),
            (
                SetupKind.NONE,
                SetupStatus.UNAVAILABLE,
                SetupDirection.UNAVAILABLE,
            ),
        )

    def test_missing_intraday_artifact_is_unavailable(self) -> None:
        artifact = technical_analysis(
            five_minute_candles=0,
            fifteen_minute_candles=0,
        )
        result = classify_setup(artifact)
        self.assertIs(result.kind, SetupKind.NONE)
        self.assertIs(result.status, SetupStatus.UNAVAILABLE)

    def test_usable_data_without_qualifying_structure_is_no_clear_setup(self) -> None:
        result = classify_setup(technical_analysis())
        self.assertEqual(
            (result.kind, result.status, result.direction),
            (
                SetupKind.NONE,
                SetupStatus.NO_CLEAR_SETUP,
                SetupDirection.NEUTRAL,
            ),
        )

    def test_failed_breakout_pattern_is_failed_breakout(self) -> None:
        artifact = technical_analysis(
            resistance=price_level(100.2, "resistance"),
            patterns=(
                pattern(
                    "failed_breakout",
                    direction="bearish",
                ),
            ),
        )
        result = classify_setup(artifact)
        self.assertIs(result.kind, SetupKind.BREAKOUT)
        self.assertIs(result.status, SetupStatus.FAILED)
        self.assertIs(result.direction, SetupDirection.BEARISH)
        self.assertIn("failed_breakout", " ".join(result.evidence))

    def test_failed_breakdown_pattern_is_pending_reclaim(self) -> None:
        artifact = technical_analysis(
            higher_trend="down",
            lower_trend="down",
            support=price_level(99.8, "support"),
            patterns=(
                pattern(
                    "failed_breakdown",
                    direction="bullish",
                ),
            ),
        )
        result = classify_setup(artifact)
        self.assertIs(result.kind, SetupKind.RECLAIM)
        self.assertIs(result.status, SetupStatus.PENDING_CONFIRMATION)
        self.assertIs(result.direction, SetupDirection.BULLISH)

    def test_bullish_trend_near_resistance_is_pending_breakout(self) -> None:
        artifact = technical_analysis(
            resistance=price_level(100.3, "resistance"),
        )
        result = classify_setup(artifact)
        self.assertIs(result.kind, SetupKind.BREAKOUT)
        self.assertIs(result.status, SetupStatus.PENDING_CONFIRMATION)
        self.assertIs(result.direction, SetupDirection.BULLISH)

    def test_bearish_trend_near_support_is_pending_breakdown(self) -> None:
        artifact = technical_analysis(
            higher_trend="down",
            lower_trend="down",
            support=price_level(99.7, "support"),
        )
        result = classify_setup(artifact)
        self.assertIs(result.kind, SetupKind.BREAKDOWN)
        self.assertIs(result.status, SetupStatus.PENDING_CONFIRMATION)
        self.assertIs(result.direction, SetupDirection.BEARISH)

    def test_retracement_near_support_is_developing_pullback(self) -> None:
        artifact = technical_analysis(
            higher_trend="up",
            lower_trend="down",
            support=price_level(99.7, "support"),
        )
        result = classify_setup(artifact)
        self.assertIs(result.kind, SetupKind.PULLBACK)
        self.assertIs(result.status, SetupStatus.DEVELOPING)
        self.assertIs(result.direction, SetupDirection.BULLISH)

    def test_paired_repeated_levels_are_developing_range(self) -> None:
        artifact = technical_analysis(
            higher_trend="sideways",
            lower_trend="sideways",
            support=price_level(98.0, "support", touch_count=4),
            resistance=price_level(102.0, "resistance", touch_count=4),
            atr=1.0,
            volatility_state="contracting",
        )
        result = classify_setup(artifact)
        self.assertIs(result.kind, SetupKind.RANGE)
        self.assertIs(result.status, SetupStatus.DEVELOPING)
        self.assertIs(result.direction, SetupDirection.NEUTRAL)


class LimitationAndPrecedenceTests(unittest.TestCase):
    def test_sideways_higher_timeframe_limits_breakout_conviction(self) -> None:
        artifact = technical_analysis(
            higher_trend="sideways",
            lower_trend="up",
            resistance=price_level(100.3, "resistance"),
        )
        result = classify_setup(artifact)
        self.assertIs(result.kind, SetupKind.BREAKOUT)
        self.assertIn(
            "Higher timeframe trend is sideways; directional conviction reduced.",
            result.limitations,
        )

    def test_sideways_higher_timeframe_limits_breakdown_conviction(self) -> None:
        artifact = technical_analysis(
            higher_trend="sideways",
            lower_trend="down",
            support=price_level(99.7, "support"),
        )
        result = classify_setup(artifact)
        self.assertIs(result.kind, SetupKind.BREAKDOWN)
        self.assertIn(
            "Higher timeframe trend is sideways; directional conviction reduced.",
            result.limitations,
        )

    def test_conflicting_failed_break_signals_fail_closed(self) -> None:
        artifact = technical_analysis(
            patterns=(
                pattern("failed_breakout", direction="bearish", timeframe="5m"),
                pattern("failed_breakdown", direction="bullish", timeframe="15m"),
            ),
        )
        result = classify_setup(artifact)
        self.assertIs(result.kind, SetupKind.NONE)
        self.assertIs(result.status, SetupStatus.NO_CLEAR_SETUP)
        self.assertIn("Conflicting", " ".join(result.limitations))

    def test_failed_breakout_takes_precedence_over_pending_breakout(self) -> None:
        artifact = technical_analysis(
            resistance=price_level(100.2, "resistance"),
            patterns=(pattern("failed_breakout", direction="bearish"),),
        )
        result = classify_setup(artifact)
        self.assertIs(result.kind, SetupKind.BREAKOUT)
        self.assertIs(result.status, SetupStatus.FAILED)

    def test_pullback_takes_precedence_over_breakdown(self) -> None:
        artifact = technical_analysis(
            higher_trend="up",
            lower_trend="down",
            support=price_level(99.7, "support"),
        )
        result = classify_setup(artifact)
        self.assertIs(result.kind, SetupKind.PULLBACK)

    def test_strong_bearish_reversal_blocks_breakout(self) -> None:
        artifact = technical_analysis(
            resistance=price_level(100.2, "resistance"),
            patterns=(
                pattern(
                    "shooting_star",
                    direction="bearish",
                    category="reversal",
                    strength=65,
                ),
            ),
        )
        result = classify_setup(artifact)
        self.assertIs(result.kind, SetupKind.NONE)
        self.assertIs(result.status, SetupStatus.NO_CLEAR_SETUP)

    def test_strong_bullish_reversal_blocks_breakdown(self) -> None:
        artifact = technical_analysis(
            higher_trend="down",
            lower_trend="down",
            support=price_level(99.8, "support"),
            patterns=(
                pattern(
                    "hammer",
                    direction="bullish",
                    category="reversal",
                    strength=65,
                ),
            ),
        )
        result = classify_setup(artifact)
        self.assertIs(result.kind, SetupKind.NONE)

    def test_doji_alone_does_not_create_a_setup(self) -> None:
        artifact = technical_analysis(
            patterns=(
                pattern(
                    "doji",
                    direction="neutral",
                    category="reversal",
                    strength=40,
                ),
            ),
        )
        result = classify_setup(artifact)
        self.assertIs(result.kind, SetupKind.NONE)


class EdgeCaseTests(unittest.TestCase):
    def test_uses_15m_when_5m_is_unavailable(self) -> None:
        artifact = technical_analysis(
            resistance=price_level(100.3, "resistance"),
            five_minute_candles=0,
        )
        result = classify_setup(artifact)
        self.assertIs(result.kind, SetupKind.BREAKOUT)
        self.assertTrue(result.evidence[0].startswith("15m trend"))

    def test_invalid_latest_close_is_unavailable(self) -> None:
        artifact = technical_analysis(latest=math.nan)
        result = classify_setup(artifact)
        self.assertIs(result.status, SetupStatus.UNAVAILABLE)

    def test_invalid_resistance_is_ignored(self) -> None:
        artifact = technical_analysis(
            resistance=price_level(-1.0, "resistance"),
        )
        result = classify_setup(artifact)
        self.assertIs(result.kind, SetupKind.NONE)
        self.assertIn("invalid", " ".join(result.limitations))

    def test_wrong_side_resistance_is_ignored(self) -> None:
        artifact = technical_analysis(
            resistance=price_level(100.2, "support"),
        )
        result = classify_setup(artifact)
        self.assertIs(result.kind, SetupKind.NONE)
        self.assertIn("invalid", " ".join(result.limitations))

    def test_missing_atr_uses_percentage_only_proximity(self) -> None:
        artifact = technical_analysis(
            resistance=price_level(100.4, "resistance"),
            atr=None,
        )
        result = classify_setup(artifact)
        self.assertIs(result.kind, SetupKind.BREAKOUT)
        self.assertIn(
            "ATR is unavailable; percentage-only anchor proximity was used.",
            result.limitations,
        )

    def test_price_outside_proximity_is_no_clear_setup(self) -> None:
        artifact = technical_analysis(
            resistance=price_level(100.51, "resistance"),
            atr=None,
        )
        result = classify_setup(artifact)
        self.assertIs(result.kind, SetupKind.NONE)

    def test_range_requires_atr(self) -> None:
        artifact = technical_analysis(
            higher_trend="sideways",
            lower_trend="sideways",
            support=price_level(98.0, "support", touch_count=4),
            resistance=price_level(102.0, "resistance", touch_count=4),
            atr=None,
            volatility_state="contracting",
        )
        result = classify_setup(artifact)
        self.assertIs(result.kind, SetupKind.NONE)
        self.assertIn("ATR is unavailable", " ".join(result.limitations))

    def test_range_requires_repeated_levels(self) -> None:
        artifact = technical_analysis(
            higher_trend="sideways",
            lower_trend="sideways",
            support=price_level(98.0, "support", touch_count=1),
            resistance=price_level(102.0, "resistance", touch_count=1),
            volatility_state="contracting",
        )
        result = classify_setup(artifact)
        self.assertIs(result.kind, SetupKind.NONE)

    def test_narrow_range_fails_closed(self) -> None:
        artifact = technical_analysis(
            higher_trend="sideways",
            lower_trend="sideways",
            support=price_level(99.5, "support", touch_count=4),
            resistance=price_level(100.5, "resistance", touch_count=4),
            atr=1.0,
            volatility_state="contracting",
        )
        result = classify_setup(artifact)
        self.assertIs(result.kind, SetupKind.NONE)

    def test_artifact_is_not_mutated(self) -> None:
        artifact = technical_analysis(
            resistance=price_level(100.3, "resistance"),
        )
        before = repr(artifact)
        classify_setup(artifact)
        self.assertEqual(repr(artifact), before)


class DeterminismAndDependencyTests(unittest.TestCase):
    def test_same_artifact_produces_identical_ordered_output(self) -> None:
        artifact = technical_analysis(
            higher_trend="sideways",
            lower_trend="up",
            resistance=price_level(100.3, "resistance"),
            relative_volume=None,
            atr=None,
        )
        expected = classify_setup(artifact)
        for _ in range(20):
            actual = classify_setup(artifact)
            self.assertEqual(actual, expected)
            self.assertEqual(actual.evidence, expected.evidence)
            self.assertEqual(actual.limitations, expected.limitations)

    def test_classifier_module_has_no_router_or_provider_imports(self) -> None:
        tree = ast.parse(inspect.getsource(setups_module))
        imported = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.append(node.module)
        self.assertFalse(
            any(
                name == "ai_market_workstation.router"
                or name.startswith("ai_market_workstation.providers")
                for name in imported
            )
        )

    def test_classification_after_analysis_adds_no_provider_calls(self) -> None:
        router = build_mock_router()
        router.metrics = RouterMetrics(enabled=True)
        analysis = analyze_with_router(
            AnalysisRequest("INTC", AnalysisMode.DEEP),
            router,
        )
        before = tuple(router.metrics.records)
        result = classify_setup(analysis.technical_analysis)
        after = tuple(router.metrics.records)
        self.assertIsNotNone(result)
        self.assertEqual(after, before)

    def test_public_signature_accepts_only_technical_artifact(self) -> None:
        parameters = tuple(inspect.signature(classify_setup).parameters)
        self.assertEqual(parameters, ("technical",))


if __name__ == "__main__":
    unittest.main()
