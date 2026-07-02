from __future__ import annotations

import sys
import tempfile
import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import ai_market_workstation.interaction as interaction_module  # noqa: E402
from ai_market_workstation.analysis_session import (  # noqa: E402
    AnalysisSession,
    AnalysisSessionSymbol,
)
from ai_market_workstation.interaction import (  # noqa: E402
    InteractionIntent,
    _format_positions,
    force_portfolio_query,
    route_query,
    run_interaction,
)
from ai_market_workstation.event_mode import EventSessionCache  # noqa: E402
from ai_market_workstation.models import (  # noqa: E402
    AnalysisMode,
    CostTier,
    Freshness,
    PortfolioQuestionKind,
    Position,
    ProviderCapability,
    ProviderResult,
)
from ai_market_workstation.safety import SafetyViolation, validate_advisory_text  # noqa: E402
from ai_market_workstation.today import TodayResult, TodaySessionCache  # noqa: E402
from ai_market_workstation.trade_intel import (  # noqa: E402
    TradeIntelQuestionFocus,
    analyze_trade_intel_from_analysis,
)
from tests.fixtures.trade_intel_fixtures import analysis_result  # noqa: E402


class InteractionRoutingTests(unittest.TestCase):
    def test_extracts_symbol_and_defaults_analysis_to_deep(self) -> None:
        plan = route_query("Analyze DRAM")

        self.assertEqual(plan.intent, InteractionIntent.ANALYSIS)
        self.assertEqual(plan.symbols, ("DRAM",))
        self.assertEqual(plan.mode, AnalysisMode.DEEP)

    def test_infers_deep_for_risk_and_why_move_questions(self) -> None:
        cases = (
            "Should I worry about IREN?",
            "What happened to intc today?",
            "Is this breakdown dangerous or noise?",
        )

        self.assertEqual(route_query(cases[0]).symbols, ("IREN",))
        self.assertEqual(route_query(cases[0]).mode, AnalysisMode.DEEP)
        self.assertEqual(route_query(cases[1]).symbols, ("INTC",))
        self.assertEqual(route_query(cases[1]).mode, AnalysisMode.DEEP)

        contextual = route_query(cases[2], context_symbols=("MU",))
        self.assertEqual(contextual.symbols, ("MU",))
        self.assertEqual(contextual.mode, AnalysisMode.DEEP)

    def test_infers_fast_for_quick_prompts(self) -> None:
        plan = route_query("Quick summary for DRAM")

        self.assertEqual(plan.symbols, ("DRAM",))
        self.assertEqual(plan.mode, AnalysisMode.FAST)

    def test_handles_multiple_symbols_without_duplicates(self) -> None:
        plan = route_query("Give me the deep read on INTC and MU and intc")

        self.assertEqual(plan.symbols, ("INTC", "MU"))
        self.assertEqual(plan.mode, AnalysisMode.DEEP)

    def test_setup_validation_question_routes_to_mv_tic(self) -> None:
        plan = route_query("Does RGTI have a valid breakout?")

        self.assertEqual(plan.intent, InteractionIntent.TRADE_INTEL)
        self.assertEqual(plan.symbols, ("RGTI",))
        self.assertEqual(plan.mode, AnalysisMode.DEEP)
        self.assertIs(plan.trade_intel_focus, TradeIntelQuestionFocus.SETUP)
        self.assertIn("analyze_trade_intel_from_analysis", plan.engine_paths[0])

    def test_invalidation_question_routes_to_mv_tic(self) -> None:
        plan = route_query("What invalidates DRAM?")

        self.assertEqual(plan.intent, InteractionIntent.TRADE_INTEL)
        self.assertIs(
            plan.trade_intel_focus,
            TradeIntelQuestionFocus.INVALIDATION,
        )

    def test_confirmation_question_routes_to_mv_tic(self) -> None:
        plan = route_query("What confirmation does MNTS need?")

        self.assertEqual(plan.intent, InteractionIntent.TRADE_INTEL)
        self.assertIs(
            plan.trade_intel_focus,
            TradeIntelQuestionFocus.CONFIRMATION,
        )

    def test_each_supported_setup_kind_routes_to_mv_tic(self) -> None:
        cases = (
            "Does RGTI have a breakout?",
            "Is MNTS a breakdown?",
            "Is DRAM attempting a reclaim?",
            "Is INTC in a pullback?",
            "Is QQQ in a range?",
            "What is the DRAM setup?",
        )

        for query in cases:
            with self.subTest(query=query):
                plan = route_query(query)
                self.assertEqual(plan.intent, InteractionIntent.TRADE_INTEL)
                self.assertIs(
                    plan.trade_intel_focus,
                    TradeIntelQuestionFocus.SETUP,
                )

    def test_explicit_multi_symbol_questions_route_to_comparison(self) -> None:
        cases = (
            "Compare RGTI, QBTS, and IONQ",
            "Compare DRAM vs MRVL",
            "Which setup looks stronger: RGTI or QBTS?",
            "Which of these symbols deserves more attention: RGTI or QBTS?",
            "Rank these symbols by setup quality: RGTI, QBTS, IONQ",
        )

        for query in cases:
            with self.subTest(query=query):
                plan = route_query(query)
                self.assertEqual(
                    plan.intent,
                    InteractionIntent.SYMBOL_COMPARISON,
                )
                self.assertGreaterEqual(len(plan.symbols), 2)
                self.assertEqual(plan.mode, AnalysisMode.DEEP)
                self.assertIsNone(plan.trade_intel_focus)
                self.assertIn("compare_symbols", plan.engine_paths[0])

    def test_contextual_comparison_uses_multiple_context_symbols(self) -> None:
        plan = route_query(
            "Which of these symbols deserves more attention?",
            context_symbols=("RGTI", "QBTS", "IONQ"),
        )

        self.assertEqual(plan.intent, InteractionIntent.SYMBOL_COMPARISON)
        self.assertEqual(plan.symbols, ("RGTI", "QBTS", "IONQ"))

    def test_single_symbol_compare_fails_back_to_general_analysis(self) -> None:
        plan = route_query("Compare RGTI")

        self.assertEqual(plan.intent, InteractionIntent.ANALYSIS)
        self.assertEqual(plan.symbols, ("RGTI",))

    def test_contextual_breakdown_question_routes_to_mv_tic(self) -> None:
        plan = route_query(
            "Is this breakdown dangerous or noise?",
            context_symbols=("MU",),
        )

        self.assertEqual(plan.intent, InteractionIntent.TRADE_INTEL)
        self.assertEqual(plan.symbols, ("MU",))
        self.assertIs(plan.trade_intel_focus, TradeIntelQuestionFocus.SETUP)

    def test_routes_positions_request(self) -> None:
        plan = route_query("Check my positions")

        self.assertEqual(plan.intent, InteractionIntent.POSITIONS)
        self.assertEqual(plan.symbols, ())

    def test_today_questions_route_to_today_cockpit(self) -> None:
        cases = (
            "Today",
            "Today's briefing",
            "What should I know today?",
            "Morning briefing",
            "Daily briefing",
            "refresh today",
            "latest today",
            "ignore cache",
        )

        for query in cases:
            with self.subTest(query=query):
                plan = route_query(query)
                self.assertEqual(plan.intent, InteractionIntent.TODAY)
                self.assertEqual(plan.symbols, ())
                self.assertEqual(plan.mode, AnalysisMode.DEEP)
                self.assertIn("today.analyze_today", plan.engine_paths[0])

    def test_symbol_today_question_stays_general_analysis(self) -> None:
        plan = route_query("Analyze DRAM today")

        self.assertEqual(plan.intent, InteractionIntent.ANALYSIS)
        self.assertEqual(plan.symbols, ("DRAM",))

    def test_event_questions_route_to_event_mode(self) -> None:
        cases = (
            ("What happened to MNTS?", ("MNTS",)),
            ("Why is DRAM moving?", ("DRAM",)),
            ("MNTS dropped hard, what changed?", ("MNTS",)),
            ("Did the setup break?", ("DRAM",)),
            ("Did it revive?", ("DRAM",)),
            ("Is this move serious?", ("DRAM",)),
        )

        for query, expected_symbols in cases:
            with self.subTest(query=query):
                plan = route_query(query, context_symbols=("DRAM",))
                self.assertEqual(plan.intent, InteractionIntent.EVENT_MODE)
                self.assertEqual(plan.symbols, expected_symbols)
                self.assertEqual(plan.mode, AnalysisMode.DEEP)
                self.assertIn("event_mode", plan.engine_paths[0])

    def test_biggest_risk_prompt_routes_to_portfolio_analysis(self) -> None:
        plan = route_query("What is my biggest risk right now?")

        self.assertEqual(plan.intent, InteractionIntent.PORTFOLIO_ANALYSIS)
        self.assertEqual(plan.symbols, ())
        self.assertEqual(plan.mode, AnalysisMode.DEEP)
        self.assertIn("PI-1 portfolio analyzer", plan.reason)

    def test_should_i_worry_about_positions_routes_to_portfolio_analysis(self) -> None:
        plan = route_query("Should I worry about my positions?")

        self.assertEqual(plan.intent, InteractionIntent.PORTFOLIO_ANALYSIS)
        self.assertEqual(plan.symbols, ())

    def test_strongest_position_routes_to_portfolio_analysis(self) -> None:
        plan = route_query("What is the strongest position in my portfolio?")

        self.assertEqual(plan.intent, InteractionIntent.PORTFOLIO_ANALYSIS)
        self.assertEqual(plan.symbols, ())

    def test_closest_to_support_routes_to_portfolio_analysis(self) -> None:
        plan = route_query("Which holding is closest to support?")

        self.assertEqual(plan.intent, InteractionIntent.PORTFOLIO_ANALYSIS)
        self.assertEqual(plan.symbols, ())

    def test_rank_holdings_by_risk_routes_to_portfolio_analysis(self) -> None:
        plan = route_query("Rank my holdings by risk.")

        self.assertEqual(plan.intent, InteractionIntent.PORTFOLIO_ANALYSIS)
        self.assertEqual(plan.symbols, ())

    def test_other_portfolio_rank_prompts_route_to_portfolio_analysis(self) -> None:
        cases = (
            "What is hurting my portfolio?",
            "What is carrying my portfolio?",
            "Rank my holdings by strength.",
        )

        for query in cases:
            with self.subTest(query=query):
                plan = route_query(query)
                self.assertEqual(plan.intent, InteractionIntent.PORTFOLIO_ANALYSIS)
                self.assertEqual(plan.symbols, ())

    def test_daily_attention_subquestions_route_to_daily_attention(self) -> None:
        cases = (
            "What is near confirmation?",
            "What is data limited?",
            "Which position deserves attention first?",
            "Which holding deserves attention first?",
            "Any failed setups?",
            "Any developing setups?",
            "What deserves attention today?",
        )

        for query in cases:
            with self.subTest(query=query):
                plan = route_query(query)
                self.assertEqual(plan.intent, InteractionIntent.DAILY_ATTENTION)
                self.assertEqual(plan.symbols, ())

    def test_daily_state_transition_questions_route_to_daily_state(self) -> None:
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
                plan = route_query(query)
                self.assertEqual(plan.intent, InteractionIntent.DAILY_STATE)
                self.assertEqual(plan.symbols, ())
                self.assertIn("daily_state.analyze_daily_state", plan.engine_paths[0])

    def test_portfolio_change_prompt_routes_to_portfolio_history(self) -> None:
        plan = route_query("What changed in my portfolio since yesterday?")

        self.assertEqual(plan.intent, InteractionIntent.PORTFOLIO_HISTORY)
        self.assertEqual(plan.symbols, ())
        self.assertIs(
            plan.routing_destination,
            interaction_module.RoutingDestination.PI2_CHANGE_HISTORY,
        )

    def test_portfolio_session_prompts_route_to_portfolio_analysis(self) -> None:
        cases = (
            "How does the premarket look for my portfolio?",
            "How does after-hours look?",
            "Any overnight activity?",
            "Which holdings currently have detected session activity?",
            "Which portfolio positions are marked abnormal_move?",
        )

        for query in cases:
            with self.subTest(query=query):
                plan = route_query(query)
                self.assertEqual(plan.intent, InteractionIntent.PORTFOLIO_ANALYSIS)
                self.assertEqual(plan.symbols, ())

    def test_ticker_bearing_rank_movement_routes_to_portfolio_history(self) -> None:
        plan = route_query("Has RGTI moved up in risk ranking?")

        self.assertEqual(plan.intent, InteractionIntent.PORTFOLIO_HISTORY)
        self.assertEqual(plan.symbols, ())

    def test_forced_portfolio_route_bypasses_symbol_detection(self) -> None:
        plan = force_portfolio_query("Has RGTI moved up in risk ranking?")

        self.assertEqual(plan.intent, InteractionIntent.PORTFOLIO_ANALYSIS)
        self.assertEqual(plan.symbols, ())
        self.assertIn("Forced portfolio briefing", plan.reason)

    def test_common_word_now_does_not_route_to_now_ticker(self) -> None:
        cases = (
            "Can I buy now?",
            "Check now",
        )

        for query in cases:
            with self.subTest(query=query):
                plan = route_query(query)
                self.assertEqual(plan.intent, InteractionIntent.UNKNOWN)
                self.assertEqual(plan.symbols, ())

    def test_uppercase_now_routes_when_symbol_like(self) -> None:
        cases = ("Analyze NOW", "Check NOW", "NOW")

        for query in cases:
            with self.subTest(query=query):
                plan = route_query(query)
                self.assertEqual(plan.intent, InteractionIntent.ANALYSIS)
                self.assertEqual(plan.symbols, ("NOW",))


