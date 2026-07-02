from __future__ import annotations

import ast
import inspect
import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import ai_market_workstation.symbol_comparison as comparison_module  # noqa: E402
from ai_market_workstation.symbol_comparison import (  # noqa: E402
    SymbolComparisonItem,
    compare_symbols,
    format_symbol_comparison,
)
from ai_market_workstation.trade_intel import (  # noqa: E402
    SetupStatus,
    analyze_trade_intel_from_analysis,
)
from tests.fixtures.trade_intel_fixtures import (  # noqa: E402
    analysis_result,
    price_level,
    technical_analysis,
)


def comparison_item(
    symbol: str,
    *,
    technical=None,
    confidence_score: int = 70,
    volume_reliable: bool = True,
) -> SymbolComparisonItem:
    if technical is None:
        technical = technical_analysis()
    analysis = replace(
        analysis_result(
            technical=technical,
            confidence_score=confidence_score,
            volume_reliable=volume_reliable,
        ),
        symbol=symbol,
        is_held=symbol in {"DRAM", "RGTI"},
    )
    trade_intel = analyze_trade_intel_from_analysis(
        analysis,
        f"Compare {symbol}",
    )
    return SymbolComparisonItem(analysis=analysis, trade_intel=trade_intel)


class SymbolComparisonEngineTests(unittest.TestCase):
    def test_compares_existing_setup_structure_without_new_score(self) -> None:
        breakout = comparison_item(
            "RGTI",
            technical=technical_analysis(
                resistance=price_level(100.3, "resistance"),
                relative_volume=1.8,
            ),
        )
        pullback = comparison_item(
            "QBTS",
            technical=technical_analysis(
                higher_trend="up",
                lower_trend="down",
                support=price_level(99.7, "support"),
                relative_volume=1.2,
            ),
        )
        no_clear = comparison_item("IONQ")

        result = compare_symbols(
            "Compare RGTI, QBTS, and IONQ",
            (breakout, pullback, no_clear),
        )

        self.assertTrue(result.comparison_supported)
        self.assertEqual(result.strongest, ("RGTI",))
        self.assertEqual(result.weakest, ("IONQ",))
        self.assertIn("setup status", result.conclusion)
        self.assertFalse(hasattr(result, "score"))

    def test_structural_tie_does_not_invent_winner(self) -> None:
        first = comparison_item(
            "RGTI",
            technical=technical_analysis(
                resistance=price_level(100.3, "resistance"),
                relative_volume=1.8,
            ),
            confidence_score=72,
        )
        second = comparison_item(
            "QBTS",
            technical=technical_analysis(
                resistance=price_level(100.3, "resistance"),
                relative_volume=1.8,
            ),
            confidence_score=60,
        )

        result = compare_symbols("Which setup looks stronger?", (first, second))

        self.assertEqual(result.strongest, ("RGTI", "QBTS"))
        self.assertIn("No single strongest setup", result.conclusion)
        self.assertEqual(result.highest_confidence, ("RGTI",))
        self.assertEqual(result.lowest_confidence, ("QBTS",))

    def test_all_low_confidence_suppresses_strongest_setup(self) -> None:
        breakout = comparison_item(
            "RGTI",
            technical=technical_analysis(
                resistance=price_level(100.3, "resistance"),
                relative_volume=1.8,
            ),
            confidence_score=30,
        )
        pullback = comparison_item(
            "QBTS",
            technical=technical_analysis(
                higher_trend="up",
                lower_trend="down",
                support=price_level(99.7, "support"),
            ),
            confidence_score=35,
        )

        result = compare_symbols("Compare RGTI and QBTS", (breakout, pullback))

        self.assertTrue(result.all_low_confidence)
        self.assertEqual(result.strongest, ())
        self.assertIn("All compared symbols are low confidence", result.conclusion)

    def test_low_confidence_leading_candidate_is_not_named_winner(self) -> None:
        breakout = comparison_item(
            "RGTI",
            technical=technical_analysis(
                resistance=price_level(100.3, "resistance"),
                relative_volume=1.8,
            ),
            confidence_score=30,
        )
        no_clear = comparison_item("IONQ", confidence_score=65)

        result = compare_symbols("Compare RGTI and IONQ", (breakout, no_clear))

        self.assertFalse(result.all_low_confidence)
        self.assertEqual(result.strongest, ())
        self.assertIn("leading structural candidate remains low confidence", result.conclusion)

    def test_fewer_than_two_available_setups_fails_closed(self) -> None:
        unavailable = comparison_item(
            "RGTI",
            technical=None,
        )
        unavailable = SymbolComparisonItem(
            analysis=replace(unavailable.analysis, technical_analysis=None),
            trade_intel=analyze_trade_intel_from_analysis(
                replace(unavailable.analysis, technical_analysis=None),
                "Compare RGTI and QBTS",
            ),
        )
        available = comparison_item("QBTS")

        result = compare_symbols(
            "Compare RGTI and QBTS",
            (unavailable, available),
        )

        self.assertFalse(result.comparison_supported)
        self.assertEqual(result.strongest, ())
        self.assertIn("fewer than two symbols", result.conclusion)
        self.assertTrue(any("RGTI" in item for item in result.limitations))

    def test_duplicate_symbols_fail_closed(self) -> None:
        first = comparison_item("RGTI")
        second = comparison_item("RGTI")

        result = compare_symbols("Compare RGTI and RGTI", (first, second))

        self.assertFalse(result.comparison_supported)
        self.assertIn("duplicate symbols", result.conclusion)

    def test_item_rejects_analysis_trade_intel_symbol_mismatch(self) -> None:
        item = comparison_item("RGTI")

        with self.assertRaises(ValueError):
            SymbolComparisonItem(
                analysis=replace(item.analysis, symbol="QBTS"),
                trade_intel=item.trade_intel,
            )


