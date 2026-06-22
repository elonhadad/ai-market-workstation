from __future__ import annotations

import ast
import inspect
import math
import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import ai_market_workstation.trade_intel.context as context_module  # noqa: E402
from ai_market_workstation.analysis import analyze_with_router, build_mock_router  # noqa: E402
from ai_market_workstation.models import (  # noqa: E402
    AnalysisMode,
    AnalysisRequest,
    Contradiction,
    ExtendedHoursSummary,
    Freshness,
)
from ai_market_workstation.router import RouterMetrics  # noqa: E402
from ai_market_workstation.trade_intel import (  # noqa: E402
    CatalystKind,
    SetupDirection,
    SetupKind,
    SetupStatus,
    VolumeState,
    build_session_context,
    build_setup_structure,
    build_trade_intel_context,
    classify_catalyst,
    classify_setup,
    classify_volume,
)
from tests.fixtures.trade_intel_fixtures import (  # noqa: E402
    analysis_result,
    news_item,
    news_narrative,
    news_summary,
    price_level,
    setup_classification,
    technical_analysis,
)


def _setup(kind, status, direction):
    return setup_classification(kind, status, direction)


class VolumeContextTests(unittest.TestCase):
    def test_elevated_volume_aligned_with_bullish_setup(self) -> None:
        setup = _setup(
            SetupKind.BREAKOUT,
            SetupStatus.PENDING_CONFIRMATION,
            SetupDirection.BULLISH,
        )
        technical = technical_analysis(relative_volume=1.5, lower_trend="up")
        result = classify_volume(
            setup,
            technical,
            analysis_result(technical=technical).data_status,
        )
        self.assertIs(result.state, VolumeState.ALIGNED)
        self.assertTrue(result.direction_aligned)
        self.assertEqual(result.relative_volume, 1.5)

    def test_elevated_volume_aligned_with_bearish_setup(self) -> None:
        setup = _setup(
            SetupKind.BREAKDOWN,
            SetupStatus.PENDING_CONFIRMATION,
            SetupDirection.BEARISH,
        )
        technical = technical_analysis(
            higher_trend="down",
            lower_trend="down",
            relative_volume=1.8,
        )
        result = classify_volume(
            setup,
            technical,
            analysis_result(technical=technical).data_status,
        )
        self.assertIs(result.state, VolumeState.ALIGNED)

    def test_elevated_volume_contradicts_setup_direction(self) -> None:
        setup = _setup(
            SetupKind.BREAKDOWN,
            SetupStatus.PENDING_CONFIRMATION,
            SetupDirection.BEARISH,
        )
        technical = technical_analysis(
            lower_trend="up",
            relative_volume=1.8,
        )
        result = classify_volume(
            setup,
            technical,
            analysis_result(technical=technical).data_status,
        )
        self.assertIs(result.state, VolumeState.CONTRADICTORY)
        self.assertFalse(result.direction_aligned)

    def test_unreliable_volume_is_unavailable(self) -> None:
        setup = _setup(
            SetupKind.BREAKOUT,
            SetupStatus.PENDING_CONFIRMATION,
            SetupDirection.BULLISH,
        )
        technical = technical_analysis(relative_volume=2.0)
        result = classify_volume(
            setup,
            technical,
            analysis_result(
                technical=technical,
                volume_reliable=False,
            ).data_status,
        )
        self.assertIs(result.state, VolumeState.UNAVAILABLE)
        self.assertFalse(result.reliable)
        self.assertIsNone(result.relative_volume)

    def test_missing_or_invalid_relative_volume_is_unavailable(self) -> None:
        setup = _setup(
            SetupKind.BREAKOUT,
            SetupStatus.PENDING_CONFIRMATION,
            SetupDirection.BULLISH,
        )
        for value in (None, 0.0, -1.0, math.nan):
            with self.subTest(value=value):
                technical = technical_analysis(relative_volume=value)
                result = classify_volume(
                    setup,
                    technical,
                    analysis_result(technical=technical).data_status,
                )
                self.assertIs(result.state, VolumeState.UNAVAILABLE)

    def test_low_volume_is_weak_for_pending_directional_setup(self) -> None:
        setup = _setup(
            SetupKind.RECLAIM,
            SetupStatus.PENDING_CONFIRMATION,
            SetupDirection.BULLISH,
        )
        technical = technical_analysis(relative_volume=0.8)
        result = classify_volume(
            setup,
            technical,
            analysis_result(technical=technical).data_status,
        )
        self.assertIs(result.state, VolumeState.WEAK)

    def test_below_threshold_is_neutral_for_range(self) -> None:
        setup = _setup(
            SetupKind.RANGE,
            SetupStatus.DEVELOPING,
            SetupDirection.NEUTRAL,
        )
        technical = technical_analysis(
            higher_trend="sideways",
            lower_trend="sideways",
            relative_volume=0.7,
        )
        result = classify_volume(
            setup,
            technical,
            analysis_result(technical=technical).data_status,
        )
        self.assertIs(result.state, VolumeState.NEUTRAL)
        self.assertIsNone(result.direction_aligned)

    def test_volume_does_not_change_setup_status(self) -> None:
        setup = _setup(
            SetupKind.BREAKOUT,
            SetupStatus.PENDING_CONFIRMATION,
            SetupDirection.BULLISH,
        )
        technical = technical_analysis(relative_volume=3.0)
        classify_volume(
            setup,
            technical,
            analysis_result(technical=technical).data_status,
        )
        self.assertIs(setup.status, SetupStatus.PENDING_CONFIRMATION)


