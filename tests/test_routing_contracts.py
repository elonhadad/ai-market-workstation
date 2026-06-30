from __future__ import annotations

import ast
import inspect
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import ai_market_workstation.routing_contracts as contracts_module  # noqa: E402
from ai_market_workstation.routing_contracts import (  # noqa: E402
    QuestionCategory,
    ROUTING_CONTRACTS,
    RoutingContractConflict,
    RoutingDestination,
    RoutingOwner,
    resolve_routing_contract,
    validate_routing_contracts,
)


class RoutingContractRegistryTests(unittest.TestCase):
    def test_every_category_has_exactly_one_primary_destination(self) -> None:
        self.assertEqual(
            {contract.category for contract in ROUTING_CONTRACTS},
            set(QuestionCategory),
        )
        self.assertEqual(
            len({contract.category for contract in ROUTING_CONTRACTS}),
            len(ROUTING_CONTRACTS),
        )
        self.assertEqual(
            len({contract.destination for contract in ROUTING_CONTRACTS}),
            len(ROUTING_CONTRACTS),
        )

    def test_contract_ownership_matrix_is_explicit(self) -> None:
        expected = {
            QuestionCategory.TODAY: (
                RoutingOwner.TODAY,
                RoutingDestination.TODAY,
            ),
            QuestionCategory.EVENT_MODE: (
                RoutingOwner.EVENT_MODE,
                RoutingDestination.EVENT_MODE,
            ),
            QuestionCategory.GENERAL_SYMBOL_ANALYSIS: (
                RoutingOwner.SYMBOL_ANALYSIS,
                RoutingDestination.SYMBOL_ANALYSIS,
            ),
            QuestionCategory.MV_TIC_SETUP_VALIDATION: (
                RoutingOwner.MV_TIC,
                RoutingDestination.MV_TIC_SETUP_VALIDATION,
            ),
            QuestionCategory.MV_TIC_INVALIDATION: (
                RoutingOwner.MV_TIC,
                RoutingDestination.MV_TIC_INVALIDATION,
            ),
            QuestionCategory.MV_TIC_CONFIRMATION_NEEDED: (
                RoutingOwner.MV_TIC,
                RoutingDestination.MV_TIC_CONFIRMATION_NEEDED,
            ),
            QuestionCategory.MULTI_SYMBOL_COMPARISON: (
                RoutingOwner.SYMBOL_COMPARISON,
                RoutingDestination.SYMBOL_COMPARISON,
            ),
            QuestionCategory.RAW_POSITIONS: (
                RoutingOwner.POSITIONS,
                RoutingDestination.RAW_POSITIONS,
            ),
            QuestionCategory.PORTFOLIO_CURRENT_STATE: (
                RoutingOwner.PI1,
                RoutingDestination.PI1_CURRENT_STATE,
            ),
            QuestionCategory.DAILY_ATTENTION: (
                RoutingOwner.DAILY_ATTENTION,
                RoutingDestination.DAILY_ATTENTION,
            ),
            QuestionCategory.DAILY_STATE: (
                RoutingOwner.DAILY_STATE,
                RoutingDestination.DAILY_STATE,
            ),
            QuestionCategory.PI2_CHANGE_HISTORY: (
                RoutingOwner.PI2,
                RoutingDestination.PI2_CHANGE_HISTORY,
            ),
            QuestionCategory.PI3_TREND: (
                RoutingOwner.PI3,
                RoutingDestination.PI3_TREND,
            ),
            QuestionCategory.PI3_WEEKLY_SUMMARY: (
                RoutingOwner.PI3,
                RoutingDestination.PI3_WEEKLY_SUMMARY,
            ),
            QuestionCategory.PI3_REVIEW: (
                RoutingOwner.PI3,
                RoutingDestination.PI3_REVIEW,
            ),
            QuestionCategory.PI3_HEALTH: (
                RoutingOwner.PI3,
                RoutingDestination.PI3_HEALTH,
            ),
            QuestionCategory.PI3_RECURRING_RISK: (
                RoutingOwner.PI3,
                RoutingDestination.PI3_RECURRING_RISK,
            ),
            QuestionCategory.SESSION_CONTEXT: (
                RoutingOwner.SESSION,
                RoutingDestination.SESSION_CONTEXT,
            ),
            QuestionCategory.UNKNOWN: (
                RoutingOwner.SAFE_FALLBACK,
                RoutingDestination.UNKNOWN_SAFE_FALLBACK,
            ),
        }

        actual = {
            contract.category: (contract.owner, contract.destination)
            for contract in ROUTING_CONTRACTS
        }

        self.assertEqual(actual, expected)

    def test_duplicate_category_is_rejected(self) -> None:
        with self.assertRaisesRegex(
            RoutingContractConflict,
            "duplicated categories",
        ):
            validate_routing_contracts(
                ROUTING_CONTRACTS + (ROUTING_CONTRACTS[0],)
            )

    def test_missing_category_is_rejected(self) -> None:
        without_unknown = tuple(
            contract
            for contract in ROUTING_CONTRACTS
            if contract.category is not QuestionCategory.UNKNOWN
        )

        with self.assertRaisesRegex(
            RoutingContractConflict,
            "missing categories",
        ):
            validate_routing_contracts(without_unknown)

    def test_contract_module_is_pure_and_has_no_execution_imports(self) -> None:
        tree = ast.parse(inspect.getsource(contracts_module))
        imported = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.append(node.module)

        forbidden = (
            "ai_market_workstation.analysis",
            "ai_market_workstation.cli",
            "ai_market_workstation.interaction",
            "ai_market_workstation.mcp_server",
            "ai_market_workstation.router",
            "ai_market_workstation.providers",
        )
        self.assertFalse(
            any(
                name == blocked or name.startswith(f"{blocked}.")
                for name in imported
                for blocked in forbidden
            )
        )