class SymbolComparisonFormatterTests(unittest.TestCase):
    def test_required_sections_and_per_symbol_details_render(self) -> None:
        rgt = comparison_item(
            "RGTI",
            technical=technical_analysis(
                resistance=price_level(100.3, "resistance"),
                relative_volume=1.8,
            ),
            confidence_score=72,
        )
        qbts = comparison_item(
            "QBTS",
            technical=technical_analysis(
                higher_trend="up",
                lower_trend="down",
                support=price_level(99.7, "support"),
            ),
            confidence_score=55,
        )
        result = compare_symbols("Compare RGTI and QBTS", (rgt, qbts))

        output = format_symbol_comparison(result)

        for title in (
            "Answer",
            "Compared symbols",
            "Strongest setup",
            "Weakest setup",
            "Confidence comparison",
            "Key invalidations",
            "Limitations",
            "Advisory",
        ):
            self.assertIn(f"{title}\n", output)
        self.assertIn("RGTI | yes | breakout | pending_confirmation", output)
        self.assertIn("QBTS | no | pullback | developing", output)
        self.assertIn("Highest confidence: RGTI", output)
        self.assertIn("RGTI confidence limits:", output)
        self.assertIn("QBTS confidence limits:", output)
        self.assertIn("- RGTI: Setup invalid if", output)
        self.assertIn("- QBTS: Setup invalid if", output)
        self.assertIn("RGTI:", output.split("Limitations\n", 1)[1])
        self.assertIn("QBTS:", output.split("Limitations\n", 1)[1])
        self.assertTrue(
            output.endswith(
                "Advisory\nResearch context, not an instruction to trade."
            )
        )

    def test_all_low_confidence_is_explicit_in_output(self) -> None:
        first = comparison_item("RGTI", confidence_score=30)
        second = comparison_item("QBTS", confidence_score=35)

        output = format_symbol_comparison(
            compare_symbols("Compare RGTI and QBTS", (first, second))
        )

        self.assertIn("All compared symbols are low confidence", output)
        self.assertIn("No reliable strongest setup", output)

    def test_output_is_deterministic_and_safe(self) -> None:
        items = (
            comparison_item("RGTI"),
            comparison_item("QBTS"),
        )
        result = compare_symbols("Compare RGTI and QBTS", items)
        expected = format_symbol_comparison(result)

        for _ in range(20):
            self.assertEqual(format_symbol_comparison(result), expected)

    def test_module_has_no_provider_router_or_analysis_execution_imports(self) -> None:
        tree = ast.parse(inspect.getsource(comparison_module))
        imported = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.append(node.module)

        self.assertFalse(
            any(
                name == "ai_market_workstation.router"
                or name == "ai_market_workstation.analysis"
                or name.startswith("ai_market_workstation.providers")
                for name in imported
            )
        )


if __name__ == "__main__":
    unittest.main()