class CatalystContextTests(unittest.TestCase):
    def test_news_unavailable_is_distinct_from_none_found(self) -> None:
        unavailable = classify_catalyst(analysis_result(news_available=False))
        none_found = classify_catalyst(
            analysis_result(
                news_available=True,
                news_data=[],
                summary=news_summary(),
            )
        )
        self.assertIs(unavailable.kind, CatalystKind.UNAVAILABLE)
        self.assertIs(none_found.kind, CatalystKind.NONE_FOUND)

    def test_missing_summary_is_unavailable(self) -> None:
        item = news_item()
        result = classify_catalyst(
            analysis_result(
                news_data=[item],
                summary=None,
            )
        )
        self.assertIs(result.kind, CatalystKind.UNAVAILABLE)

    def test_company_specific_catalyst(self) -> None:
        item = news_item()
        result = classify_catalyst(
            analysis_result(
                news_data=[item],
                summary=news_summary(
                    items=(item,),
                    strong_company_specific_count=1,
                ),
            )
        )
        self.assertIs(result.kind, CatalystKind.COMPANY_SPECIFIC)

    def test_sector_driven_catalyst(self) -> None:
        item = news_item(classification="sector")
        result = classify_catalyst(
            analysis_result(
                news_data=[item],
                summary=news_summary(
                    items=(item,),
                    sector_specific_count=1,
                ),
            )
        )
        self.assertIs(result.kind, CatalystKind.SECTOR_DRIVEN)

    def test_generic_or_weak_catalyst(self) -> None:
        item = news_item(
            classification="low_relevance",
            is_generic=True,
            quality_flags=("low_quality",),
        )
        result = classify_catalyst(
            analysis_result(
                news_data=[item],
                summary=news_summary(
                    items=(item,),
                    generic_count=1,
                    low_quality_count=1,
                ),
            )
        )
        self.assertIs(result.kind, CatalystKind.GENERIC_OR_WEAK)

    def test_company_specific_precedes_sector_and_generic(self) -> None:
        company = news_item()
        sector = news_item(classification="sector")
        result = classify_catalyst(
            analysis_result(
                news_data=[company, sector],
                summary=news_summary(
                    items=(company, sector),
                    strong_company_specific_count=1,
                    sector_specific_count=1,
                    generic_count=1,
                ),
            )
        )
        self.assertIs(result.kind, CatalystKind.COMPANY_SPECIFIC)

    def test_narrative_cannot_upgrade_catalyst_category(self) -> None:
        item = news_item(classification="low_relevance", is_generic=True)
        result = classify_catalyst(
            analysis_result(
                news_data=[item],
                summary=news_summary(items=(item,), generic_count=1),
                narrative_summary=news_narrative(),
            )
        )
        self.assertIs(result.kind, CatalystKind.GENERIC_OR_WEAK)
        self.assertIn("narrative", " ".join(result.evidence).lower())

    def test_latest_age_uses_provider_timestamp(self) -> None:
        item = news_item(published_at="2026-06-22T12:00:00+00:00")
        result = classify_catalyst(
            analysis_result(
                news_data=[item],
                summary=news_summary(
                    items=(item,),
                    strong_company_specific_count=1,
                ),
            )
        )
        self.assertEqual(result.latest_age_hours, 2.0)

    def test_latest_age_is_unavailable_without_independent_reference(self) -> None:
        item = news_item(published_at="2026-06-22T14:00:00+00:00")
        result = classify_catalyst(
            analysis_result(
                news_data=[item],
                summary=news_summary(
                    items=(item,),
                    strong_company_specific_count=1,
                ),
            )
        )
        self.assertIsNone(result.latest_age_hours)
        self.assertIn(
            "provider reference timestamp matches the latest item timestamp",
            " ".join(result.limitations),
        )

    def test_future_news_timestamp_does_not_report_zero_age(self) -> None:
        item = news_item(published_at="2026-06-22T15:00:00+00:00")
        result = classify_catalyst(
            analysis_result(
                news_data=[item],
                summary=news_summary(
                    items=(item,),
                    strong_company_specific_count=1,
                ),
            )
        )
        self.assertIsNone(result.latest_age_hours)
        self.assertIn("age is unavailable", " ".join(result.limitations))

    def test_only_recognized_contradictions_are_surfaced(self) -> None:
        item = news_item()
        analysis = analysis_result(
            news_data=[item],
            summary=news_summary(
                items=(item,),
                strong_company_specific_count=1,
            ),
            contradictions=(
                Contradiction("unrecognized_fixture", "Fixture.", -5),
            ),
        )
        result = classify_catalyst(analysis)
        self.assertNotIn("contradiction", " ".join(result.limitations).lower())


