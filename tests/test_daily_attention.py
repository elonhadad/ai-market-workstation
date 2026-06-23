from __future__ import annotations

import tempfile
import unittest
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from ai_market_workstation.daily_attention import (
    DAILY_ATTENTION_MAX_SYMBOLS,
    AttentionLane,
    DailyAttentionScopeError,
    LocalWatchlist,
    analyze_daily_attention,
    format_daily_attention,
    load_daily_attention_config,
    resolve_daily_attention_scope,
)
from ai_market_workstation.models import (
    AnalysisMode,
    Freshness,
    PortfolioAnalysisRequest,
    PortfolioAnalysisResult,
    PortfolioConfidenceBreakdown,
    PortfolioPositionAssessment,
    PortfolioQuestionKind,
    PortfolioRankingItem,
)
from tests.fixtures.trade_intel_fixtures import (
    analysis_result,
    pattern,
    price_level,
    technical_analysis,
)


def _analysis(
    symbol: str,
    *,
    confidence_score: int = 78,
    technical=None,
    candle_freshness: Freshness = Freshness.REALTIME,
    price_timestamp: str = "2026-06-23T14:00:00-04:00",
):
    return replace(
        analysis_result(
            technical=technical or technical_analysis(),
            confidence_score=confidence_score,
            candle_freshness=candle_freshness,
            price_timestamp=price_timestamp,
        ),
        symbol=symbol,
        is_held=True,
    )


def _assessment(symbol: str, analysis) -> PortfolioPositionAssessment:
    return PortfolioPositionAssessment(
        symbol=symbol,
        quantity=10,
        market_value=1000,
        pnl=-50,
        pnl_pct=-5,
        pnl_source="broker_reported",
        concentration_pct=5,
        correlation_cluster=None,
        latest_price=100,
        support=95,
        resistance=105,
        distance_to_support_pct=5,
        technical_score=analysis.confidence.technical,
        technical_trend="mixed",
        confidence_score=analysis.confidence.final_score,
        confidence_band=analysis.confidence.band,
        freshness=analysis.data_status.price.freshness,
        analysis=analysis,
    )


def _portfolio_result(
    analyses: tuple,
    *,
    available: bool = True,
    attention_symbol: str | None = None,
    limitations: tuple[str, ...] = (),
) -> PortfolioAnalysisResult:
    assessments = tuple(
        _assessment(analysis.symbol, analysis)
        for analysis in analyses
    )
    attention = (
        PortfolioRankingItem(
            symbol=attention_symbol,
            score=80,
            label="highest existing PI-1 attention priority",
            explanation="fixture",
            evidence=("Existing PI-1 attention evidence.",),
            method="fixture",
        )
        if attention_symbol is not None
        else None
    )
    confidence = PortfolioConfidenceBreakdown(
        final_score=55 if available else 20,
        band="Medium confidence" if available else "Low confidence",
        data=60,
        portfolio=60 if available else 0,
        technical=60,
        freshness=60,
        coverage=100 if available else 0,
        caps_applied=("stale_data_in_portfolio:75",) if available else ("portfolio_unavailable",),
        reason="Fixture PI-1 confidence.",
    )
    return PortfolioAnalysisResult(
        request=PortfolioAnalysisRequest(
            question="What deserves my attention today?",
            kind=PortfolioQuestionKind.ATTENTION,
            mode=AnalysisMode.DEEP,
        ),
        positions_provider="fixture",
        positions_freshness=Freshness.RECENT_CACHE if available else Freshness.UNAVAILABLE,
        positions_timestamp="2026-06-23T14:00:00-04:00" if available else None,
        positions_available=available,
        assessments=assessments if available else (),
        rankings=None,
        confidence=confidence,
        summary="Fixture portfolio.",
        biggest_risk=attention,
        strongest_current_read=None,
        attention_first=attention,
        changed_latest_session="No stored prior portfolio snapshot is available.",
        limitations=limitations,
        sections={},
    )