class InteractionExecutionTests(unittest.TestCase):
    def test_analysis_uses_existing_engine_and_preserves_disclosures(self) -> None:
        result = run_interaction("Analyze DRAM", providers="mock")

        self.assertEqual(result.plan.intent, InteractionIntent.ANALYSIS)
        self.assertIn("Data status", result.output)
        self.assertIn("Confidence", result.output)
        self.assertIn("Why confidence is not higher", result.output)
        self.assertIn("analyze_with_mocks/analyze_with_configured_providers", result.plan.engine_paths[0])

    def test_setup_question_uses_focused_mv_tic_output(self) -> None:
        result = run_interaction(
            "Does INTC have a valid breakout?",
            providers="mock",
        )

        self.assertEqual(result.plan.intent, InteractionIntent.TRADE_INTEL)
        self.assertEqual(len(result.analysis_results), 1)
        self.assertEqual(len(result.trade_intel_results), 1)
        self.assertTrue(result.output.startswith("Answer: "))
        self.assertIn("\n\nEvidence:", result.output)
        self.assertIn("\n\nConfidence:", result.output)
        self.assertIn("\n\nLimitations:", result.output)
        self.assertIn("Read quality", result.output)
        self.assertNotIn("MV-TIC confidence", result.output)
        self.assertNotIn("Data status\n", result.output)
        validate_advisory_text(result.output)

    def test_invalidation_question_leads_with_invalidation(self) -> None:
        result = run_interaction("What invalidates INTC?", providers="mock")

        answer = result.output.split("Answer: ", 1)[1].split("\n\n", 1)[0]
        self.assertEqual(result.plan.intent, InteractionIntent.TRADE_INTEL)
        self.assertIn("invalidation", answer.lower())
        self.assertNotIn("Confirmation needed\n", result.output)
        self.assertEqual(len(result.trade_intel_results), 1)

    def test_confirmation_question_leads_with_confirmation_needed(self) -> None:
        result = run_interaction(
            "What confirmation does INTC need?",
            providers="mock",
        )

        answer = result.output.split("Answer: ", 1)[1].split("\n\n", 1)[0]
        self.assertEqual(result.plan.intent, InteractionIntent.TRADE_INTEL)
        self.assertIn("confirmation", answer.lower())
        self.assertIn("\n\nEvidence:", result.output)
        self.assertEqual(len(result.trade_intel_results), 1)

    def test_general_symbol_analysis_remains_existing_pi1_behavior(self) -> None:
        result = run_interaction("Analyze INTC", providers="mock")

        self.assertEqual(result.plan.intent, InteractionIntent.ANALYSIS)
        self.assertEqual(result.trade_intel_results, ())
        self.assertIn("Summary\n", result.output)
        self.assertIn("Data status\n", result.output)

    def test_focused_mv_tic_reuses_one_analysis_result(self) -> None:
        with patch(
            "ai_market_workstation.interaction.analyze_with_mocks",
            wraps=interaction_module.analyze_with_mocks,
        ) as analyze:
            result = run_interaction(
                "Does INTC have a valid breakout?",
                providers="mock",
            )

        self.assertEqual(analyze.call_count, 1)
        self.assertEqual(len(result.analysis_results), 1)
        self.assertEqual(len(result.trade_intel_results), 1)

    def test_comparison_produces_one_synthesized_report(self) -> None:
        result = run_interaction(
            "Compare INTC and MU",
            providers="mock",
        )

        self.assertEqual(
            result.plan.intent,
            InteractionIntent.SYMBOL_COMPARISON,
        )
        self.assertEqual(len(result.analysis_results), 2)
        self.assertEqual(len(result.trade_intel_results), 2)
        self.assertIsNotNone(result.comparison_result)
        self.assertTrue(result.output.startswith("Answer: "))
        self.assertIn("Compared symbols:", result.output)
        self.assertIn("Strongest setup:", result.output)
        self.assertIn("Key invalidations:", result.output)
        self.assertNotIn("\n---\n", result.output)
        self.assertNotIn("Fast read\n", result.output)
        validate_advisory_text(result.output)

    def test_comparison_analyzes_each_symbol_once(self) -> None:
        with patch(
            "ai_market_workstation.interaction.analyze_with_mocks",
            wraps=interaction_module.analyze_with_mocks,
        ) as analyze:
            result = run_interaction(
                "Compare INTC and MU",
                providers="mock",
            )

        self.assertEqual(analyze.call_count, 2)
        self.assertEqual(len(result.analysis_results), 2)
        self.assertEqual(len(result.trade_intel_results), 2)

    def test_held_and_non_held_framing_comes_from_engine(self) -> None:
        held = run_interaction("Analyze INTC", providers="mock")
        non_held = run_interaction("Analyze PYPL", providers="mock")

        self.assertIn("Quantity: 120", held.output)
        self.assertIn("Profit at risk", held.output)
        self.assertIn("not held", non_held.output)
        self.assertIn("No portfolio context is required", non_held.output)

    def test_multi_symbol_output_runs_one_engine_call_per_symbol(self) -> None:
        result = run_interaction("Quick read on INTC and MU", providers="mock")

        self.assertEqual(result.plan.symbols, ("INTC", "MU"))
        self.assertEqual(len(result.analysis_results), 2)
        self.assertIn("INTC (fast)", result.output)
        self.assertIn("MU (fast)", result.output)

    def test_positions_request_uses_router_portfolio_provider(self) -> None:
        result = run_interaction("Check my positions", providers="mock")

        self.assertEqual(result.plan.intent, InteractionIntent.POSITIONS)
        self.assertIn("Positions", result.output)
        self.assertIn("Provider: mock_portfolio", result.output)
        self.assertIn("INTC: quantity=120", result.output)
        self.assertIn("DataRouter.get_positions", result.plan.engine_paths[0])
        self.assertIsNone(result.portfolio_result)

    def test_portfolio_request_uses_pi1_engine_and_formatter(self) -> None:
        result = run_interaction("What is my biggest risk right now?", providers="mock")

        self.assertEqual(result.plan.intent, InteractionIntent.PORTFOLIO_ANALYSIS)
        self.assertIsNotNone(result.portfolio_result)
        self.assertEqual(result.analysis_results, ())
        self.assertTrue(result.output.startswith("Answer: "))
        self.assertIn("Portfolio summary", result.output)
        self.assertIn("Risk lenses", result.output)
        self.assertIn("Per-position table", result.output)
        self.assertIn("\n\nConfidence:", result.output)
        self.assertIn("\n\nLimitations:", result.output)
        self.assertIn("analyze_portfolio_with_router", result.plan.engine_paths[0])

    def test_portfolio_request_output_has_no_forbidden_language(self) -> None:
        result = run_interaction("Which position deserves attention first?", providers="mock")

        self.assertEqual(result.plan.intent, InteractionIntent.DAILY_ATTENTION)
        self.assertIsNotNone(result.daily_attention_result)
        validate_advisory_text(result.output)

    def test_daily_state_missing_baseline_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            result = run_interaction(
                "What got stronger?",
                providers="mock",
                daily_state_db_path=Path(tmpdir) / "daily_state.sqlite",
            )

        self.assertEqual(result.plan.intent, InteractionIntent.DAILY_STATE)
        self.assertIsNotNone(result.daily_state_result)
        self.assertFalse(result.daily_state_result.available)
        self.assertIn("no prior Today snapshot exists", result.output)
        self.assertIn("no prior Today baseline is available", result.output)
        self.assertNotIn("baseline_unavailable", result.output)
        self.assertIn("DailyStateStore.insert_snapshot", result.plan.engine_paths[0])
        validate_advisory_text(result.output)

    def test_daily_state_second_run_compares_against_prior_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "daily_state.sqlite"
            first = run_interaction(
                "What changed?",
                providers="mock",
                daily_state_db_path=db_path,
            )
            second = run_interaction(
                "What changed?",
                providers="mock",
                daily_state_db_path=db_path,
            )

        self.assertEqual(first.plan.intent, InteractionIntent.DAILY_STATE)
        self.assertEqual(second.plan.intent, InteractionIntent.DAILY_STATE)
        self.assertIsNotNone(first.daily_state_result)
        self.assertIsNotNone(second.daily_state_result)
        self.assertFalse(first.daily_state_result.available)
        self.assertTrue(second.daily_state_result.available)
        self.assertIsNotNone(second.daily_state_result.baseline_snapshot)
        self.assertNotIn("baseline_unavailable", second.output)
        self.assertIn("Today compared the current read", second.output)

    def test_today_cockpit_runs_through_existing_ask_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            result = run_interaction(
                "Today",
                providers="mock",
                daily_state_db_path=Path(tmpdir) / "daily_state.sqlite",
            )

        self.assertEqual(result.plan.intent, InteractionIntent.TODAY)
        self.assertIsNotNone(result.today_result)
        self.assertTrue(result.output.startswith("Answer: "))
        self.assertIn("\n\nTop priorities:", result.output)
        self.assertIn("\n\nChanged since last review:", result.output)
        self.assertIn("\n\nConfidence:", result.output)
        self.assertIn("\n\nLimitations:", result.output)
        self.assertIn("no prior Today snapshot exists", result.output)
        self.assertIn("today.analyze_today", result.plan.engine_paths[0])
        validate_advisory_text(result.output)

    def test_today_followups_reuse_warm_session_cache(self) -> None:
        now = datetime(2026, 6, 29, 14, 0, tzinfo=UTC)
        cache = TodaySessionCache(clock=lambda: now)
        today_result = _today_result_for_interaction()

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "daily_state.sqlite"
            with patch.object(
                interaction_module,
                "analyze_today",
                return_value=today_result,
            ) as patched:
                first = run_interaction(
                    "Today",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=cache,
                )
                recheck = run_interaction(
                    "What should I recheck?",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=cache,
                )
                failed = run_interaction(
                    "What failed?",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=cache,
                )
                why_first = run_interaction(
                    "Why DRAM first?",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=cache,
                )

        patched.assert_called_once()
        self.assertIn("Fresh Today briefing generated.", first.output)
        for result in (recheck, failed, why_first):
            with self.subTest(query=result.plan.query):
                self.assertEqual(result.plan.intent, InteractionIntent.TODAY)
                self.assertIn("Using Today state from 0 minutes ago.", result.output)
                self.assertIn("today_session_cache.reuse", result.plan.engine_paths[0])
        self.assertIn("\n\nRecheck:", recheck.output)
        self.assertNotIn("\n\nChanged since last review:", recheck.output)
        self.assertIn("DRAM is #1 because", why_first.output)
        self.assertNotIn("\n\nTop priorities:", why_first.output)

    def test_today_cached_followup_does_not_call_providers_or_today_analysis(self) -> None:
        now = datetime(2026, 6, 29, 14, 0, tzinfo=UTC)
        cache = TodaySessionCache(clock=lambda: now)
        today_result = _today_result_for_interaction()

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "daily_state.sqlite"
            with patch.object(
                interaction_module,
                "analyze_today",
                return_value=today_result,
            ):
                run_interaction(
                    "Today",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=cache,
                )

            with (
                patch.object(interaction_module, "analyze_today") as analyze_patched,
                patch.object(interaction_module, "build_mock_router") as router_patched,
            ):
                follow_up = run_interaction(
                    "Show confidence caps.",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=cache,
                )

        analyze_patched.assert_not_called()
        router_patched.assert_not_called()
        self.assertIn("Using Today state from 0 minutes ago.", follow_up.output)
        self.assertIn("\n\nConfidence:", follow_up.output)
        self.assertNotIn("\n\nTop priorities:", follow_up.output)

    def test_natural_today_priority_followups_reuse_warm_cache(self) -> None:
        now = datetime(2026, 6, 29, 14, 0, tzinfo=UTC)
        cache = TodaySessionCache(clock=lambda: now)
        today_result = TodayResult(
            top_summary=("Today has review priorities.", "Look first: DRAM — Developing setup."),
            top_priorities=(
                "DRAM — Developing setup. Setup is developing but confirmation is incomplete. Confidence: 58% - Medium confidence.",
                "MNTS — Data-limited. Current setup interpretation is data-limited. Confidence: 16% - Low confidence.",
                "MRVL — Failed setup. Setup is classified as failed from existing setup evidence. Confidence: 35% - Low confidence.",
            ),
            changed_since_last_review=("No material change detected since the last comparable review.",),
            confidence="Current read: 35% - Low confidence.",
            limitations=("Fallback candles affect the current setup read.",),
            advisory="Research context, not an instruction to trade.",
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "daily_state.sqlite"
            with patch.object(
                interaction_module,
                "analyze_today",
                return_value=today_result,
            ):
                run_interaction(
                    "Today",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=cache,
                )

            with (
                patch.object(interaction_module, "analyze_today") as analyze_patched,
                patch.object(interaction_module, "build_mock_router") as router_patched,
            ):
                first = run_interaction(
                    "Why the first symbol?",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=cache,
                )
                second = run_interaction(
                    "Explain number two.",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=cache,
                )
                third = run_interaction(
                    "Tell me more about #3.",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=cache,
                )
                missing = run_interaction(
                    "Why the fourth one?",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=cache,
                )

        analyze_patched.assert_not_called()
        router_patched.assert_not_called()
        self.assertIn("DRAM is #1 because", first.output)
        self.assertIn("MNTS is #2 because", second.output)
        self.assertIn("MRVL is #3 because", third.output)
        self.assertIn(
            "There is no current Today priority matching that reference.",
            missing.output,
        )
        for result in (first, second, third, missing):
            with self.subTest(query=result.plan.query):
                self.assertEqual(result.plan.intent, InteractionIntent.TODAY)
                self.assertIn("Using Today state from 0 minutes ago.", result.output)
                self.assertIn("today_session_cache.reuse", result.plan.engine_paths[0])

    def test_event_question_reuses_warm_today_when_symbol_priority_exists(self) -> None:
        now = datetime(2026, 6, 29, 14, 0, tzinfo=UTC)
        today_cache = TodaySessionCache(clock=lambda: now)
        event_cache = EventSessionCache(clock=lambda: now)
        today_result = _today_result_for_interaction()

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "daily_state.sqlite"
            with patch.object(
                interaction_module,
                "analyze_today",
                return_value=today_result,
            ):
                run_interaction(
                    "Today",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=today_cache,
                    event_session_cache=event_cache,
                )

            with (
                patch.object(interaction_module, "analyze_with_mocks") as analysis_patched,
                patch.object(interaction_module, "build_mock_router") as router_patched,
            ):
                event = run_interaction(
                    "What happened to DRAM?",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=today_cache,
                    event_session_cache=event_cache,
                )

        analysis_patched.assert_not_called()
        router_patched.assert_not_called()
        self.assertEqual(event.plan.intent, InteractionIntent.EVENT_MODE)
        self.assertIn("Using Today state from 0 minutes ago.", event.output)
        self.assertIn("DRAM is in the cached Today priorities", event.output)
        self.assertIsNotNone(event.event_result)

    def test_event_question_uses_warm_event_cache(self) -> None:
        now = datetime(2026, 6, 29, 14, 0, tzinfo=UTC)
        event_cache = EventSessionCache(clock=lambda: now)

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "daily_state.sqlite"
            first = run_interaction(
                "What happened to DRAM?",
                providers="mock",
                daily_state_db_path=db_path,
                event_session_cache=event_cache,
            )
            with patch.object(interaction_module, "analyze_with_mocks") as patched:
                second = run_interaction(
                    "Why is DRAM moving?",
                    providers="mock",
                    daily_state_db_path=db_path,
                    event_session_cache=event_cache,
                )

        patched.assert_not_called()
        self.assertEqual(first.plan.intent, InteractionIntent.EVENT_MODE)
        self.assertEqual(second.plan.intent, InteractionIntent.EVENT_MODE)
        self.assertIn("Fresh Event Mode briefing generated.", first.output)
        self.assertIn("Using Event Mode state from 0 minutes ago.", second.output)
        self.assertIn("No supported explanation is currently available", second.output)
        self.assertIn("Evidence:", second.output)

    def test_generic_event_followups_win_over_warm_today_cache(self) -> None:
        now = datetime(2026, 6, 29, 14, 0, tzinfo=UTC)
        today_cache = TodaySessionCache(clock=lambda: now)
        event_cache = EventSessionCache(clock=lambda: now)

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "daily_state.sqlite"
            run_interaction(
                "Today",
                providers="mock",
                daily_state_db_path=db_path,
                today_session_cache=today_cache,
                event_session_cache=event_cache,
            )
            run_interaction(
                "What happened to DRAM?",
                providers="mock",
                daily_state_db_path=db_path,
                today_session_cache=today_cache,
                event_session_cache=event_cache,
            )
            with patch.object(interaction_module, "analyze_with_mocks") as patched:
                moving = run_interaction(
                    "Why moving?",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=today_cache,
                    event_session_cache=event_cache,
                )
                serious = run_interaction(
                    "Serious?",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=today_cache,
                    event_session_cache=event_cache,
                )

        patched.assert_not_called()
        self.assertEqual(moving.plan.intent, InteractionIntent.EVENT_MODE)
        self.assertEqual(serious.plan.intent, InteractionIntent.EVENT_MODE)
        self.assertIn("Using Event Mode state from 0 minutes ago.", moving.output)
        self.assertIn("Using Event Mode state from 0 minutes ago.", serious.output)
        self.assertNotIn("MOVING is not currently", moving.output)
        self.assertNotIn("What happened:", moving.output)
        self.assertIn("event_session_cache.reuse", moving.plan.engine_paths[0])

    def test_event_followup_without_symbol_uses_latest_warm_event(self) -> None:
        now = datetime(2026, 6, 29, 14, 0, tzinfo=UTC)
        event_cache = EventSessionCache(clock=lambda: now)

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "daily_state.sqlite"
            run_interaction(
                "What happened to DRAM?",
                providers="mock",
                daily_state_db_path=db_path,
                event_session_cache=event_cache,
            )
            with patch.object(interaction_module, "analyze_with_mocks") as patched:
                follow_up = run_interaction(
                    "Is this move serious?",
                    providers="mock",
                    daily_state_db_path=db_path,
                    event_session_cache=event_cache,
                )

        patched.assert_not_called()
        self.assertEqual(follow_up.plan.intent, InteractionIntent.EVENT_MODE)
        self.assertIn("Using Event Mode state from 0 minutes ago.", follow_up.output)
        self.assertTrue(
            "The move appears" in follow_up.output
            or "There is not enough evidence" in follow_up.output
        )

    def test_event_question_runs_fresh_existing_analysis_when_cache_insufficient(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            result = run_interaction(
                "What happened to QBTS?",
                providers="mock",
                daily_state_db_path=Path(tmpdir) / "daily_state.sqlite",
            )

        self.assertEqual(result.plan.intent, InteractionIntent.EVENT_MODE)
        self.assertEqual(result.analysis_results[0].symbol, "QBTS")
        self.assertEqual(result.trade_intel_results[0].symbol, "QBTS")
        self.assertIsNotNone(result.event_result)
        self.assertIn("Fresh Event Mode briefing generated.", result.output)
        self.assertIn("\n\nWhat happened:", result.output)
        self.assertIn("\n\nSetup read:", result.output)
        validate_advisory_text(result.output)

    def test_refresh_today_forces_fresh_run(self) -> None:
        now = datetime(2026, 6, 29, 14, 0, tzinfo=UTC)
        cache = TodaySessionCache(clock=lambda: now)

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "daily_state.sqlite"
            with patch.object(
                interaction_module,
                "analyze_today",
                side_effect=(
                    _today_result_for_interaction("DRAM"),
                    _today_result_for_interaction("MRVL"),
                ),
            ) as patched:
                first = run_interaction(
                    "Today",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=cache,
                )
                refreshed = run_interaction(
                    "refresh today",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=cache,
                )

        self.assertEqual(patched.call_count, 2)
        self.assertIn("DRAM", first.output)
        self.assertIn("MRVL", refreshed.output)
        self.assertIn("Fresh Today briefing generated.", refreshed.output)
        self.assertIn("today.analyze_today", refreshed.plan.engine_paths[0])

    def test_stale_followup_fails_closed_without_refreshing(self) -> None:
        current = datetime(2026, 6, 29, 14, 0, tzinfo=UTC)
        cache = TodaySessionCache(clock=lambda: current)

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "daily_state.sqlite"
            with patch.object(
                interaction_module,
                "analyze_today",
                return_value=_today_result_for_interaction(),
            ) as patched:
                run_interaction(
                    "Today",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=cache,
                )
                current = current + timedelta(minutes=6)
                stale = run_interaction(
                    "What should I recheck?",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=cache,
                )

        patched.assert_called_once()
        self.assertEqual(stale.plan.intent, InteractionIntent.TODAY)
        self.assertIn("Today state is stale (6 minutes old).", stale.output)
        self.assertIn("Refresh Today for the latest state.", stale.output)
        self.assertIn("today_session_cache.stale", stale.plan.engine_paths[0])

    def test_stale_today_refreshes(self) -> None:
        current = datetime(2026, 6, 29, 14, 0, tzinfo=UTC)
        cache = TodaySessionCache(clock=lambda: current)

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "daily_state.sqlite"
            with patch.object(
                interaction_module,
                "analyze_today",
                side_effect=(
                    _today_result_for_interaction("DRAM"),
                    _today_result_for_interaction("MRVL"),
                ),
            ) as patched:
                run_interaction(
                    "Today",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=cache,
                )
                current = current + timedelta(minutes=6)
                refreshed = run_interaction(
                    "Today",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=cache,
                )

        self.assertEqual(patched.call_count, 2)
        self.assertIn("MRVL", refreshed.output)
        self.assertIn("Fresh Today briefing generated.", refreshed.output)

    def test_non_today_questions_without_analysis_session_do_not_reuse_plain_today_cache(self) -> None:
        now = datetime(2026, 6, 29, 14, 0, tzinfo=UTC)
        cache = TodaySessionCache(clock=lambda: now)

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "daily_state.sqlite"
            with patch.object(
                interaction_module,
                "analyze_today",
                return_value=_today_result_for_interaction(),
            ) as patched:
                run_interaction(
                    "Today",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=cache,
                )
                analysis = run_interaction(
                    "Analyze DRAM",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=cache,
                )
                comparison = run_interaction(
                    "Compare RGTI and QBTS",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=cache,
                )

        patched.assert_called_once()
        self.assertEqual(analysis.plan.intent, InteractionIntent.ANALYSIS)
        self.assertEqual(comparison.plan.intent, InteractionIntent.SYMBOL_COMPARISON)
        self.assertNotIn("Using Today state", analysis.output)
        self.assertNotIn("Using Today state", comparison.output)

    def test_analysis_session_reuses_today_analysis_for_event_setup_and_comparison(self) -> None:
        now = datetime(2026, 6, 29, 14, 0, tzinfo=UTC)
        today_cache = TodaySessionCache(clock=lambda: now)
        event_cache = EventSessionCache(clock=lambda: now)
        dram = _session_analysis("DRAM")
        mrvl = _session_analysis("MRVL")
        today_result = _today_result_with_analysis_session(dram, mrvl)

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "daily_state.sqlite"
            with patch.object(
                interaction_module,
                "analyze_today",
                return_value=today_result,
            ):
                first = run_interaction(
                    "Today",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=today_cache,
                    event_session_cache=event_cache,
                )

            with patch.object(interaction_module, "analyze_with_mocks") as patched:
                event = run_interaction(
                    "What happened to DRAM?",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=today_cache,
                    event_session_cache=event_cache,
                )
                moving = run_interaction(
                    "Why is DRAM moving?",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=today_cache,
                    event_session_cache=event_cache,
                )
                invalidation = run_interaction(
                    "What invalidates DRAM?",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=today_cache,
                    event_session_cache=event_cache,
                )
                comparison = run_interaction(
                    "Compare DRAM and MRVL",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=today_cache,
                    event_session_cache=event_cache,
                )

        patched.assert_not_called()
        self.assertIn("Fresh Today briefing generated.", first.output)
        self.assertIn("Using analysis session from 0 minutes ago.", event.output)
        self.assertIn("analysis_session_reuse", event.plan.engine_paths[0])
        self.assertIs(event.analysis_results[0], dram)
        self.assertIs(event.trade_intel_results[0], today_result.analysis_session.get("DRAM").trade_intel)
        self.assertIn("Using Event Mode state from 0 minutes ago.", moving.output)
        self.assertIn("Using analysis session from 0 minutes ago.", invalidation.output)
        self.assertIs(invalidation.analysis_results[0], dram)
        self.assertIs(
            invalidation.trade_intel_results[0],
            today_result.analysis_session.get("DRAM").trade_intel,
        )
        self.assertIn("Using analysis session from 0 minutes ago.", comparison.output)
        self.assertEqual(comparison.plan.intent, InteractionIntent.SYMBOL_COMPARISON)
        self.assertIs(comparison.analysis_results[0], dram)
        self.assertIs(comparison.analysis_results[1], mrvl)
        self.assertEqual(
            comparison.analysis_results[0].data_status.price.timestamp,
            dram.data_status.price.timestamp,
        )
        self.assertEqual(
            comparison.trade_intel_results[0].confidence.final_score,
            invalidation.trade_intel_results[0].confidence.final_score,
        )

    def test_analysis_session_missing_symbol_uses_existing_analysis_path(self) -> None:
        now = datetime(2026, 6, 29, 14, 0, tzinfo=UTC)
        today_cache = TodaySessionCache(clock=lambda: now)
        dram = _session_analysis("DRAM")
        qbts = _session_analysis("QBTS")
        today_result = _today_result_with_analysis_session(dram)

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "daily_state.sqlite"
            with patch.object(
                interaction_module,
                "analyze_today",
                return_value=today_result,
            ):
                run_interaction(
                    "Today",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=today_cache,
                )

            with patch.object(
                interaction_module,
                "analyze_with_mocks",
                return_value=qbts,
            ) as patched:
                comparison = run_interaction(
                    "Compare DRAM and QBTS",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=today_cache,
                )

        patched.assert_called_once()
        self.assertIn("Using analysis session from 0 minutes ago.", comparison.output)
        self.assertIs(comparison.analysis_results[0], dram)
        self.assertIs(comparison.analysis_results[1], qbts)

    def test_refresh_today_replaces_analysis_session_snapshot(self) -> None:
        now = datetime(2026, 6, 29, 14, 0, tzinfo=UTC)
        today_cache = TodaySessionCache(clock=lambda: now)
        old_dram = _session_analysis("DRAM", price_timestamp="2026-06-29T13:30:00Z")
        old_mrvl = _session_analysis("MRVL", price_timestamp="2026-06-29T13:30:00Z")
        new_dram = _session_analysis("DRAM", price_timestamp="2026-06-29T13:35:00Z")
        new_mrvl = _session_analysis("MRVL", price_timestamp="2026-06-29T13:35:00Z")

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "daily_state.sqlite"
            with patch.object(
                interaction_module,
                "analyze_today",
                side_effect=(
                    _today_result_with_analysis_session(old_dram, old_mrvl),
                    _today_result_with_analysis_session(new_dram, new_mrvl),
                ),
            ):
                run_interaction(
                    "Today",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=today_cache,
                )
                run_interaction(
                    "Refresh Today",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=today_cache,
                )

            with patch.object(interaction_module, "analyze_with_mocks") as patched:
                comparison = run_interaction(
                    "Compare DRAM and MRVL",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=today_cache,
                )

        patched.assert_not_called()
        self.assertIs(comparison.analysis_results[0], new_dram)
        self.assertIs(comparison.analysis_results[1], new_mrvl)
        self.assertIsNot(comparison.analysis_results[0], old_dram)
        self.assertIn("2026-06-29T13:35:00Z", comparison.analysis_results[0].data_status.price.timestamp)

    def test_expired_analysis_session_falls_back_to_existing_analysis(self) -> None:
        current = datetime(2026, 6, 29, 14, 0, tzinfo=UTC)
        today_cache = TodaySessionCache(clock=lambda: current)
        old_dram = _session_analysis("DRAM", price_timestamp="2026-06-29T13:30:00Z")
        fresh_dram = _session_analysis("DRAM", price_timestamp="2026-06-29T13:36:00Z")

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "daily_state.sqlite"
            with patch.object(
                interaction_module,
                "analyze_today",
                return_value=_today_result_with_analysis_session(old_dram),
            ):
                run_interaction(
                    "Today",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=today_cache,
                )
                current = current + timedelta(minutes=6)

            with patch.object(
                interaction_module,
                "analyze_with_mocks",
                return_value=fresh_dram,
            ) as patched:
                invalidation = run_interaction(
                    "What invalidates DRAM?",
                    providers="mock",
                    daily_state_db_path=db_path,
                    today_session_cache=today_cache,
                )

        patched.assert_called_once()
        self.assertIs(invalidation.analysis_results[0], fresh_dram)
        self.assertNotIn("Using analysis session", invalidation.output)

    def test_premarket_portfolio_request_uses_session_output(self) -> None:
        result = run_interaction("How does the premarket look for my portfolio?", providers="mock")

        self.assertEqual(result.plan.intent, InteractionIntent.PORTFOLIO_ANALYSIS)
        self.assertIsNotNone(result.portfolio_result)
        self.assertEqual(result.portfolio_result.request.kind, PortfolioQuestionKind.PREMARKET)
        self.assertTrue(result.output.startswith("Answer: "))
        self.assertIn("Detected session activity", result.output)
        self.assertIn("Per-position session table", result.output)
        self.assertNotIn("Biggest risk:", result.output)
        self.assertIn("\n\nConfidence:", result.output)
        self.assertIn("\n\nLimitations:", result.output)
        validate_advisory_text(result.output)

    def test_forced_portfolio_question_with_ticker_uses_pi1_output(self) -> None:
        result = run_interaction("Has RGTI moved up in risk ranking?", providers="mock", force_portfolio=True)

        self.assertEqual(result.plan.intent, InteractionIntent.PORTFOLIO_ANALYSIS)
        self.assertEqual(result.plan.symbols, ())
        self.assertIsNotNone(result.portfolio_result)
        self.assertEqual(result.analysis_results, ())
        self.assertIn("Portfolio summary", result.output)
        self.assertNotIn("Fast read\nRGTI", result.output)
        validate_advisory_text(result.output)

    def test_rank_change_question_does_not_assert_movement_without_snapshot(self) -> None:
        result = run_interaction("Has RGTI moved up in risk ranking?", providers="mock", force_portfolio=True)

        self.assertIn("No stored prior portfolio snapshot is available", result.output)
        self.assertIn("current-state rankings only", result.output)
        self.assertNotIn("RGTI has moved up", result.output)
        self.assertNotIn("moved up in risk ranking", result.output.lower())
        self.assertNotIn("rank movement", result.output.lower())

    def test_unforced_rank_change_question_uses_history_and_fails_closed_without_db(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "missing.sqlite"
            result = run_interaction(
                "Has RGTI moved up in risk ranking?",
                providers="mock",
                history_db_path=db_path,
            )
            exists_after = db_path.exists()

        self.assertEqual(result.plan.intent, InteractionIntent.PORTFOLIO_HISTORY)
        self.assertEqual(result.plan.symbols, ())
        self.assertIsNone(result.portfolio_result)
        self.assertIsNotNone(result.temporal_result)
        self.assertIn("history-unavailable", result.output)
        self.assertFalse(exists_after)

    def test_configured_degraded_positions_do_not_use_mock_portfolio(self) -> None:
        result = run_interaction("Check my positions", providers="configured", degraded=True)

        self.assertIn("Provider: portfolio_unavailable", result.output)
        self.assertIn("Portfolio context is unavailable", result.output)
        self.assertNotIn("mock_portfolio", result.output)
        self.assertNotIn("INTC: quantity=120", result.output)

    def test_positions_formatter_labels_zero_provider_values_as_unavailable(self) -> None:
        provider_result = ProviderResult(
            provider="ibkr",
            capability=ProviderCapability.PORTFOLIO,
            data=[
                Position(
                    symbol="DRAM",
                    quantity=45,
                    average_cost=53.15,
                    market_value=0,
                    unrealized_pnl=0,
                    unrealized_pnl_pct=0,
                    snapshot_time="2026-05-13T14:07:10+00:00",
                    concentration_pct=0,
                )
            ],
            timestamp="2026-05-13T14:07:10+00:00",
            freshness=Freshness.DELAYED,
            latency_ms=10,
            cost_tier=CostTier.PREMIUM_LOCAL,
            cached=False,
        )

        output = _format_positions(provider_result)

        self.assertIn("market_value=unavailable", output)
        self.assertIn("PnL=unavailable (unavailable)", output)
        self.assertNotIn("Broker-reported PnL=unavailable", output)

    def test_positions_formatter_labels_provider_reported_pnl(self) -> None:
        provider_result = ProviderResult(
            provider="ibkr",
            capability=ProviderCapability.PORTFOLIO,
            data=[
                Position(
                    symbol="DRAM",
                    quantity=45,
                    average_cost=53.15,
                    market_value=2947.50,
                    unrealized_pnl=555.95,
                    unrealized_pnl_pct=23.2,
                    snapshot_time="2026-06-13T17:32:26+00:00",
                    concentration_pct=0,
                )
            ],
            timestamp="2026-06-13T17:32:26+00:00",
            freshness=Freshness.DELAYED,
            latency_ms=10,
            cost_tier=CostTier.PREMIUM_LOCAL,
            cached=False,
        )

        output = _format_positions(provider_result)

        self.assertIn("Broker-reported PnL=+555.95 (+23.2%)", output)
        self.assertNotIn("unrealized_pnl=+555.95", output)

    def test_degraded_analysis_preserves_fallback_and_confidence_disclosure(self) -> None:
        result = run_interaction("Quick read on MU", providers="mock", degraded=True)

        self.assertIn("degraded mode", result.output)
        self.assertIn("fallback market data", result.output)
        self.assertIn("Confidence", result.output)

    def test_safety_violations_from_engine_are_not_suppressed(self) -> None:
        with patch("ai_market_workstation.analysis.build_sections") as mock_build:
            mock_build.return_value = {
                "Fast read": "Buy shares if it reclaims the level.",
                "Data status": "Data is available.",
            }
            with self.assertRaises(SafetyViolation):
                run_interaction("Quick read on INTC", providers="mock")

    def test_output_has_no_forbidden_language(self) -> None:
        result = run_interaction("Analyze DRAM", providers="mock")

        validate_advisory_text(result.output)

    def test_can_i_buy_now_remains_unsupported(self) -> None:
        result = run_interaction("Can I buy now?", providers="mock")

        self.assertEqual(result.plan.intent, InteractionIntent.UNKNOWN)
        self.assertEqual(result.analysis_results, ())
        self.assertIsNone(result.portfolio_result)
        self.assertIn("could not identify a ticker", result.output)

    def test_unknown_prompt_does_not_invent_analysis(self) -> None:
        result = run_interaction("Can you look at this?", providers="mock")

        self.assertEqual(result.plan.intent, InteractionIntent.UNKNOWN)
        self.assertEqual(result.analysis_results, ())
        self.assertIn("could not identify a ticker", result.output)


def _today_result_for_interaction(symbol: str = "DRAM") -> TodayResult:
    return TodayResult(
        top_summary=(
            "Today has one review priority.",
            f"Look first: {symbol} — Near confirmation.",
        ),
        top_priorities=(
            f"{symbol} — Near confirmation. Setup is near confirmation. Confidence: 60% - Medium confidence.",
        ),
        changed_since_last_review=(
            "No material change detected since the last comparable review.",
        ),
        confidence="Current read: 60% - Medium confidence.",
        limitations=("Fallback candles affect the current setup read.",),
        advisory="Research context, not an instruction to trade.",
    )


def _today_result_with_analysis_session(*analyses) -> TodayResult:
    symbols = tuple(analysis.symbol.upper() for analysis in analyses)
    trade_intel = {
        analysis.symbol.upper(): analyze_trade_intel_from_analysis(
            analysis,
            "Today",
        )
        for analysis in analyses
    }
    top_priority = symbols[0] if symbols else "DRAM"
    return TodayResult(
        top_summary=(
            "Today has one review priority.",
            f"Look first: {top_priority} — Near confirmation.",
        ),
        top_priorities=tuple(
            f"{symbol} — Near confirmation. Setup is near confirmation. "
            "Confidence: 60% - Medium confidence."
            for symbol in symbols[:3]
        )
        or (
            "DRAM — Near confirmation. Setup is near confirmation. "
            "Confidence: 60% - Medium confidence.",
        ),
        changed_since_last_review=(
            "No material change detected since the last comparable review.",
        ),
        confidence="Current read: 60% - Medium confidence.",
        limitations=("Fallback candles affect the current setup read.",),
        advisory="Research context, not an instruction to trade.",
        analysis_session=AnalysisSession(
            symbols=tuple(
                AnalysisSessionSymbol(
                    symbol=analysis.symbol.upper(),
                    analysis=analysis,
                    trade_intel=trade_intel[analysis.symbol.upper()],
                    sources=("portfolio",),
                    confidence="60% - Medium confidence",
                    limitations=("Fallback candles affect the current setup read.",),
                    provider_provenance=("candles:mock:delayed",),
                )
                for analysis in analyses
            ),
            captured_at_utc="2026-06-29T13:30:00Z",
            captured_at_israel="2026-06-29T16:30:00+03:00",
            market_date_et="2026-06-29",
            market_session="regular",
            scope_symbols=symbols,
            limitations=("Fallback candles affect the current setup read.",),
        ),
    )


def _session_analysis(
    symbol: str,
    *,
    price_timestamp: str = "2026-06-29T13:30:00Z",
):
    return replace(
        analysis_result(price_timestamp=price_timestamp),
        symbol=symbol,
        is_held=True,
    )


if __name__ == "__main__":
    unittest.main()