class SessionContextTests(unittest.TestCase):
    def test_existing_premarket_context_is_copied(self) -> None:
        setup = _setup(
            SetupKind.BREAKOUT,
            SetupStatus.PENDING_CONFIRMATION,
            SetupDirection.BULLISH,
        )
        technical = technical_analysis(
            resistance=price_level(100.3, "resistance")
        )
        structure = build_setup_structure(setup, technical)
        result = build_session_context(
            analysis_result(technical=technical),
            setup,
            structure,
        )
        self.assertTrue(result.premarket_detected)
        self.assertFalse(result.after_hours_detected)
        self.assertAlmostEqual(result.premarket_change_pct or 0, 1.01)
        self.assertFalse(result.abnormal_move)
        self.assertEqual(result.current_session, "regular")

    def test_missing_extended_hours_is_unavailable_not_false(self) -> None:
        setup = _setup(
            SetupKind.NONE,
            SetupStatus.NO_CLEAR_SETUP,
            SetupDirection.NEUTRAL,
        )
        technical = technical_analysis()
        structure = build_setup_structure(setup, technical)
        result = build_session_context(
            analysis_result(
                technical=technical,
                extended_hours_available=False,
            ),
            setup,
            structure,
        )
        self.assertIsNone(result.premarket_detected)
        self.assertIsNone(result.after_hours_detected)
        self.assertIsNone(result.abnormal_move)
        self.assertIsNone(result.anchor_overlap)

    def test_historical_candles_do_not_surface_old_session_activity(self) -> None:
        setup = _setup(
            SetupKind.BREAKOUT,
            SetupStatus.PENDING_CONFIRMATION,
            SetupDirection.BULLISH,
        )
        technical = technical_analysis(
            resistance=price_level(100.3, "resistance"),
        )
        structure = build_setup_structure(setup, technical)
        result = build_session_context(
            analysis_result(
                technical=technical,
                candle_freshness=Freshness.HISTORICAL_ONLY,
            ),
            setup,
            structure,
        )

        self.assertIsNone(result.premarket_detected)
        self.assertIsNone(result.after_hours_detected)
        self.assertIsNone(result.premarket_change_pct)
        self.assertIsNone(result.abnormal_move)
        self.assertIsNone(result.anchor_overlap)
        self.assertIn("historical only", " ".join(result.limitations))

    def test_abnormal_premarket_resistance_overlap(self) -> None:
        setup = _setup(
            SetupKind.BREAKOUT,
            SetupStatus.PENDING_CONFIRMATION,
            SetupDirection.BULLISH,
        )
        technical = technical_analysis(
            resistance=price_level(100.3, "resistance"),
        )
        structure = build_setup_structure(setup, technical)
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
        result = build_session_context(
            analysis_result(
                technical=technical,
                extended_hours=extended,
            ),
            setup,
            structure,
        )
        self.assertTrue(result.anchor_overlap)
        self.assertIn("distortion risk", " ".join(result.limitations))

    def test_abnormal_move_with_missing_required_anchor_is_unknown(self) -> None:
        setup = _setup(
            SetupKind.BREAKOUT,
            SetupStatus.PENDING_CONFIRMATION,
            SetupDirection.BULLISH,
        )
        technical = technical_analysis(resistance=None)
        structure = build_setup_structure(setup, technical)
        extended = ExtendedHoursSummary(
            premarket_detected=True,
            after_hours_detected=False,
            regular_detected=False,
            overnight_gap_pct=3.0,
            overnight_support=98.0,
            overnight_resistance=None,
            abnormal_move=True,
            note="Fixture abnormal move.",
            premarket_change_pct=3.0,
        )
        result = build_session_context(
            analysis_result(
                technical=technical,
                extended_hours=extended,
            ),
            setup,
            structure,
        )
        self.assertIsNone(result.anchor_overlap)

    def test_invalid_extended_hours_values_are_not_copied(self) -> None:
        setup = _setup(
            SetupKind.NONE,
            SetupStatus.NO_CLEAR_SETUP,
            SetupDirection.NEUTRAL,
        )
        technical = technical_analysis()
        structure = build_setup_structure(setup, technical)
        extended = ExtendedHoursSummary(
            premarket_detected=False,
            after_hours_detected=False,
            regular_detected=True,
            overnight_gap_pct=None,
            overnight_support=-1.0,
            overnight_resistance=math.nan,
            abnormal_move=False,
            note="Fixture invalid values.",
            premarket_change_pct=math.nan,
        )
        result = build_session_context(
            analysis_result(
                technical=technical,
                extended_hours=extended,
            ),
            setup,
            structure,
        )
        self.assertIsNone(result.premarket_change_pct)
        self.assertIsNone(result.overnight_support)
        self.assertIsNone(result.overnight_resistance)