def _write_config(path: Path, *, symbols: tuple[str, ...]) -> None:
    symbol_lines = "\n".join(f"        - {symbol}" for symbol in symbols)
    path.write_text(
        "daily_attention:\n"
        "  enabled_watchlists:\n"
        "    focus:\n"
        "      symbols:\n"
        f"{symbol_lines}\n"
    )


class DailyAttentionScopeTests(unittest.TestCase):
    def test_holdings_only_are_always_included(self) -> None:
        scope = resolve_daily_attention_scope(("DRAM", "MNTS"), ())

        self.assertEqual(
            tuple(item.symbol for item in scope.symbols),
            ("DRAM", "MNTS"),
        )
        self.assertEqual(scope.symbols[0].sources, ("portfolio",))
        self.assertEqual(scope.enabled_watchlists, ())

    def test_enabled_watchlists_are_loaded_and_combined(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "symbols.yaml"
            _write_config(path, symbols=("RGTI", "QBTS"))

            enabled_watchlists = load_daily_attention_config(path)
            scope = resolve_daily_attention_scope(
                ("DRAM",),
                enabled_watchlists,
            )

        self.assertEqual(
            tuple(item.symbol for item in scope.symbols),
            ("DRAM", "RGTI", "QBTS"),
        )
        self.assertEqual(scope.enabled_watchlists, ("focus",))

    def test_duplicate_symbols_preserve_all_source_provenance(self) -> None:
        scope = resolve_daily_attention_scope(
            ("RGTI", "DRAM"),
            (
                LocalWatchlist("focus", ("RGTI", "QBTS")),
                LocalWatchlist("secondary", ("RGTI", "DRAM")),
            ),
        )

        by_symbol = {item.symbol: item for item in scope.symbols}
        self.assertEqual(
            tuple(by_symbol),
            ("RGTI", "DRAM", "QBTS"),
        )
        self.assertEqual(
            by_symbol["RGTI"].sources,
            ("portfolio", "watchlist:focus", "watchlist:secondary"),
        )
        self.assertEqual(
            by_symbol["DRAM"].sources,
            ("portfolio", "watchlist:secondary"),
        )

    def test_cap_exceeded_fails_closed_without_truncation(self) -> None:
        symbols = tuple(f"S{index:02d}" for index in range(DAILY_ATTENTION_MAX_SYMBOLS + 1))

        with self.assertRaisesRegex(
            DailyAttentionScopeError,
            "no symbols were truncated",
        ):
            resolve_daily_attention_scope(
                (),
                (LocalWatchlist("too_large", symbols),),
            )


class DailyAttentionOrchestrationTests(unittest.TestCase):
    def test_pi1_runs_once_and_held_analysis_is_reused(self) -> None:
        held = _analysis(
            "DRAM",
            technical=technical_analysis(
                resistance=price_level(100.3, "resistance"),
            ),
        )
        watch = replace(
            _analysis(
                "RGTI",
                technical=technical_analysis(
                    higher_trend="up",
                    lower_trend="down",
                    support=price_level(99.7, "support"),
                ),
            ),
            is_held=False,
        )
        portfolio = _portfolio_result((held,), attention_symbol="DRAM")

        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "symbols.yaml"
            _write_config(path, symbols=("DRAM", "RGTI"))
            with (
                patch(
                    "ai_market_workstation.daily_attention.analyze_portfolio_with_router",
                    return_value=portfolio,
                ) as pi1,
                patch(
                    "ai_market_workstation.daily_attention.analyze_with_router",
                    return_value=watch,
                ) as analyze_symbol,
            ):
                result = analyze_daily_attention(
                    "What deserves my attention today?",
                    object(),
                    symbols_config_path=path,
                    now=datetime.fromisoformat("2026-06-23T14:00:00-04:00"),
                )

        pi1.assert_called_once()
        analyze_symbol.assert_called_once()
        self.assertEqual(analyze_symbol.call_args.args[0].symbol, "RGTI")
        self.assertEqual(
            tuple(item.symbol for item in result.scope.symbols),
            ("DRAM", "RGTI"),
        )
        self.assertEqual(
            result.scope.symbols[0].sources,
            ("portfolio", "watchlist:focus"),
        )
        lanes = {(item.symbol, item.attention_lane) for item in result.items}
        self.assertIn(("DRAM", AttentionLane.PORTFOLIO_ATTENTION), lanes)
        self.assertIn(("DRAM", AttentionLane.NEAR_CONFIRMATION), lanes)
        self.assertIn(("RGTI", AttentionLane.DEVELOPING_SETUP), lanes)

    def test_portfolio_provider_failure_fails_closed_before_watchlist_analysis(self) -> None:
        portfolio = _portfolio_result(
            (),
            available=False,
            limitations=("Portfolio provider unavailable.",),
        )
        with (
            patch(
                "ai_market_workstation.daily_attention.analyze_portfolio_with_router",
                return_value=portfolio,
            ),
            patch(
                "ai_market_workstation.daily_attention.analyze_with_router",
            ) as analyze_symbol,
        ):
            result = analyze_daily_attention(
                "What deserves my attention today?",
                object(),
            )

        self.assertFalse(result.available)
        self.assertIsNone(result.scope)
        self.assertEqual(result.items, ())
        analyze_symbol.assert_not_called()
        self.assertIn("portfolio-first", result.limitations[0])

    def test_missing_held_analysis_fails_closed_without_reanalysis(self) -> None:
        held = _analysis("DRAM")
        portfolio = _portfolio_result((held,), attention_symbol="DRAM")
        portfolio = replace(
            portfolio,
            assessments=(
                replace(portfolio.assessments[0], analysis=None),
            ),
        )

        with (
            patch(
                "ai_market_workstation.daily_attention.analyze_portfolio_with_router",
                return_value=portfolio,
            ),
            patch(
                "ai_market_workstation.daily_attention.analyze_with_router",
            ) as analyze_symbol,
        ):
            result = analyze_daily_attention(
                "What deserves my attention today?",
                object(),
            )

        analyze_symbol.assert_not_called()
        self.assertEqual(len(result.items), 1)
        self.assertIs(result.items[0].attention_lane, AttentionLane.DATA_LIMITED)
        self.assertIn(
            "analysis is unavailable",
            result.items[0].evidence[0],
        )

    def test_cap_exceeded_stops_before_nonheld_analysis(self) -> None:
        held = _analysis("DRAM")
        portfolio = _portfolio_result((held,), attention_symbol="DRAM")
        watchlist_symbols = tuple(
            f"S{index:02d}" for index in range(DAILY_ATTENTION_MAX_SYMBOLS)
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "symbols.yaml"
            _write_config(path, symbols=watchlist_symbols)
            with (
                patch(
                    "ai_market_workstation.daily_attention.analyze_portfolio_with_router",
                    return_value=portfolio,
                ),
                patch(
                    "ai_market_workstation.daily_attention.analyze_with_router",
                ) as analyze_symbol,
            ):
                result = analyze_daily_attention(
                    "What deserves my attention today?",
                    object(),
                    symbols_config_path=path,
                )

        self.assertFalse(result.available)
        analyze_symbol.assert_not_called()
        self.assertIn("no symbols were truncated", result.limitations[0])

    def test_stale_current_date_session_context_is_disclosed(self) -> None:
        analysis = _analysis(
            "DRAM",
            technical=technical_analysis(
                resistance=price_level(100.3, "resistance"),
            ),
            price_timestamp="2026-06-23T08:00:00-04:00",
        )
        portfolio = _portfolio_result((analysis,), attention_symbol="DRAM")

        with patch(
            "ai_market_workstation.daily_attention.analyze_portfolio_with_router",
            return_value=portfolio,
        ):
            result = analyze_daily_attention(
                "What deserves my attention today?",
                object(),
                now=datetime.fromisoformat("2026-06-23T08:00:00-04:00"),
            )

        limitations = "\n".join(
            limitation
            for item in result.items
            for limitation in item.limitations
        )
        self.assertIn("not 2026-06-23", limitations)

    def test_all_low_confidence_symbols_are_data_limited(self) -> None:
        analyses = (
            _analysis("DRAM", confidence_score=30),
            _analysis("MNTS", confidence_score=30),
        )
        portfolio = _portfolio_result(analyses, attention_symbol="DRAM")

        with patch(
            "ai_market_workstation.daily_attention.analyze_portfolio_with_router",
            return_value=portfolio,
        ):
            result = analyze_daily_attention(
                "What deserves my attention today?",
                object(),
                now=datetime.fromisoformat("2026-06-23T14:00:00-04:00"),
            )

        self.assertEqual(
            {item.attention_lane for item in result.items},
            {AttentionLane.DATA_LIMITED},
        )
        output = format_daily_attention(result)
        self.assertIn("All 2 scoped symbols are data-limited", output)
        self.assertIn("Base analysis confidence 30%", output)

    def test_low_pi1_confidence_does_not_create_portfolio_attention_claim(self) -> None:
        analysis = _analysis("DRAM")
        portfolio = _portfolio_result((analysis,), attention_symbol="DRAM")
        portfolio = replace(
            portfolio,
            confidence=replace(
                portfolio.confidence,
                final_score=35,
                band="Low confidence",
            ),
        )

        with patch(
            "ai_market_workstation.daily_attention.analyze_portfolio_with_router",
            return_value=portfolio,
        ):
            result = analyze_daily_attention(
                "What deserves my attention today?",
                object(),
                now=datetime.fromisoformat("2026-06-23T14:00:00-04:00"),
            )

        self.assertFalse(
            any(
                item.attention_lane is AttentionLane.PORTFOLIO_ATTENTION
                for item in result.items
            )
        )
        self.assertTrue(
            any(
                item.attention_lane is AttentionLane.DATA_LIMITED
                for item in result.items
            )
        )

    def test_failed_setup_uses_existing_mv_tic_status(self) -> None:
        failed = _analysis(
            "DRAM",
            technical=technical_analysis(
                resistance=price_level(100.3, "resistance"),
                patterns=(pattern("failed_breakout", direction="bearish"),),
            ),
        )
        portfolio = _portfolio_result((failed,), attention_symbol=None)

        with patch(
            "ai_market_workstation.daily_attention.analyze_portfolio_with_router",
            return_value=portfolio,
        ):
            result = analyze_daily_attention(
                "What deserves my attention today?",
                object(),
                now=datetime.fromisoformat("2026-06-23T14:00:00-04:00"),
            )

        self.assertEqual(len(result.items), 1)
        self.assertIs(result.items[0].attention_lane, AttentionLane.FAILED_SETUP)


class DailyAttentionFormatterTests(unittest.TestCase):
    def test_report_is_conclusion_first_safe_and_deterministic(self) -> None:
        analysis = _analysis(
            "DRAM",
            technical=technical_analysis(
                resistance=price_level(100.3, "resistance"),
            ),
        )
        portfolio = _portfolio_result((analysis,), attention_symbol="DRAM")

        with patch(
            "ai_market_workstation.daily_attention.analyze_portfolio_with_router",
            return_value=portfolio,
        ):
            result = analyze_daily_attention(
                "What deserves my attention today?",
                object(),
                now=datetime.fromisoformat("2026-06-23T14:00:00-04:00"),
            )

        expected = format_daily_attention(result)
        self.assertTrue(expected.startswith("Answer\n"))
        for section in (
            "Portfolio Attention",
            "Near Confirmation",
            "Failed Setup",
            "Developing Setup",
            "Data Limited",
            "Confidence",
            "Limitations",
            "Advisory",
        ):
            self.assertIn(f"\n\n{section}\n", expected)
        self.assertIn("stale_data_in_portfolio:75", expected)
        self.assertIn("Research context, not an instruction to trade.", expected)
        for _ in range(10):
            self.assertEqual(format_daily_attention(result), expected)


if __name__ == "__main__":
    unittest.main()
