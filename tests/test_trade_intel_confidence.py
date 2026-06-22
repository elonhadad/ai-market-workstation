from __future__ import annotations

import ast
import inspect
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import ai_market_workstation.trade_intel.confidence as confidence_module  # noqa: E402
from ai_market_workstation.models import Contradiction, Freshness  # noqa: E402
from ai_market_workstation.trade_intel import (  # noqa: E402
    CatalystKind,
    SetupDirection,
    SetupKind,
    SetupStatus,
    build_setup_structure,
    build_trade_intel_context,
)
from tests.fixtures.trade_intel_fixtures import (  # noqa: E402
    analysis_result,
    news_item,
    news_summary,
    price_level,
    setup_classification,
    technical_analysis,
)


def _setup(kind, status, direction):
    return setup_classification(kind, status, direction)


def _context(
    setup,
    *,
    technical=None,
    analysis=None,
):
    technical = technical or technical_analysis()
    analysis = analysis or analysis_result(technical=technical)
    structure = build_setup_structure(setup, technical)
    return build_trade_intel_context(analysis, setup, structure)


def _caps(context):
    return {
        (cap.maximum_score, cap.reason)
        for cap in context.confidence.caps_applied
    }


class ConfidenceCapTests(unittest.TestCase):
    def test_unavailable_setup_caps_confidence(self) -> None:
        setup = _setup(
            SetupKind.NONE,
            SetupStatus.UNAVAILABLE,
            SetupDirection.UNAVAILABLE,
        )
        context = _context(setup)
        self.assertLessEqual(context.confidence.final_score, 35)
        self.assertTrue(
            any("Setup classification is unavailable" in reason for _, reason in _caps(context))
        )

    def test_missing_required_anchor_caps_confidence(self) -> None:
        setup = _setup(
            SetupKind.BREAKOUT,
            SetupStatus.PENDING_CONFIRMATION,
            SetupDirection.BULLISH,
        )
        technical = technical_analysis(resistance=None)
        context = _context(setup, technical=technical)
        self.assertLessEqual(context.confidence.final_score, 50)

    def test_weak_anchor_caps_confidence(self) -> None:
        setup = _setup(
            SetupKind.PULLBACK,
            SetupStatus.DEVELOPING,
            SetupDirection.BULLISH,
        )
        technical = technical_analysis(
            support=price_level(
                99.7,
                "support",
                touch_count=1,
                strength=55,
            )
        )
        context = _context(setup, technical=technical)
        self.assertLessEqual(context.confidence.final_score, 60)

    def test_pending_directional_setup_without_volume_caps_at_60(self) -> None:
        setup = _setup(
            SetupKind.BREAKOUT,
            SetupStatus.PENDING_CONFIRMATION,
            SetupDirection.BULLISH,
        )
        technical = technical_analysis(
            resistance=price_level(100.3, "resistance")
        )
        analysis = analysis_result(
            technical=technical,
            volume_reliable=False,
        )
        context = _context(setup, technical=technical, analysis=analysis)
        self.assertLessEqual(context.confidence.final_score, 60)

    def test_news_unavailable_does_not_globally_cap_range(self) -> None:
        setup = _setup(
            SetupKind.RANGE,
            SetupStatus.DEVELOPING,
            SetupDirection.NEUTRAL,
        )
        technical = technical_analysis(
            higher_trend="sideways",
            lower_trend="sideways",
            support=price_level(98.0, "support"),
            resistance=price_level(102.0, "resistance"),
        )
        analysis = analysis_result(
            technical=technical,
            news_available=False,
            confidence_score=90,
        )
        context = _context(setup, technical=technical, analysis=analysis)
        self.assertFalse(
            any("news is unavailable" in reason.lower() for _, reason in _caps(context))
        )

    def test_news_unavailable_does_not_globally_cap_no_clear_setup(self) -> None:
        setup = _setup(
            SetupKind.NONE,
            SetupStatus.NO_CLEAR_SETUP,
            SetupDirection.NEUTRAL,
        )
        analysis = analysis_result(
            news_available=False,
            confidence_score=90,
        )
        context = _context(setup, analysis=analysis)
        self.assertFalse(
            any("news is unavailable" in reason.lower() for _, reason in _caps(context))
        )

    def test_news_unavailable_caps_when_news_based_narrative_was_attempted(self) -> None:
        from tests.fixtures.trade_intel_fixtures import news_narrative

        setup = _setup(
            SetupKind.NONE,
            SetupStatus.NO_CLEAR_SETUP,
            SetupDirection.NEUTRAL,
        )
        analysis = analysis_result(
            news_available=False,
            narrative_summary=news_narrative(),
            confidence_score=90,
        )
        context = _context(setup, analysis=analysis)
        self.assertIn(
            65,
            tuple(cap.maximum_score for cap in context.confidence.caps_applied),
        )

    def test_news_unavailable_caps_catalyst_sensitive_breakout(self) -> None:
        setup = _setup(
            SetupKind.BREAKOUT,
            SetupStatus.PENDING_CONFIRMATION,
            SetupDirection.BULLISH,
        )
        technical = technical_analysis(
            resistance=price_level(100.3, "resistance")
        )
        analysis = analysis_result(
            technical=technical,
            news_available=False,
            confidence_score=90,
        )
        context = _context(setup, technical=technical, analysis=analysis)
        self.assertLessEqual(context.confidence.final_score, 65)
        self.assertTrue(
            any("news is unavailable" in reason.lower() for _, reason in _caps(context))
        )

    def test_delayed_price_cap_depends_on_setup_sensitivity(self) -> None:
        cases = (
            (
                _setup(
                    SetupKind.BREAKOUT,
                    SetupStatus.PENDING_CONFIRMATION,
                    SetupDirection.BULLISH,
                ),
                technical_analysis(
                    resistance=price_level(100.3, "resistance")
                ),
                70,
            ),
            (
                _setup(
                    SetupKind.RANGE,
                    SetupStatus.DEVELOPING,
                    SetupDirection.NEUTRAL,
                ),
                technical_analysis(
                    higher_trend="sideways",
                    lower_trend="sideways",
                    support=price_level(98.0, "support"),
                    resistance=price_level(102.0, "resistance"),
                ),
                80,
            ),
            (
                _setup(
                    SetupKind.NONE,
                    SetupStatus.NO_CLEAR_SETUP,
                    SetupDirection.NEUTRAL,
                ),
                technical_analysis(),
                85,
            ),
        )
        for setup, technical, expected_cap in cases:
            with self.subTest(setup=setup.kind):
                analysis = analysis_result(
                    technical=technical,
                    freshness=Freshness.DELAYED,
                    confidence_score=95,
                )
                context = _context(setup, technical=technical, analysis=analysis)
                self.assertIn(
                    expected_cap,
                    tuple(cap.maximum_score for cap in context.confidence.caps_applied),
                )

    def test_candle_freshness_overrides_quote_freshness_for_setup_cap(self) -> None:
        setup = _setup(
            SetupKind.BREAKOUT,
            SetupStatus.PENDING_CONFIRMATION,
            SetupDirection.BULLISH,
        )
        technical = technical_analysis(
            resistance=price_level(100.3, "resistance"),
        )
        analysis = analysis_result(
            technical=technical,
            freshness=Freshness.STALE_CACHE,
            candle_freshness=Freshness.DELAYED,
            confidence_score=95,
        )

        context = _context(setup, technical=technical, analysis=analysis)
        caps = _caps(context)

        self.assertIn(
            (70, "Candle context is delayed for this setup type."),
            caps,
        )
        self.assertFalse(
            any("Price context is stale" in reason for _, reason in caps)
        )

    def test_stale_candle_context_caps_even_when_quote_is_realtime(self) -> None:
        setup = _setup(
            SetupKind.BREAKOUT,
            SetupStatus.PENDING_CONFIRMATION,
            SetupDirection.BULLISH,
        )
        technical = technical_analysis(
            resistance=price_level(100.3, "resistance"),
        )
        analysis = analysis_result(
            technical=technical,
            freshness=Freshness.REALTIME,
            candle_freshness=Freshness.STALE_CACHE,
            confidence_score=95,
        )

        context = _context(setup, technical=technical, analysis=analysis)

        self.assertIn(
            (55, "Candle context is stale for this setup type."),
            _caps(context),
        )

    def test_abnormal_anchor_overlap_caps_confidence(self) -> None:
        setup = _setup(
            SetupKind.BREAKOUT,
            SetupStatus.PENDING_CONFIRMATION,
            SetupDirection.BULLISH,
        )
        technical = technical_analysis(
            resistance=price_level(100.3, "resistance")
        )
        from ai_market_workstation.models import ExtendedHoursSummary

        extended = ExtendedHoursSummary(
            premarket_detected=True,
            after_hours_detected=False,
            regular_detected=False,
            overnight_gap_pct=3.0,
            overnight_support=98.0,
            overnight_resistance=100.4,
            abnormal_move=True,
            note="Fixture abnormal move.",
            premarket_change_pct=3.0,
        )
        analysis = analysis_result(
            technical=technical,
            extended_hours=extended,
            confidence_score=90,
        )
        context = _context(setup, technical=technical, analysis=analysis)
        self.assertLessEqual(context.confidence.final_score, 65)

    def test_recognized_catalyst_contradiction_caps_confidence(self) -> None:
        setup = _setup(
            SetupKind.BREAKDOWN,
            SetupStatus.PENDING_CONFIRMATION,
            SetupDirection.BEARISH,
        )
        technical = technical_analysis(
            higher_trend="down",
            lower_trend="down",
            support=price_level(99.7, "support"),
        )
        analysis = analysis_result(
            technical=technical,
            contradictions=(
                Contradiction(
                    "bearish_price_neutral_news",
                    "Recognized fixture contradiction.",
                    -5,
                ),
            ),
            confidence_score=90,
        )
        context = _context(setup, technical=technical, analysis=analysis)
        self.assertLessEqual(context.confidence.final_score, 65)

    def test_company_catalyst_does_not_create_bearish_contradiction(self) -> None:
        setup = _setup(
            SetupKind.BREAKDOWN,
            SetupStatus.PENDING_CONFIRMATION,
            SetupDirection.BEARISH,
        )
        technical = technical_analysis(
            higher_trend="down",
            lower_trend="down",
            support=price_level(99.7, "support"),
        )
        item = news_item()
        analysis = analysis_result(
            technical=technical,
            news_data=[item],
            summary=news_summary(
                items=(item,),
                strong_company_specific_count=1,
            ),
            contradictions=(),
            confidence_score=90,
        )
        context = _context(setup, technical=technical, analysis=analysis)
        self.assertIs(context.catalyst.kind, CatalystKind.COMPANY_SPECIFIC)
        self.assertFalse(
            any("contradiction" in reason.lower() for _, reason in _caps(context))
        )

    def test_unrecognized_contradiction_does_not_cap_confidence(self) -> None:
        setup = _setup(
            SetupKind.NONE,
            SetupStatus.NO_CLEAR_SETUP,
            SetupDirection.NEUTRAL,
        )
        analysis = analysis_result(
            contradictions=(
                Contradiction("unrecognized_fixture", "Fixture.", -5),
            ),
            confidence_score=90,
        )
        context = _context(setup, analysis=analysis)
        self.assertFalse(
            any("contradiction" in reason.lower() for _, reason in _caps(context))
        )

    def test_final_confidence_never_exceeds_analysis_confidence(self) -> None:
        setup = _setup(
            SetupKind.NONE,
            SetupStatus.NO_CLEAR_SETUP,
            SetupDirection.NEUTRAL,
        )
        analysis = analysis_result(confidence_score=42)
        context = _context(setup, analysis=analysis)
        self.assertLessEqual(context.confidence.final_score, 42)

    def test_nonbinding_cap_does_not_claim_confidence_was_reduced(self) -> None:
        setup = _setup(
            SetupKind.BREAKOUT,
            SetupStatus.PENDING_CONFIRMATION,
            SetupDirection.BULLISH,
        )
        technical = technical_analysis(
            resistance=price_level(100.3, "resistance"),
        )
        analysis = analysis_result(
            technical=technical,
            volume_reliable=False,
            confidence_score=27,
        )
        context = _context(setup, technical=technical, analysis=analysis)
        self.assertEqual(context.confidence.final_score, 27)
        self.assertIn(
            "additional caps do not reduce it further",
            context.confidence.reason,
        )
        self.assertNotIn("is capped at", context.confidence.reason)

    def test_caps_are_deterministic_and_lowest_wins(self) -> None:
        setup = _setup(
            SetupKind.BREAKOUT,
            SetupStatus.PENDING_CONFIRMATION,
            SetupDirection.BULLISH,
        )
        technical = technical_analysis(resistance=None)
        analysis = analysis_result(
            technical=technical,
            volume_reliable=False,
            news_available=False,
            freshness=Freshness.STALE_CACHE,
            confidence_score=95,
        )
        expected = _context(setup, technical=technical, analysis=analysis)
        self.assertEqual(expected.confidence.final_score, 50)
        for _ in range(20):
            self.assertEqual(
                _context(setup, technical=technical, analysis=analysis),
                expected,
            )


class ConfidenceDependencyTests(unittest.TestCase):
    def test_confidence_module_has_no_disallowed_imports(self) -> None:
        tree = ast.parse(inspect.getsource(confidence_module))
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
                    "ai_market_workstation.news",
                    "ai_market_workstation.extended_hours",
                    "ai_market_workstation.trade_intel.setups",
                    "ai_market_workstation.trade_intel.structure",
                }
                or name.startswith("ai_market_workstation.providers")
                for name in imported
            )
        )


if __name__ == "__main__":
    unittest.main()
