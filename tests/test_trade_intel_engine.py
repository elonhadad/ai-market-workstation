from __future__ import annotations

import ast
import inspect
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import ai_market_workstation.trade_intel.engine as engine_module  # noqa: E402
from ai_market_workstation.analysis import analyze_with_router, build_mock_router  # noqa: E402
from ai_market_workstation.models import AnalysisMode, AnalysisRequest  # noqa: E402
from ai_market_workstation.router import RouterMetrics  # noqa: E402
from ai_market_workstation.trade_intel import (  # noqa: E402
    SetupKind,
    SetupStatus,
    analyze_trade_intel_from_analysis,
)
from tests.fixtures.trade_intel_fixtures import (  # noqa: E402
    analysis_result,
    price_level,
    technical_analysis,
)


class TradeIntelEngineTests(unittest.TestCase):
    def test_assembles_each_existing_component_exactly_once(self) -> None:
        technical = technical_analysis(
            resistance=price_level(100.3, "resistance"),
        )
        analysis = analysis_result(technical=technical)

        with (
            patch.object(
                engine_module,
                "classify_setup",
                wraps=engine_module.classify_setup,
            ) as classify,
            patch.object(
                engine_module,
                "build_setup_structure",
                wraps=engine_module.build_setup_structure,
            ) as structure,
            patch.object(
                engine_module,
                "build_trade_intel_context",
                wraps=engine_module.build_trade_intel_context,
            ) as context,
        ):
            result = analyze_trade_intel_from_analysis(
                analysis,
                "  Is there a setup?  ",
            )

        classify.assert_called_once_with(technical)
        structure.assert_called_once_with(result.setup, technical)
        context.assert_called_once()
        self.assertIs(context.call_args.args[0], analysis)
        self.assertEqual(context.call_args.args[1], result.setup)
        self.assertEqual(result.request.question, "Is there a setup?")
        self.assertEqual(result.symbol, "TEST")

    def test_preserves_analysis_confidence_caps(self) -> None:
        result = analyze_trade_intel_from_analysis(
            analysis_result(
                confidence_caps=(
                    "delayed_price:85",
                    "limited_history:75",
                )
            )
        )
        self.assertEqual(
            result.analysis_confidence_caps,
            ("delayed_price:85", "limited_history:75"),
        )

    def test_aggregates_limitations_in_stable_order(self) -> None:
        technical = technical_analysis(
            support=price_level(
                99.7,
                "support",
                touch_count=1,
                strength=55,
            ),
            lower_trend="down",
        )
        analysis = analysis_result(
            technical=technical,
            data_limitations=("Analysis data limitation.",),
        )
        result = analyze_trade_intel_from_analysis(analysis)

        self.assertEqual(
            len(result.limitations),
            len(set(result.limitations)),
        )
        self.assertIn(
            "Invalidation relies on a weak observed level; structural confidence is reduced.",
            result.limitations,
        )
        self.assertEqual(result.limitations[-1], "Analysis data limitation.")

    def test_missing_technical_analysis_fails_closed(self) -> None:
        result = analyze_trade_intel_from_analysis(
            analysis_result(
                technical=None,
                volume_reliable=False,
                news_available=False,
                extended_hours_available=False,
                extended_hours=None,
            )
        )
        self.assertIs(result.setup.kind, SetupKind.NONE)
        self.assertIs(result.setup.status, SetupStatus.UNAVAILABLE)
        self.assertIsNone(result.support_anchor)
        self.assertIsNone(result.resistance_anchor)
        self.assertIsNone(result.invalidation.anchor_price)
        self.assertIn("TechnicalAnalysis is unavailable.", result.limitations)

    def test_same_analysis_produces_identical_result(self) -> None:
        analysis = analysis_result(
            technical=technical_analysis(
                resistance=price_level(100.3, "resistance"),
            )
        )
        expected = analyze_trade_intel_from_analysis(analysis, "Setup?")
        for _ in range(20):
            self.assertEqual(
                analyze_trade_intel_from_analysis(analysis, "Setup?"),
                expected,
            )


class TradeIntelEngineDependencyTests(unittest.TestCase):
    def test_engine_module_has_no_provider_or_router_imports(self) -> None:
        tree = ast.parse(inspect.getsource(engine_module))
        imported = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.append(node.module)
        self.assertFalse(
            any(
                name in {
                    "ai_market_workstation.analysis",
                    "ai_market_workstation.router",
                }
                or name.startswith("ai_market_workstation.providers")
                for name in imported
            )
        )

    def test_assembly_after_analysis_adds_no_provider_calls(self) -> None:
        router = build_mock_router()
        router.metrics = RouterMetrics(enabled=True)
        analysis = analyze_with_router(
            AnalysisRequest("INTC", AnalysisMode.DEEP),
            router,
        )
        before = tuple(router.metrics.records)
        result = analyze_trade_intel_from_analysis(analysis)
        after = tuple(router.metrics.records)
        self.assertEqual(result.symbol, "INTC")
        self.assertEqual(after, before)


if __name__ == "__main__":
    unittest.main()
