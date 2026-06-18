from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_market_workstation.models import (  # noqa: E402
    AnalysisMode,
    AnalysisRequest,
    AnalysisResult,
    ConfidenceBreakdown,
    CostTier,
    DataStatus,
    ExtendedHoursSummary,
    Freshness,
    NewsItem,
    PortfolioAnalysisRequest,
    PortfolioQuestionKind,
    Position,
    ProviderCapability,
    ProviderResult,
    Quote,
    TechnicalSummary,
)
from ai_market_workstation.portfolio import analyze_portfolio_with_router  # noqa: E402
from ai_market_workstation.safety import validate_advisory_text  # noqa: E402


class FakeRouter:
    def __init__(self, positions_result: ProviderResult[list[Position]]) -> None:
        self.positions_result = positions_result
        self.position_calls = 0

    def get_positions(self) -> ProviderResult[list[Position]]:
        self.position_calls += 1
        return self.positions_result


def positions_result(
    positions: list[Position] | None,
    *,
    available: bool = True,
    errors: tuple[str, ...] = (),
    freshness: Freshness = Freshness.DELAYED,
) -> ProviderResult[list[Position]]:
    return ProviderResult(
        provider="mock_portfolio",
        capability=ProviderCapability.PORTFOLIO,
        data=positions if available else None,
        timestamp="2026-06-13T17:30:00+00:00",
        freshness=freshness if available else Freshness.UNAVAILABLE,
        latency_ms=1,
        cost_tier=CostTier.PREMIUM_LOCAL,
        cached=False,
        errors=errors,
    )


def position(
    symbol: str,
    *,
    market_value: float,
    pnl: float,
    pnl_pct: float,
    concentration: float = 5.0,
) -> Position:
    return Position(
        symbol=symbol,
        quantity=10,
        average_cost=50,
        market_value=market_value,
        unrealized_pnl=pnl,
        unrealized_pnl_pct=pnl_pct,
        snapshot_time="2026-06-13T17:30:00+00:00",
        concentration_pct=concentration,
    )


def analysis_result(
    symbol: str,
    *,
    price: float = 100.0,
    support: float | None = 90.0,
    technical_score: int = 65,
    trend: str = "mixed",
    freshness: Freshness = Freshness.DELAYED,
    limitations: tuple[str, ...] = (),
    volume_reliable: bool = True,
    news_available: bool = True,
    quote_fallback: bool = False,
    extended_hours: ExtendedHoursSummary | None = None,
) -> AnalysisResult:
    quote_result = ProviderResult(
        provider="ibkr",
        capability=ProviderCapability.QUOTE,
        data=Quote(symbol, price, "2026-06-13T17:30:00+00:00", volume=1000),
        timestamp="2026-06-13T17:30:00+00:00",
        freshness=freshness,
        latency_ms=1,
        cost_tier=CostTier.PREMIUM_LOCAL,
        cached=False,
        is_fallback=quote_fallback,
    )
    news_result = ProviderResult(
        provider="finnhub",
        capability=ProviderCapability.NEWS,
        data=(
            [NewsItem(symbol, "Company update", "fixture", "2026-06-13T17:00:00+00:00", "company_specific", "medium")]
            if news_available
            else None
        ),
        timestamp="2026-06-13T17:00:00+00:00",
        freshness=Freshness.RECENT_CACHE if news_available else Freshness.UNAVAILABLE,
        latency_ms=1,
        cost_tier=CostTier.METERED,
        cached=False,
        errors=() if news_available else ("News unavailable",),
    )
    data_status = DataStatus(
        price=quote_result,
        news=news_result,
        volume_reliable=volume_reliable,
        limitations=limitations,
        quote_extended_hours_available=True,
        candle_extended_hours_available=True,
    )
    confidence = ConfidenceBreakdown(
        final_score=technical_score,
        band="Good confidence" if technical_score >= 65 else "Medium confidence",
        technical=technical_score,
        news=60,
        data=70,
        sector=60,
    )
    technical = TechnicalSummary(
        trend=trend,
        latest_close=price,
        support=support,
        resistance=price * 1.1,
        volume_available=volume_reliable,
        candle_count=50,
        note="fixture",
    )
    return AnalysisResult(
        symbol=symbol,
        mode=AnalysisMode.DEEP,
        is_held=True,
        position=None,
        data_status=data_status,
        confidence=confidence,
        sections={"Summary": "fixture"},
        technical=technical,
        extended_hours=extended_hours,
    )


