from __future__ import annotations

import tempfile
import unittest
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from ai_market_workstation.analysis import analyze_with_router
from ai_market_workstation.daily_attention import (
    DAILY_ATTENTION_MAX_SYMBOLS,
    AttentionLane,
    DailyAttentionItem,
    DailyAttentionResult,
    DailyAttentionScope,
    DailyAttentionScopeError,
    DailyAttentionScopeSymbol,
    LocalWatchlist,
    analyze_daily_attention,
    format_daily_attention,
    load_daily_attention_config,
    resolve_daily_attention_scope,
)
from ai_market_workstation.interaction import run_interaction
from ai_market_workstation.models import (
    AnalysisMode,
    AnalysisRequest,
    Candle,
    CostTier,
    Freshness,
    NewsItem,
    PortfolioAnalysisRequest,
    PortfolioAnalysisResult,
    PortfolioConfidenceBreakdown,
    PortfolioPositionAssessment,
    PortfolioQuestionKind,
    PortfolioRankingItem,
    PortfolioScope,
    PortfolioSnapshot,
    PortfolioSnapshotPosition,
    PortfolioSnapshotVersionMetadata,
    Position,
    ProviderCapability,
    ProviderResult,
    Quote,
    SnapshotKind,
)
from ai_market_workstation.router import DataRouter, RouterMetrics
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