class RoutingContractResolutionTests(unittest.TestCase):
    def test_representative_questions_have_one_primary_owner(self) -> None:
        cases = (
            (
                "Today",
                (),
                QuestionCategory.TODAY,
            ),
            (
                "What should I know today?",
                (),
                QuestionCategory.TODAY,
            ),
            (
                "What happened to MNTS?",
                ("MNTS",),
                QuestionCategory.EVENT_MODE,
            ),
            (
                "Why is DRAM moving?",
                ("DRAM",),
                QuestionCategory.EVENT_MODE,
            ),
            (
                "Did the setup break?",
                ("DRAM",),
                QuestionCategory.EVENT_MODE,
            ),
            (
                "Analyze DRAM",
                ("DRAM",),
                QuestionCategory.GENERAL_SYMBOL_ANALYSIS,
            ),
            (
                "Does RGTI have a valid breakout?",
                ("RGTI",),
                QuestionCategory.MV_TIC_SETUP_VALIDATION,
            ),
            (
                "What invalidates DRAM?",
                ("DRAM",),
                QuestionCategory.MV_TIC_INVALIDATION,
            ),
            (
                "What confirmation does MNTS need?",
                ("MNTS",),
                QuestionCategory.MV_TIC_CONFIRMATION_NEEDED,
            ),
            (
                "Compare RGTI, QBTS, and IONQ",
                ("RGTI", "QBTS", "IONQ"),
                QuestionCategory.MULTI_SYMBOL_COMPARISON,
            ),
            (
                "Check my positions",
                (),
                QuestionCategory.RAW_POSITIONS,
            ),
            (
                "What is hurting my portfolio?",
                (),
                QuestionCategory.PORTFOLIO_CURRENT_STATE,
            ),
            (
                "What changed since last week?",
                (),
                QuestionCategory.PI3_TREND,
            ),
            (
                "Summarize my portfolio week.",
                (),
                QuestionCategory.PI3_WEEKLY_SUMMARY,
            ),
            (
                "What should I review first?",
                (),
                QuestionCategory.PI3_REVIEW,
            ),
            (
                "What deserves my attention today?",
                (),
                QuestionCategory.DAILY_ATTENTION,
            ),
            (
                "What changed?",
                (),
                QuestionCategory.DAILY_STATE,
            ),
            (
                "What changed since yesterday?",
                (),
                QuestionCategory.DAILY_STATE,
            ),
            (
                "What got stronger?",
                (),
                QuestionCategory.DAILY_STATE,
            ),
            (
                "What got weaker?",
                (),
                QuestionCategory.DAILY_STATE,
            ),
            (
                "What failed?",
                (),
                QuestionCategory.DAILY_STATE,
            ),
            (
                "What revived?",
                (),
                QuestionCategory.DAILY_STATE,
            ),
            (
                "What became data-limited?",
                (),
                QuestionCategory.DAILY_STATE,
            ),
            (
                "What is no longer data-limited?",
                (),
                QuestionCategory.DAILY_STATE,
            ),
            (
                "Which holdings are no longer data-limited?",
                (),
                QuestionCategory.DAILY_STATE,
            ),
            (
                "What should I recheck?",
                (),
                QuestionCategory.DAILY_STATE,
            ),
            (
                "Why should I care today?",
                (),
                QuestionCategory.DAILY_STATE,
            ),
            (
                "What is near confirmation?",
                (),
                QuestionCategory.DAILY_ATTENTION,
            ),
            (
                "What is data limited?",
                (),
                QuestionCategory.DAILY_ATTENTION,
            ),
            (
                "Which holding deserves attention first?",
                (),
                QuestionCategory.DAILY_ATTENTION,
            ),
            (
                "Any failed setups?",
                (),
                QuestionCategory.DAILY_ATTENTION,
            ),
            (
                "Any developing setups?",
                (),
                QuestionCategory.DAILY_ATTENTION,
            ),
            (
                "How healthy is my portfolio?",
                (),
                QuestionCategory.PI3_HEALTH,
            ),
            (
                "What risks keep recurring?",
                (),
                QuestionCategory.PI3_RECURRING_RISK,
            ),
            (
                "How does premarket look today?",
                (),
                QuestionCategory.SESSION_CONTEXT,
            ),
        )

        for query, symbols, expected in cases:
            with self.subTest(query=query):
                resolution = resolve_routing_contract(query, symbols=symbols)
                self.assertIs(resolution.contract.category, expected)
                self.assertFalse(resolution.fail_closed)

    def test_comparison_owns_setup_language_when_multiple_symbols_are_explicit(self) -> None:
        resolution = resolve_routing_contract(
            "Which setup looks stronger: RGTI or QBTS?",
            symbols=("RGTI", "QBTS"),
        )

        self.assertIs(
            resolution.contract.category,
            QuestionCategory.MULTI_SYMBOL_COMPARISON,
        )

    def test_focused_mv_tic_ownership_is_mutually_exclusive(self) -> None:
        cases = (
            (
                "What invalidates the DRAM setup?",
                QuestionCategory.MV_TIC_INVALIDATION,
            ),
            (
                "What confirmation does the DRAM breakout need?",
                QuestionCategory.MV_TIC_CONFIRMATION_NEEDED,
            ),
            (
                "Does DRAM have a valid breakout setup?",
                QuestionCategory.MV_TIC_SETUP_VALIDATION,
            ),
        )

        for query, expected in cases:
            with self.subTest(query=query):
                resolution = resolve_routing_contract(
                    query,
                    symbols=("DRAM",),
                )
                self.assertIs(resolution.contract.category, expected)

    def test_daily_attention_subquestions_have_bounded_orchestration_ownership(self) -> None:
        cases = (
            "What is near confirmation?",
            "What is data limited?",
            "Which holding deserves attention first?",
            "Any failed setups?",
            "Any developing setups?",
            "What deserves attention today?",
        )

        for query in cases:
            with self.subTest(query=query):
                resolution = resolve_routing_contract(query)
                self.assertIs(
                    resolution.contract.category,
                    QuestionCategory.DAILY_ATTENTION,
                )
                self.assertFalse(resolution.fail_closed)

    def test_today_questions_have_cockpit_ownership(self) -> None:
        cases = (
            "Today",
            "Today's briefing",
            "What should I know today?",
            "Morning briefing",
            "Daily briefing",
            "refresh today",
            "update today",
            "rerun today",
            "latest today",
            "today now",
            "current today",
            "ignore cache",
            "new today",
        )

        for query in cases:
            with self.subTest(query=query):
                resolution = resolve_routing_contract(query)
                self.assertIs(
                    resolution.contract.category,
                    QuestionCategory.TODAY,
                )
                self.assertFalse(resolution.fail_closed)

    def test_today_does_not_capture_generic_symbol_today_questions(self) -> None:
        resolution = resolve_routing_contract(
            "Analyze DRAM today",
            symbols=("DRAM",),
        )

        self.assertIs(
            resolution.contract.category,
            QuestionCategory.GENERAL_SYMBOL_ANALYSIS,
        )

    def test_daily_state_transition_questions_have_local_state_ownership(self) -> None:
        cases = (
            "What changed?",
            "What changed since yesterday?",
            "What got stronger?",
            "What got weaker?",
            "What failed?",
            "What revived?",
            "What became data-limited?",
            "What is no longer data-limited?",
            "Which symbols are no longer data-limited?",
            "Which holdings are no longer data-limited?",
            "Which positions are no longer data-limited?",
            "What became less data-limited?",
            "Which symbols recovered from being data-limited?",
            "What should I recheck?",
            "Why should I care today?",
        )

        for query in cases:
            with self.subTest(query=query):
                resolution = resolve_routing_contract(query)
                self.assertIs(
                    resolution.contract.category,
                    QuestionCategory.DAILY_STATE,
                )
                self.assertFalse(resolution.fail_closed)

    def test_portfolio_history_questions_keep_pi2_ownership(self) -> None:
        cases = (
            "What changed in my portfolio since yesterday?",
            "What changed in my holdings since yesterday?",
            "What changed in PnL since yesterday?",
            "Has RGTI moved up in risk ranking?",
        )

        for query in cases:
            with self.subTest(query=query):
                resolution = resolve_routing_contract(query)
                self.assertIs(
                    resolution.contract.category,
                    QuestionCategory.PI2_CHANGE_HISTORY,
                )

    def test_specific_session_and_pi3_ownership_wins_over_generic_change_words(self) -> None:
        cases = (
            (
                "What changed in premarket today?",
                QuestionCategory.SESSION_CONTEXT,
            ),
            (
                "How has portfolio health changed since last week?",
                QuestionCategory.PI3_HEALTH,
            ),
            (
                "What recurring risks changed since last review?",
                QuestionCategory.PI3_RECURRING_RISK,
            ),
            (
                "What should I review first since the last review?",
                QuestionCategory.PI3_REVIEW,
            ),
        )

        for query, expected in cases:
            with self.subTest(query=query):
                resolution = resolve_routing_contract(query)
                self.assertIs(resolution.contract.category, expected)

    def test_symbol_specific_rank_movement_has_pi2_ownership(self) -> None:
        resolution = resolve_routing_contract(
            "Has RGTI moved up in risk ranking?",
            symbols=("RGTI",),
        )

        self.assertIs(
            resolution.contract.category,
            QuestionCategory.PI2_CHANGE_HISTORY,
        )

    def test_point_in_time_change_questions_have_pi2_ownership(self) -> None:
        cases = (
            "What changed since my last review?",
            "What got worse?",
            "What improved?",
        )

        for query in cases:
            with self.subTest(query=query):
                resolution = resolve_routing_contract(query)
                self.assertIs(
                    resolution.contract.category,
                    QuestionCategory.PI2_CHANGE_HISTORY,
                )

    def test_multi_snapshot_and_weekly_questions_have_distinct_pi3_ownership(self) -> None:
        cases = (
            (
                "What changed since last week?",
                QuestionCategory.PI3_TREND,
            ),
            (
                "What got riskier this week?",
                QuestionCategory.PI3_TREND,
            ),
            (
                "Summarize my portfolio week.",
                QuestionCategory.PI3_WEEKLY_SUMMARY,
            ),
            (
                "Summarize last week.",
                QuestionCategory.PI3_WEEKLY_SUMMARY,
            ),
        )

        for query, expected in cases:
            with self.subTest(query=query):
                resolution = resolve_routing_contract(query)
                self.assertIs(resolution.contract.category, expected)

    def test_conflicting_or_underspecified_questions_fail_closed(self) -> None:
        cases = (
            ("Compare RGTI", ("RGTI",)),
            (
                "Compare RGTI and QBTS premarket",
                ("RGTI", "QBTS"),
            ),
            (
                "What invalidates and confirms DRAM?",
                ("DRAM",),
            ),
            (
                "What invalidates DRAM and MRVL?",
                ("DRAM", "MRVL"),
            ),
            (
                "Review portfolio health and recurring risks",
                (),
            ),
            (
                "What changed since yesterday and what risks keep recurring?",
                (),
            ),
            (
                "Tell me something interesting",
                (),
            ),
        )

        for query, symbols in cases:
            with self.subTest(query=query):
                resolution = resolve_routing_contract(query, symbols=symbols)
                self.assertIs(
                    resolution.contract.category,
                    QuestionCategory.UNKNOWN,
                )
                self.assertTrue(resolution.fail_closed)
                self.assertTrue(resolution.reason)

    def test_resolution_is_deterministic(self) -> None:
        query = "Which setup looks stronger: RGTI or QBTS?"
        symbols = ("RGTI", "QBTS")
        expected = resolve_routing_contract(query, symbols=symbols)

        for _ in range(20):
            self.assertEqual(
                resolve_routing_contract(query, symbols=symbols),
                expected,
            )


if __name__ == "__main__":
    unittest.main()
