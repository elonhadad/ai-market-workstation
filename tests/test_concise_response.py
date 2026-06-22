from __future__ import annotations

import ast
import inspect
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import ai_market_workstation.concise_response as concise_module  # noqa: E402
from ai_market_workstation.concise_response import (  # noqa: E402
    ConciseResponseKind,
    format_concise_response,
)


class ConciseResponseTests(unittest.TestCase):
    def test_conclusion_first_shape_preserves_content(self) -> None:
        raw = (
            "Portfolio summary\nCurrent portfolio context.\n\n"
            "Biggest risk\nRisk lenses disagree.\n\n"
            "Rankings\n- Weakest: DRAM.\n- Closest to support: MNTS.\n\n"
            "Data quality and limitations\nPrice data is delayed.\n\n"
            "Confidence\n55% - Medium confidence. Caps applied: delayed:60.\n\n"
            "Advisory note\nResearch context only."
        )

        output = format_concise_response(
            raw,
            ConciseResponseKind.PI1,
            answer_sections=("Biggest risk",),
        )

        self.assertTrue(output.startswith("Answer: Risk lenses disagree."))
        self.assertIn("Evidence:", output)
        self.assertIn("Current portfolio context.", output)
        self.assertIn("- Weakest: DRAM.", output)
        self.assertIn("Confidence: 55% - Medium confidence.", output)
        self.assertIn("Caps applied: delayed:60", output)
        self.assertIn("Limitations: Price data is delayed.", output)
        self.assertIn("Advisory: Research context only.", output)
        self.assertEqual(
            tuple(
                output.index(title)
                for title in (
                    "Answer:",
                    "Evidence:",
                    "Confidence:",
                    "Limitations:",
                )
            ),
            tuple(
                sorted(
                    output.index(title)
                    for title in (
                        "Answer:",
                        "Evidence:",
                        "Confidence:",
                        "Limitations:",
                    )
                )
            ),
        )

    def test_mv_tic_combined_confidence_and_limitations_are_separated(self) -> None:
        raw = (
            "Answer\nNo clear setup qualifies.\n\n"
            "Evidence\n- Setup status: no_clear_setup.\n\n"
            "Confidence and limitations\n"
            "MV-TIC confidence: 42% — Medium confidence.\n"
            "MV-TIC confidence caps:\n"
            "- 65% maximum — Stale candles.\n"
            "Limitations:\n"
            "- No usable anchor.\n"
            "- Price data is stale.\n\n"
            "Advisory note\nResearch context, not an instruction to trade."
        )

        output = format_concise_response(raw, ConciseResponseKind.MV_TIC)

        confidence = output.split("Confidence:", 1)[1].split(
            "\n\nLimitations:",
            1,
        )[0]
        limitations = output.split("Limitations:", 1)[1]
        self.assertIn("42%", confidence)
        self.assertIn("65% maximum", confidence)
        self.assertNotIn("No usable anchor", confidence)
        self.assertIn("No usable anchor", limitations)
        self.assertIn("Price data is stale", limitations)

    def test_answer_embedded_limitations_move_to_limitations_section(self) -> None:
        raw = (
            "Portfolio session summary\n"
            "Current premarket movement is unavailable. "
            "Limitations: current-date observations are missing.\n\n"
            "Detected session activity\nNo activity detected.\n\n"
            "Data quality and limitations\nPrice data is delayed.\n\n"
            "Confidence\n30% - Low confidence. Caps applied: missing:45.\n\n"
            "Advisory note\nCurrent-session context only."
        )

        output = format_concise_response(raw, ConciseResponseKind.SESSION)

        answer = output.split("Answer:", 1)[1].split("\n\nEvidence:", 1)[0]
        self.assertNotIn("Limitations:", answer)
        self.assertIn("Current premarket movement is unavailable", answer)
        self.assertIn("current-date observations are missing", output)
        self.assertIn("Price data is delayed", output)

    def test_long_answer_is_shortened_without_dropping_remainder(self) -> None:
        raw = (
            "Portfolio summary\nCurrent-state portfolio report.\n\n"
            "Biggest risk\n"
            "Risk lenses disagree. Biggest damage is MNTS. "
            "Closest to support is NBIS. Largest exposure is DRAM.\n\n"
            "Data quality and limitations\nDelayed data.\n\n"
            "Confidence\n50% - Medium confidence.\n\n"
            "Advisory note\nResearch context only."
        )

        output = format_concise_response(
            raw,
            ConciseResponseKind.PI1,
            answer_sections=("Biggest risk",),
        )

        answer = output.split("Answer: ", 1)[1].split("\n\nEvidence:", 1)[0]
        self.assertEqual(
            answer,
            "Risk lenses disagree. Biggest damage is MNTS.",
        )
        self.assertIn("Closest to support is NBIS", output)
        self.assertIn("Largest exposure is DRAM", output)

    def test_nested_section_labels_do_not_precede_top_level_sections(self) -> None:
        raw = (
            "Portfolio summary\nCurrent state.\n\n"
            "Biggest risk\nMNTS is weakest.\n\n"
            "Attention first\nMNTS. Limitations: delayed quote.\n\n"
            "Data quality and limitations\nDelayed portfolio data.\n\n"
            "Confidence\n45%. Caps applied: stale:60.\n\n"
            "Advisory note\nResearch context only."
        )

        output = format_concise_response(
            raw,
            ConciseResponseKind.PI1,
            answer_sections=("Biggest risk",),
        )

        positions = tuple(
            output.find(title)
            for title in (
                "Answer:",
                "Evidence:",
                "Confidence:",
                "Limitations:",
            )
        )
        self.assertEqual(positions, tuple(sorted(positions)))
        self.assertIn("Limitations detail: delayed quote", output)

    def test_formatter_is_deterministic(self) -> None:
        raw = (
            "Answer\nNo winner is supported.\n\n"
            "Compared symbols\nRGTI | QBTS\n\n"
            "Confidence comparison\nRGTI: 50%. QBTS: 48%.\n\n"
            "Limitations\nBoth setups are data-limited.\n\n"
            "Advisory\nResearch context only."
        )
        expected = format_concise_response(
            raw,
            ConciseResponseKind.SYMBOL_COMPARISON,
        )

        for _ in range(20):
            self.assertEqual(
                format_concise_response(
                    raw,
                    ConciseResponseKind.SYMBOL_COMPARISON,
                ),
                expected,
            )

    def test_module_has_no_engine_provider_router_or_formatter_imports(self) -> None:
        tree = ast.parse(inspect.getsource(concise_module))
        imported = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.append(node.module)

        forbidden = (
            "ai_market_workstation.analysis",
            "ai_market_workstation.interaction",
            "ai_market_workstation.portfolio",
            "ai_market_workstation.portfolio_history",
            "ai_market_workstation.portfolio_pi3",
            "ai_market_workstation.providers",
            "ai_market_workstation.response",
            "ai_market_workstation.router",
            "ai_market_workstation.symbol_comparison",
            "ai_market_workstation.trade_intel",
        )
        self.assertFalse(
            any(
                name == blocked or name.startswith(f"{blocked}.")
                for name in imported
                for blocked in forbidden
            )
        )


if __name__ == "__main__":
    unittest.main()