def _portfolio_snapshot(symbols: tuple[str, ...]) -> PortfolioSnapshot:
    return PortfolioSnapshot(
        snapshot_id=42,
        scope=PortfolioScope(
            portfolio_scope_id="default",
            account_alias_hash=None,
            label="Fixture portfolio",
        ),
        snapshot_kind=SnapshotKind.CAPTURE,
        review_note=None,
        captured_at_utc="2026-06-22T18:00:00Z",
        captured_at_israel="2026-06-22T21:00:00+03:00",
        market_date_et="2026-06-22",
        market_session="after_hours",
        source="fixture",
        positions_provider="fixture_portfolio",
        positions_freshness=Freshness.RECENT_CACHE,
        positions_timestamp="2026-06-22T18:00:00Z",
        position_count=len(symbols),
        total_market_value=None,
        total_broker_reported_pnl=None,
        total_estimated_pnl=None,
        portfolio_confidence=60,
        confidence_band="Medium confidence",
        version=PortfolioSnapshotVersionMetadata(
            snapshot_schema_version=1,
            engine_version="test",
            confidence_model_version="test",
            pi_version="test",
        ),
        positions=tuple(
            PortfolioSnapshotPosition(
                canonical_symbol=symbol,
                provider_symbol=symbol,
                instrument_id=None,
                currency="USD",
                security_type="STK",
                quantity=10,
                market_value=None,
                broker_pnl=None,
                broker_pnl_pct=None,
                pnl_source="unavailable",
                support_distance_pct=None,
                support=None,
                latest_price=None,
                technical_score=None,
                technical_trend=None,
                attention_score=None,
                data_quality_score=None,
                confidence_score=50,
                confidence_band="Medium confidence",
                freshness=Freshness.RECENT_CACHE,
            )
            for symbol in symbols
        ),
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


class _PolicyQuoteProvider:
    name = "fixture_quote"

    def __init__(self) -> None:
        self.calls: list[str] = []

    def get_quote(self, symbol: str) -> ProviderResult[Quote]:
        upper = symbol.upper()
        self.calls.append(upper)
        quote = Quote(
            upper,
            100.0,
            "2026-06-23T14:00:00Z",
            volume=1000,
            prior_session_comparison_close=99.0,
        )
        return ProviderResult(
            provider=self.name,
            capability=ProviderCapability.QUOTE,
            data=quote,
            timestamp=quote.timestamp,
            freshness=Freshness.DELAYED,
            latency_ms=1,
            cost_tier=CostTier.CACHE,
            cached=False,
        )


class _PolicyNewsProvider:
    name = "fixture_news"

    def __init__(self) -> None:
        self.calls: list[str] = []

    def get_news(self, symbol: str) -> ProviderResult[list[NewsItem]]:
        upper = symbol.upper()
        self.calls.append(upper)
        return ProviderResult(
            provider=self.name,
            capability=ProviderCapability.NEWS,
            data=[],
            timestamp="2026-06-23T14:00:00Z",
            freshness=Freshness.RECENT_CACHE,
            latency_ms=1,
            cost_tier=CostTier.CACHE,
            cached=False,
        )


class _PolicyPortfolioProvider:
    name = "fixture_portfolio"

    def __init__(self, symbols: tuple[str, ...] = ("DRAM",)) -> None:
        self.positions = tuple(
            Position(
                symbol=symbol,
                quantity=10,
                average_cost=90.0,
                market_value=1000.0,
                unrealized_pnl=100.0,
                unrealized_pnl_pct=10.0,
                snapshot_time="2026-06-23T14:00:00Z",
                concentration_pct=5.0,
                correlation_cluster=None,
            )
            for symbol in symbols
        )

    def get_positions(self) -> ProviderResult[list[Position]]:
        return ProviderResult(
            provider=self.name,
            capability=ProviderCapability.PORTFOLIO,
            data=list(self.positions),
            timestamp="2026-06-23T14:00:00Z",
            freshness=Freshness.DELAYED,
            latency_ms=1,
            cost_tier=CostTier.CACHE,
            cached=False,
        )

    def get_position(self, symbol: str) -> ProviderResult[Position]:
        upper = symbol.upper()
        position = next((item for item in self.positions if item.symbol == upper), None)
        return ProviderResult(
            provider=self.name,
            capability=ProviderCapability.POSITION,
            data=position,
            timestamp="2026-06-23T14:00:00Z",
            freshness=Freshness.DELAYED,
            latency_ms=1,
            cost_tier=CostTier.CACHE,
            cached=False,
        )


class _PolicyCandleProvider:
    def __init__(
        self,
        name: str,
        *,
        available: bool = True,
        is_fallback: bool = False,
    ) -> None:
        self.name = name
        self.available = available
        self.is_fallback = is_fallback
        self.calls: list[tuple[str, str, str, bool]] = []

    def get_candles(
        self,
        symbol: str,
        timeframe: str,
        extended_hours: bool = True,
        duration: str = "1 D",
    ) -> ProviderResult[list[Candle]]:
        upper = symbol.upper()
        self.calls.append((upper, timeframe, duration, extended_hours))
        if not self.available:
            return ProviderResult(
                provider=self.name,
                capability=ProviderCapability.CANDLES,
                data=None,
                timestamp="2026-06-23T14:00:00Z",
                freshness=Freshness.UNAVAILABLE,
                latency_ms=1,
                cost_tier=CostTier.FREE_UNOFFICIAL if self.is_fallback else CostTier.PREMIUM_LOCAL,
                cached=False,
                errors=(f"{self.name} unavailable for {upper}",),
                reliability_score=0,
                is_fallback=self.is_fallback,
            )

        count = 30 if timeframe == "5 mins" else 20 if timeframe == "15 mins" else 10
        candles = []
        for index in range(count):
            open_ = 99.0 + index * 0.03
            close = open_ + 0.05
            candles.append(
                Candle(
                    upper,
                    timeframe,
                    f"2026-06-23T13:{index % 60:02d}:00Z",
                    round(open_, 2),
                    round(close + 0.4, 2),
                    round(open_ - 0.4, 2),
                    round(close, 2),
                    1000 + index * 100,
                    extended_hours,
                )
            )
        return ProviderResult(
            provider=self.name,
            capability=ProviderCapability.CANDLES,
            data=candles,
            timestamp=candles[-1].timestamp,
            freshness=Freshness.HISTORICAL_ONLY,
            latency_ms=1,
            cost_tier=CostTier.FREE_UNOFFICIAL if self.is_fallback else CostTier.PREMIUM_LOCAL,
            cached=False,
            confidence_impact=-8 if self.is_fallback else 0,
            reliability_score=65 if self.is_fallback else 90,
            is_fallback=self.is_fallback,
        )


def _policy_router(
    *,
    symbols: tuple[str, ...] = ("DRAM",),
    fallback_available: bool = True,
) -> tuple[DataRouter, _PolicyQuoteProvider, _PolicyNewsProvider, _PolicyCandleProvider, _PolicyCandleProvider]:
    quote = _PolicyQuoteProvider()
    news = _PolicyNewsProvider()
    primary = _PolicyCandleProvider("ibkr", available=True)
    fallback = _PolicyCandleProvider(
        "yahoo_fallback",
        available=fallback_available,
        is_fallback=True,
    )
    router = DataRouter(
        quote_providers=(quote,),
        news_providers=(news,),
        portfolio_provider=_PolicyPortfolioProvider(symbols),
        candle_providers=(primary, fallback),
        metrics=RouterMetrics(enabled=True),
    )
    return router, quote, news, primary, fallback


class _HistoryReader:
    def __init__(self, snapshot: PortfolioSnapshot | None) -> None:
        self.snapshot = snapshot
        self.calls = 0

    def get_latest_snapshot(self, portfolio_scope_id: str | None = None) -> PortfolioSnapshot | None:
        self.calls += 1
        return self.snapshot


class DailyAttentionCandlePolicyTests(unittest.TestCase):
    def test_daily_attention_uses_fast_fallback_candles_only(self) -> None:
        router, quote, news, primary, fallback = _policy_router()
        original_providers = router.candle_providers

        result = analyze_daily_attention(
            "What deserves my attention today?",
            router,
            now=datetime.fromisoformat("2026-06-23T14:00:00+00:00"),
        )

        self.assertIs(router.candle_providers, original_providers)
        self.assertTrue(result.available)
        self.assertEqual(quote.calls, ["DRAM"])
        self.assertEqual(news.calls, ["DRAM"])
        self.assertEqual(primary.calls, [])
        self.assertGreater(len(fallback.calls), 0)
        analysis = result.portfolio_result.assessments[0].analysis
        self.assertEqual(analysis.data_status.candles.provider, "yahoo_fallback")
        self.assertTrue(analysis.data_status.candles.is_fallback)
        self.assertIn("Candles are from a fallback provider.", analysis.data_status.limitations)
        candle_provenance = tuple(
            item
            for item in analysis.provenance
            if item.capability is ProviderCapability.CANDLES
        )
        self.assertEqual(candle_provenance[0].provider, "yahoo_fallback")
        self.assertEqual(candle_provenance[0].fallback_chain, ("yahoo_fallback",))
        self.assertEqual(tuple(state.symbol for state in result.symbol_states), ("DRAM",))
        self.assertEqual(result.symbol_states[0].sources, ("portfolio",))
        self.assertTrue(
            any(
                provenance.startswith("candles:yahoo_fallback:")
                for provenance in result.symbol_states[0].provider_provenance
            )
        )
        self.assertIn("Candles are from a fallback provider.", format_daily_attention(result))

    def test_daily_attention_fails_closed_when_fast_fallback_candles_are_unavailable(self) -> None:
        router, _quote, _news, primary, fallback = _policy_router(
            fallback_available=False,
        )

        result = analyze_daily_attention(
            "What deserves my attention today?",
            router,
            now=datetime.fromisoformat("2026-06-23T14:00:00+00:00"),
        )

        self.assertEqual(primary.calls, [])
        self.assertGreater(len(fallback.calls), 0)
        self.assertTrue(result.available)
        self.assertEqual(len(result.items), 1)
        self.assertIs(result.items[0].attention_lane, AttentionLane.DATA_LIMITED)
        analysis = result.portfolio_result.assessments[0].analysis
        self.assertFalse(analysis.data_status.candles.available)
        self.assertIn("Volume confirmation is incomplete.", analysis.data_status.limitations)

    def test_normal_symbol_analysis_keeps_configured_candle_provider_order(self) -> None:
        router, _quote, _news, primary, fallback = _policy_router()

        analyze_with_router(
            AnalysisRequest("DRAM", AnalysisMode.DEEP),
            router,
        )

        self.assertGreater(len(primary.calls), 0)
        self.assertEqual(fallback.calls, [])

    def test_direct_mv_tic_questions_keep_configured_candle_provider_order(self) -> None:
        router, _quote, _news, primary, fallback = _policy_router()

        with patch(
            "ai_market_workstation.interaction.analyze_with_configured_providers",
            side_effect=lambda request, config_path="config/providers.yaml": analyze_with_router(
                request,
                router,
            ),
        ):
            result = run_interaction(
                "Does DRAM have a valid breakout?",
                providers="configured",
            )

        self.assertIn("DRAM", result.output)
        self.assertGreater(len(primary.calls), 0)
        self.assertEqual(fallback.calls, [])

    def test_symbol_comparisons_keep_configured_candle_provider_order(self) -> None:
        router, _quote, _news, primary, fallback = _policy_router(
            symbols=("DRAM", "MNTS"),
        )

        with patch(
            "ai_market_workstation.interaction.analyze_with_configured_providers",
            side_effect=lambda request, config_path="config/providers.yaml": analyze_with_router(
                request,
                router,
            ),
        ):
            result = run_interaction(
                "Compare DRAM and MNTS",
                providers="configured",
            )

        self.assertIn("Compared symbols", result.output)
        self.assertGreater(len(primary.calls), 0)
        self.assertEqual(fallback.calls, [])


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
        self.assertEqual(
            tuple(analysis.symbol for analysis in result.analysis_results),
            ("DRAM", "RGTI"),
        )
        self.assertIs(result.analysis_results[0], held)
        self.assertIs(result.analysis_results[1], watch)
        self.assertEqual(
            tuple(trade.symbol for trade in result.trade_intel_results),
            ("DRAM", "RGTI"),
        )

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
        self.assertIn("Live portfolio holdings are unavailable", result.limitations[0])
        self.assertIn("No previous holdings snapshot exists.", result.limitations)

    def test_broker_unavailable_uses_last_known_holdings_snapshot(self) -> None:
        portfolio = _portfolio_result(
            (),
            available=False,
            limitations=("IBKR unavailable on 127.0.0.1:4001",),
        )
        history = _HistoryReader(_portfolio_snapshot(("DRAM", "MNTS")))
        dram = _analysis("DRAM")
        mnts = _analysis("MNTS")

        with (
            patch(
                "ai_market_workstation.daily_attention.analyze_portfolio_with_router",
                return_value=portfolio,
            ),
            patch(
                "ai_market_workstation.daily_attention.analyze_with_router",
                side_effect=(dram, mnts),
            ) as analyze_symbol,
        ):
            result = analyze_daily_attention(
                "What deserves my attention today?",
                object(),
                portfolio_history_store=history,
                now=datetime.fromisoformat("2026-06-23T14:00:00-04:00"),
            )

        self.assertTrue(result.available)
        self.assertEqual(history.calls, 1)
        self.assertEqual(analyze_symbol.call_count, 2)
        self.assertEqual(
            tuple(symbol.symbol for symbol in result.scope.symbols),
            ("DRAM", "MNTS"),
        )
        self.assertEqual(result.scope.symbols[0].sources, ("portfolio",))
        self.assertTrue(
            any(
                "Live portfolio verification is unavailable" in limitation
                for limitation in result.limitations
            )
        )
        self.assertTrue(
            any(
                "using last known holdings from 2026-06-22T21:00:00+03:00"
                in limitation
                for limitation in result.limitations
            )
        )
        self.assertIn(
            "Portfolio context is based on a previously captured holdings snapshot.",
            result.limitations,
        )
        self.assertTrue(
            all(
                "portfolio_context_stale" in state.confidence_caps
                for state in result.symbol_states
            )
        )
        self.assertTrue(
            all(
                any(
                    provenance.startswith("portfolio_history:last_known_holdings:")
                    for provenance in state.provider_provenance
                )
                for state in result.symbol_states
            )
        )
        output = format_daily_attention(result)
        self.assertIn("using last known holdings from 2026-06-22T21:00:00+03:00", output)
        self.assertIn("position context may be stale", output)

    def test_broker_unavailable_without_snapshot_analyzes_enabled_watchlists(self) -> None:
        portfolio = _portfolio_result(
            (),
            available=False,
            limitations=("IBKR unavailable on 127.0.0.1:4001",),
        )
        watch = replace(_analysis("RGTI"), is_held=False)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "symbols.yaml"
            _write_config(path, symbols=("RGTI",))
            with (
                patch(
                    "ai_market_workstation.daily_attention.analyze_portfolio_with_router",
                    return_value=portfolio,
                ),
                patch(
                    "ai_market_workstation.daily_attention.analyze_with_router",
                    return_value=watch,
                ) as analyze_symbol,
            ):
                result = analyze_daily_attention(
                    "What deserves my attention today?",
                    object(),
                    symbols_config_path=path,
                    portfolio_history_store=_HistoryReader(None),
                    now=datetime.fromisoformat("2026-06-23T14:00:00-04:00"),
                )

        self.assertTrue(result.available)
        analyze_symbol.assert_called_once()
        self.assertEqual(
            tuple(symbol.symbol for symbol in result.scope.symbols),
            ("RGTI",),
        )
        self.assertEqual(result.scope.symbols[0].sources, ("watchlist:focus",))
        self.assertIn("Live portfolio verification is unavailable.", result.limitations)
        self.assertIn("No previous holdings snapshot exists.", result.limitations)
        self.assertIn("Today cannot prioritize current holdings.", result.limitations)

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
        self.assertIn("No high-confidence attention candidate is available.", output)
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
    def test_all_data_limited_report_explains_why_and_shows_unreliable_candidates(self) -> None:
        scope = DailyAttentionScope(
            symbols=(
                DailyAttentionScopeSymbol("DRAM", ("portfolio",)),
                DailyAttentionScopeSymbol("MNTS", ("portfolio",)),
                DailyAttentionScopeSymbol("NBIS", ("watchlist:focus",)),
            ),
            enabled_watchlists=("focus",),
        )
        portfolio = _portfolio_result(
            (
                _analysis("DRAM", confidence_score=30),
                _analysis("MNTS", confidence_score=30),
            ),
            attention_symbol=None,
        )
        items = (
            DailyAttentionItem(
                symbol="DRAM",
                source=("portfolio",),
                attention_lane=AttentionLane.DATA_LIMITED,
                evidence=(
                    "MV-TIC setup: breakout; status pending_confirmation; direction bullish.",
                ),
                confidence=(
                    "MV-TIC 23% - Low confidence. Base analysis confidence 30%. "
                    "Analysis caps: stale_data_in_portfolio:75. MV-TIC caps: "
                    "35% maximum because candle context is delayed for this setup type."
                ),
                limitations=(
                    "Price data is stale.",
                    "Candles are from a fallback provider.",
                    "Volume confirmation is incomplete.",
                    "News data is unavailable for catalyst interpretation.",
                ),
            ),
            DailyAttentionItem(
                symbol="MNTS",
                source=("portfolio",),
                attention_lane=AttentionLane.DATA_LIMITED,
                evidence=(
                    "MV-TIC setup: breakdown; status pending_confirmation; direction bearish.",
                ),
                confidence=(
                    "MV-TIC 18% - Low confidence. Base analysis confidence 30%. "
                    "MV-TIC caps: 35% maximum because candle context is delayed for this setup type."
                ),
                limitations=(
                    "Price data is from a fallback provider.",
                    "Candles are from a fallback provider.",
                    "Recognized catalyst contradiction: bearish_price_neutral_news.",
                ),
            ),
            DailyAttentionItem(
                symbol="NBIS",
                source=("watchlist:focus",),
                attention_lane=AttentionLane.DATA_LIMITED,
                evidence=(
                    "MV-TIC setup: pullback; status developing; direction bullish.",
                ),
                confidence="MV-TIC 20% - Low confidence. Base analysis confidence 30%.",
                limitations=("Volume data is unreliable.",),
            ),
        )
        result = DailyAttentionResult(
            question="What deserves my attention today?",
            available=True,
            scope=scope,
            items=items,
            portfolio_result=portfolio,
            limitations=("Daily Attention uses fallback candle policy.",),
        )

        output = format_daily_attention(result)

        self.assertTrue(
            output.startswith(
                "Answer\nNo high-confidence attention candidate is available."
            )
        )
        self.assertIn("Why data-limited:", output)
        self.assertIn("Stale/fallback price: DRAM, MNTS.", output)
        self.assertIn("Fallback candles: DRAM, MNTS.", output)
        self.assertIn("Unreliable or missing volume: DRAM, NBIS.", output)
        self.assertIn("Catalyst/news limitation: DRAM, MNTS.", output)
        self.assertIn("Confidence blockers: portfolio read, DRAM, MNTS.", output)
        self.assertIn("Closest to confirmation: DRAM, MNTS", output)
        self.assertIn("Structurally vulnerable: MNTS", output)
        self.assertIn("Developing but low confidence: NBIS", output)
        self.assertIn(
            "These candidates remain data-limited; they are not reliable opportunities.",
            output,
        )
        self.assertIn("Data-limited candidates:", output)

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
        self.assertIn("portfolio data may be stale", expected)
        self.assertNotIn("stale_data_in_portfolio:75", expected)
        self.assertIn("Research context, not an instruction to trade.", expected)
        for _ in range(10):
            self.assertEqual(format_daily_attention(result), expected)


if __name__ == "__main__":
    unittest.main()