class AggregateAndDependencyTests(unittest.TestCase):
    def test_context_rejects_setup_structure_mismatch(self) -> None:
        breakout = _setup(
            SetupKind.BREAKOUT,
            SetupStatus.PENDING_CONFIRMATION,
            SetupDirection.BULLISH,
        )
        pullback = _setup(
            SetupKind.PULLBACK,
            SetupStatus.DEVELOPING,
            SetupDirection.BULLISH,
        )
        technical = technical_analysis()
        structure = build_setup_structure(pullback, technical)
        with self.assertRaises(ValueError):
            build_trade_intel_context(
                analysis_result(technical=technical),
                breakout,
                structure,
            )

    def test_same_inputs_produce_identical_context(self) -> None:
        setup = _setup(
            SetupKind.BREAKOUT,
            SetupStatus.PENDING_CONFIRMATION,
            SetupDirection.BULLISH,
        )
        technical = technical_analysis(
            resistance=price_level(100.3, "resistance"),
            relative_volume=1.8,
        )
        structure = build_setup_structure(setup, technical)
        analysis = analysis_result(technical=technical)
        expected = build_trade_intel_context(analysis, setup, structure)
        for _ in range(20):
            self.assertEqual(
                build_trade_intel_context(analysis, setup, structure),
                expected,
            )

    def test_context_module_has_no_disallowed_imports(self) -> None:
        tree = ast.parse(inspect.getsource(context_module))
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
                    "ai_market_workstation.technical.indicators",
                    "ai_market_workstation.technical.levels",
                    "ai_market_workstation.technical.patterns",
                }
                or name.startswith("ai_market_workstation.providers")
                for name in imported
            )
        )

    def test_context_build_adds_no_provider_calls(self) -> None:
        router = build_mock_router()
        router.metrics = RouterMetrics(enabled=True)
        analysis = analyze_with_router(
            AnalysisRequest("INTC", AnalysisMode.DEEP),
            router,
        )
        setup = classify_setup(analysis.technical_analysis)
        structure = build_setup_structure(setup, analysis.technical_analysis)
        before = tuple(router.metrics.records)
        context = build_trade_intel_context(analysis, setup, structure)
        after = tuple(router.metrics.records)
        self.assertIsNotNone(context)
        self.assertEqual(after, before)


if __name__ == "__main__":
    unittest.main()