class PortfolioAnalyzerTests(unittest.TestCase):
    def test_unavailable_portfolio_fails_closed_without_symbol_analysis(self) -> None:
        router = FakeRouter(positions_result(None, available=False, errors=("IBKR unavailable",)))

        with patch("ai_market_workstation.portfolio.analyze_with_router") as analyze:
            result = analyze_portfolio_with_router(PortfolioAnalysisRequest(), router)

        self.assertFalse(result.positions_available)
        self.assertIsNone(result.rankings)
        self.assertEqual(result.assessments, ())
        self.assertEqual(analyze.call_count, 0)
        self.assertIn("Portfolio context is unavailable", result.sections["Portfolio summary"])
        self.assertIn("portfolio_unavailable", result.confidence.caps_applied)

    def test_no_positions_returns_no_rankings(self) -> None:
        router = FakeRouter(positions_result([]))

        with patch("ai_market_workstation.portfolio.analyze_with_router") as analyze:
            result = analyze_portfolio_with_router(PortfolioAnalysisRequest(), router)

        self.assertTrue(result.positions_available)
        self.assertIsNone(result.rankings)
        self.assertEqual(result.assessments, ())
        self.assertEqual(analyze.call_count, 0)
        self.assertIn("No positions were returned", result.sections["Portfolio summary"])

    def test_mixed_holdings_build_rankings_from_symbol_analysis(self) -> None:
        positions = [
            position("GAIN", market_value=5000, pnl=900, pnl_pct=22, concentration=20),
            position("RISK", market_value=1800, pnl=-350, pnl_pct=-16, concentration=0),
        ]
        router = FakeRouter(positions_result(positions))
        results = {
            "GAIN": analysis_result("GAIN", price=120, support=108, technical_score=82, trend="up"),
            "RISK": analysis_result("RISK", price=95, support=97, technical_score=38, trend="down"),
        }

        with patch("ai_market_workstation.portfolio.analyze_with_router", side_effect=lambda request, *_args, **_kwargs: results[request.symbol]) as analyze:
            result = analyze_portfolio_with_router(PortfolioAnalysisRequest(), router)

        self.assertEqual(analyze.call_count, 2)
        self.assertEqual(result.rankings.biggest_positive_contributor[0].symbol, "GAIN")
        self.assertEqual(result.rankings.biggest_negative_contributor[0].symbol, "RISK")
        self.assertEqual(result.rankings.closest_to_support[0].symbol, "RISK")
        self.assertEqual(result.strongest_current_read.symbol, "GAIN")
        self.assertEqual(result.attention_first.symbol, "RISK")
        self.assertIn("current-state evidence rankings", result.summary)

    def test_biggest_risk_prefers_damage_when_attention_first_differs(self) -> None:
        positions = [
            position("MNTS", market_value=5000, pnl=-1200, pnl_pct=-24),
            position("RGTI", market_value=900, pnl=-130, pnl_pct=-12),
            position("DRAM", market_value=3000, pnl=550, pnl_pct=23),
        ]
        router = FakeRouter(positions_result(positions))
        results = {
            "MNTS": analysis_result("MNTS", price=100, support=82, technical_score=38, trend="down"),
            "RGTI": analysis_result("RGTI", price=100, support=99, technical_score=50, trend="up"),
            "DRAM": analysis_result("DRAM", price=100, support=95, technical_score=72, trend="up"),
        }

        with patch("ai_market_workstation.portfolio.analyze_with_router", side_effect=lambda request, *_args, **_kwargs: results[request.symbol]):
            result = analyze_portfolio_with_router(PortfolioAnalysisRequest(), router)

        self.assertEqual(result.biggest_risk.symbol, "MNTS")
        self.assertEqual(result.rankings.biggest_negative_contributor[0].symbol, "MNTS")
        self.assertEqual(result.attention_first.symbol, "RGTI")

    def test_session_question_aggregates_existing_extended_hours_summaries(self) -> None:
        positions = [
            position("PRE", market_value=2000, pnl=100, pnl_pct=5),
            position("REG", market_value=1000, pnl=-50, pnl_pct=-5),
        ]
        router = FakeRouter(positions_result(positions))
        results = {
            "PRE": analysis_result(
                "PRE",
                extended_hours=ExtendedHoursSummary(
                    premarket_detected=True,
                    after_hours_detected=False,
                    regular_detected=False,
                    overnight_gap_pct=1.25,
                    overnight_support=98.0,
                    overnight_resistance=103.0,
                    abnormal_move=True,
                    note="premarket activity detected",
                ),
            ),
            "REG": analysis_result(
                "REG",
                extended_hours=ExtendedHoursSummary(
                    premarket_detected=False,
                    after_hours_detected=False,
                    regular_detected=True,
                    overnight_gap_pct=None,
                    overnight_support=None,
                    overnight_resistance=None,
                    abnormal_move=False,
                    note="regular-session candles detected",
                ),
            ),
        }

        with patch(
            "ai_market_workstation.portfolio.analyze_with_router",
            side_effect=lambda request, *_args, **_kwargs: results[request.symbol],
        ):
            result = analyze_portfolio_with_router(
                PortfolioAnalysisRequest(
                    question="How does the premarket look for my portfolio?",
                    kind=PortfolioQuestionKind.PREMARKET,
                ),
                router,
            )

        self.assertIsNotNone(result.session_summary)
        self.assertEqual(result.session_summary.activity_symbols, ("PRE",))
        self.assertEqual(result.session_summary.abnormal_symbols, ("PRE",))
        self.assertEqual(result.session_summary.summaries_available, 2)
        self.assertEqual(result.session_summary.items[0].overnight_gap_pct, 1.25)

    def test_missing_data_is_disclosed_and_not_treated_as_zero(self) -> None:
        positions = [position("MISS", market_value=0, pnl=0, pnl_pct=0, concentration=0)]
        router = FakeRouter(positions_result(positions))

        with patch(
            "ai_market_workstation.portfolio.analyze_with_router",
            return_value=analysis_result(
                "MISS",
                price=50,
                support=None,
                technical_score=45,
                trend="down",
                freshness=Freshness.STALE_CACHE,
                limitations=("Latest candle is old.",),
                volume_reliable=False,
                news_available=False,
            ),
        ):
            result = analyze_portfolio_with_router(PortfolioAnalysisRequest(), router)

        assessment = result.assessments[0]
        self.assertIsNone(assessment.market_value)
        self.assertIsNone(assessment.pnl)
        self.assertIn("missing_market_value", assessment.data_quality_flags)
        self.assertIn("missing_pnl", assessment.data_quality_flags)
        self.assertIn("missing_news", assessment.data_quality_flags)
        self.assertIn("Market value is unavailable", " ".join(assessment.limitations))
        self.assertIn("all_pnl_unavailable:65", result.confidence.caps_applied)
        self.assertIn("all_support_unavailable:65", result.confidence.caps_applied)

    def test_sections_are_safety_validated(self) -> None:
        router = FakeRouter(positions_result([position("SAFE", market_value=1000, pnl=10, pnl_pct=1)]))

        with patch("ai_market_workstation.portfolio.analyze_with_router", return_value=analysis_result("SAFE")):
            result = analyze_portfolio_with_router(PortfolioAnalysisRequest(), router)

        for body in result.sections.values():
            validate_advisory_text(body)


if __name__ == "__main__":
    unittest.main()
