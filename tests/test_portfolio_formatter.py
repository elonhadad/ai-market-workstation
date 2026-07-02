from __future__ import annotations

from dataclasses import replace
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_market_workstation.models import (  # noqa: E402
    AnalysisMode,
    Freshness,
    PortfolioAnalysisRequest,
    PortfolioAnalysisResult,
    PortfolioConfidenceBreakdown,
    PortfolioPositionAssessment,
    PortfolioQuestionKind,
    PortfolioSessionItem,
    PortfolioSessionSummary,
    PriorSessionComparisonCloseSource,
)
from ai_market_workstation.portfolio import (  # noqa: E402
    PNL_SOURCE_BROKER,
    PNL_SOURCE_ESTIMATED,
    PNL_SOURCE_UNAVAILABLE,
    build_portfolio_rankings,
    rank_attention_first,
)
from ai_market_workstation.response import format_portfolio_analysis  # noqa: E402
from ai_market_workstation.safety import validate_advisory_text  # noqa: E402


def assessment(
    symbol: str,
    *,
    market_value: float | None,
    pnl: float | None,
    pnl_pct: float | None,
    pnl_source: str,
    support_distance: float | None,
    technical_score: int | None = 60,
    technical_trend: str | None = "mixed",
    freshness: Freshness = Freshness.DELAYED,
    flags: tuple[str, ...] = (),
    limitations: tuple[str, ...] = (),
) -> PortfolioPositionAssessment:
    return PortfolioPositionAssessment(
        symbol=symbol,
        quantity=10,
        market_value=market_value,
        pnl=pnl,
        pnl_pct=pnl_pct,
        pnl_source=pnl_source,
        concentration_pct=5.0,
        correlation_cluster=None,
        latest_price=100.0,
        support=None if support_distance is None else 100.0 - support_distance,
        resistance=120.0,
        distance_to_support_pct=support_distance,
        technical_score=technical_score,
        technical_trend=technical_trend,
        confidence_score=65,
        confidence_band="Medium confidence",
        freshness=freshness,
        data_quality_flags=flags,
        limitations=limitations,
    )


def portfolio_result() -> PortfolioAnalysisResult:
    assessments = (
        assessment(
            "BROK",
            market_value=5000,
            pnl=250,
            pnl_pct=5,
            pnl_source=PNL_SOURCE_BROKER,
            support_distance=8,
            technical_score=72,
            technical_trend="up",
        ),
        assessment(
            "EST",
            market_value=2000,
            pnl=-125,
            pnl_pct=-6,
            pnl_source=PNL_SOURCE_ESTIMATED,
            support_distance=1,
            technical_score=42,
            technical_trend="down",
            freshness=Freshness.STALE_CACHE,
            flags=("fallback_price", "stale_candles"),
            limitations=("Price data is stale; ranking may have changed.",),
        ),
        assessment(
            "MISS",
            market_value=None,
            pnl=None,
            pnl_pct=None,
            pnl_source=PNL_SOURCE_UNAVAILABLE,
            support_distance=None,
            technical_score=None,
            technical_trend=None,
            flags=("missing_market_value", "missing_pnl"),
            limitations=(
                "Market value is unavailable; it was not treated as zero.",
                "Broker-reported PnL is unavailable; it was not treated as zero.",
            ),
        ),
    )
    rankings = build_portfolio_rankings(assessments)
    attention = rank_attention_first(assessments)
    confidence = PortfolioConfidenceBreakdown(
        final_score=61,
        band="Medium confidence",
        data=70,
        portfolio=78,
        technical=57,
        freshness=60,
        coverage=66,
        caps_applied=("stale_data_in_portfolio:75",),
        penalties_applied=("some_pnl_unavailable:-4",),
        reason="Portfolio confidence aggregates per-position confidence and is capped by missing or stale ranking inputs.",
    )
    return PortfolioAnalysisResult(
        request=PortfolioAnalysisRequest(question="portfolio formatter", mode=AnalysisMode.DEEP),
        positions_provider="mock_portfolio",
        positions_freshness=Freshness.DELAYED,
        positions_timestamp="2026-06-14T09:00:00+03:00",
        positions_available=True,
        assessments=assessments,
        rankings=rankings,
        confidence=confidence,
        summary="3 positions were ranked using broker portfolio rows and existing symbol analysis.",
        biggest_risk=attention[0],
        strongest_current_read=rankings.strongest_technical[0],
        attention_first=attention[0],
        changed_latest_session="No stored prior portfolio snapshot is available; PI-1 reports current-state rankings only.",
        limitations=("Price data is stale; ranking may have changed.",),
        sections={},
    )


def risk_lens_result() -> PortfolioAnalysisResult:
    assessments = (
        assessment(
            "MNTS",
            market_value=5000,
            pnl=-1200,
            pnl_pct=-24,
            pnl_source=PNL_SOURCE_BROKER,
            support_distance=18,
            technical_score=38,
            technical_trend="down",
        ),
        assessment(
            "RGTI",
            market_value=900,
            pnl=-130,
            pnl_pct=-12,
            pnl_source=PNL_SOURCE_BROKER,
            support_distance=1,
            technical_score=50,
            technical_trend="up",
        ),
        assessment(
            "DRAM",
            market_value=3000,
            pnl=550,
            pnl_pct=23,
            pnl_source=PNL_SOURCE_BROKER,
            support_distance=5,
            technical_score=72,
            technical_trend="up",
        ),
    )
    rankings = build_portfolio_rankings(assessments)
    attention = rank_attention_first(assessments)
    confidence = PortfolioConfidenceBreakdown(
        final_score=57,
        band="Medium confidence",
        data=92,
        portfolio=78,
        technical=53,
        freshness=100,
        coverage=100,
        reason="Portfolio confidence aggregates per-position confidence and is capped by missing or stale ranking inputs.",
    )
    return PortfolioAnalysisResult(
        request=PortfolioAnalysisRequest(question="What is my biggest risk right now?", mode=AnalysisMode.DEEP),
        positions_provider="mock_portfolio",
        positions_freshness=Freshness.DELAYED,
        positions_timestamp="2026-06-14T09:00:00+03:00",
        positions_available=True,
        assessments=assessments,
        rankings=rankings,
        confidence=confidence,
        summary="3 positions were ranked using broker portfolio rows and existing symbol analysis.",
        biggest_risk=rankings.biggest_loss[0],
        strongest_current_read=rankings.strongest_technical[0],
        attention_first=attention[0],
        changed_latest_session="No stored prior portfolio snapshot is available; PI-1 reports current-state rankings only.",
        limitations=(),
        sections={},
    )


def session_portfolio_result(kind: PortfolioQuestionKind = PortfolioQuestionKind.PREMARKET) -> PortfolioAnalysisResult:
    result = portfolio_result()
    items = (
        PortfolioSessionItem(
            symbol="BROK",
            premarket_detected=True,
            after_hours_detected=False,
            regular_detected=False,
            overnight_gap_pct=1.25,
            overnight_support=98.0,
            overnight_resistance=103.0,
            abnormal_move=True,
            note=(
                "premarket activity detected; premarket change vs prior-session comparison close "
                "+2.25%; overnight gap +0.50%; premarket move is abnormal"
            ),
            prior_session_comparison_close=100.0,
            prior_session_comparison_close_source=PriorSessionComparisonCloseSource(
                source="ibkr_tick_close",
                actual_market_data_type=3,
            ),
            prior_session_comparison_close_semantics="delayed_close_adjustment_semantics_uncertain",
            premarket_price=102.25,
            premarket_price_timestamp="2026-06-14T06:15:00+00:00",
            premarket_change_pct=2.25,
        ),
        PortfolioSessionItem(
            symbol="EST",
            premarket_detected=False,
            after_hours_detected=True,
            regular_detected=True,
            overnight_gap_pct=-0.75,
            overnight_support=94.0,
            overnight_resistance=101.0,
            abnormal_move=False,
            note="after-hours activity detected; regular-session candles detected",
        ),
    )
    activity_symbols = ("BROK",) if kind is PortfolioQuestionKind.PREMARKET else ("EST",)
    if kind is PortfolioQuestionKind.EXTENDED_HOURS:
        activity_symbols = ("BROK", "EST")
    summary = PortfolioSessionSummary(
        requested_session=kind.value,
        holdings_total=3,
        summaries_available=2,
        activity_symbols=activity_symbols,
        abnormal_symbols=("BROK",),
        items=items,
        limitations=("MISS: extended-hours summary unavailable.",),
        biggest_premarket_gainer=items[0],
        biggest_premarket_loser=None,
        weighted_premarket_move_pct=2.25,
        weighted_positions_count=1,
        weighted_market_value_coverage_pct=71.428,
        requested_market_date_et="2026-06-14",
        latest_observed_market_date_et="2026-06-14",
        session_started=True,
        current_date_positions_count=1,
    )
    return replace(
        result,
        request=PortfolioAnalysisRequest(question="portfolio session", kind=kind, mode=AnalysisMode.DEEP),
        session_summary=summary,
    )


def section_body(output: str, title: str) -> str:
    return output.split(f"{title}\n", 1)[1].split("\n\n", 1)[0]


class PortfolioFormatterTests(unittest.TestCase):
    def test_required_sections_appear(self) -> None:
        output = format_portfolio_analysis(portfolio_result())

        for title in (
            "Portfolio summary",
            "Biggest risk",
            "Attention first",
            "Strongest holding",
            "What changed / latest session context",
            "Rankings",
            "Per-position table",
            "Data quality and limitations",
            "Confidence",
            "Advisory note",
        ):
            self.assertIn(f"{title}\n", output)

    def test_per_position_table_renders_missing_values_as_unavailable(self) -> None:
        output = format_portfolio_analysis(portfolio_result())

        self.assertIn("MISS | 10.00 | unavailable | unavailable | PnL unavailable | unavailable | unavailable", output)
        self.assertNotIn("MISS | 10.00 | +0.00", output)

    def test_pnl_source_labels_are_preserved(self) -> None:
        output = format_portfolio_analysis(portfolio_result())

        self.assertIn("BROK | 10.00 | +5000.00 | +250.00 | Broker-reported PnL", output)
        self.assertIn("EST | 10.00 | +2000.00 | -125.00 | Estimated PnL", output)
        self.assertIn("MISS | 10.00 | unavailable | unavailable | PnL unavailable", output)

    def test_confidence_and_limitations_appear(self) -> None:
        output = format_portfolio_analysis(portfolio_result())

        self.assertIn("61% - Medium confidence", output)
        self.assertIn("portfolio data may be stale", output)
        self.assertNotIn("stale_data_in_portfolio:75", output)
        self.assertIn("Price data is stale; ranking may have changed", output)
        self.assertIn("fallback price", output)
        self.assertIn("missing pnl", output)

    def test_biggest_damage_and_attention_first_can_be_different_symbols(self) -> None:
        result = risk_lens_result()

        self.assertEqual(result.rankings.biggest_loss[0].symbol, "MNTS")
        self.assertEqual(result.rankings.biggest_negative_contributor[0].symbol, "MNTS")
        self.assertEqual(result.attention_first.symbol, "RGTI")

    def test_biggest_risk_section_names_disagreeing_lenses(self) -> None:
        output = format_portfolio_analysis(risk_lens_result())
        body = section_body(output, "Biggest risk")

        self.assertIn("Risk lenses disagree", body)
        self.assertIn("Biggest portfolio damage: MNTS", body)
        self.assertIn("Biggest negative contributor: MNTS", body)
        self.assertIn("Attention first: RGTI", body)
        self.assertIn("Closest to support: RGTI", body)
        self.assertIn("Weakest technical: MNTS", body)
        self.assertIn("Largest exposure: MNTS", body)

    def test_biggest_risk_wording_does_not_hide_negative_contributor(self) -> None:
        output = format_portfolio_analysis(risk_lens_result())

        self.assertIn("Biggest risk\n", output)
        self.assertIn("Biggest portfolio damage: MNTS", output)
        self.assertIn("Biggest negative contributor: MNTS", output)
        self.assertIn("- Biggest portfolio damage: MNTS", output)
        self.assertIn("- Biggest negative contributor: MNTS", output)

    def test_premarket_question_formats_true_portfolio_movement(self) -> None:
        output = format_portfolio_analysis(session_portfolio_result())

        self.assertIn("Portfolio session summary\n", output)
        self.assertIn(
            "Premarket movement for 2026-06-14 versus a prior-session comparison close is available for 1/3 held positions",
            output,
        )
        self.assertIn("Biggest covered gainer: BROK +2.25%", output)
        self.assertIn(
            "No covered holding is negative premarket versus its prior-session comparison close",
            output,
        )
        self.assertIn(
            "Covered portfolio premarket move vs prior-session comparison close: +2.25% across 1/3 holdings",
            output,
        )
        self.assertIn("Holdings with detected premarket activity: BROK", output)
        self.assertIn("Holdings marked abnormal_move: BROK", output)
        self.assertIn(
            "BROK | 100.00 | 102.25 | +2.25% | 2026-06-14 09:15:00 IDT | "
            "ibkr_tick_close, actual mode delayed; delayed_close_adjustment_semantics_uncertain | "
            "98.00/103.00 | yes",
            output,
        )
        self.assertIn(
            "EST | unavailable | unavailable | unavailable | unavailable | unavailable | "
            "94.00/101.00 | no",
            output,
        )
        self.assertIn("premarket activity detected", output)
        self.assertNotIn("Premarket change vs prior-session comparison close: +0.00%", output)
        self.assertNotIn("Biggest risk\n", output)

    def test_stale_premarket_values_are_not_rendered_as_current(self) -> None:
        result = session_portfolio_result()
        stale_item = replace(
            result.session_summary.items[0],
            premarket_price_timestamp="2026-06-18T12:00:00+00:00",
            premarket_price=105.0,
            premarket_change_pct=5.0,
            overnight_support=97.0,
            overnight_resistance=106.0,
            abnormal_move=True,
            observed_market_date_et="2026-06-18",
            session_date_valid=False,
            session_validation_reason=(
                "Newest observed premarket data is from 2026-06-18, not 2026-06-22."
            ),
        )
        stale_summary = replace(
            result.session_summary,
            items=(stale_item, result.session_summary.items[1]),
            activity_symbols=(),
            abnormal_symbols=(),
            biggest_premarket_gainer=None,
            weighted_premarket_move_pct=None,
            weighted_positions_count=0,
            weighted_market_value_coverage_pct=0.0,
            requested_market_date_et="2026-06-22",
            latest_observed_market_date_et="2026-06-18",
            session_started=True,
            current_date_positions_count=0,
        )
        output = format_portfolio_analysis(
            replace(result, session_summary=stale_summary)
        )
        summary_body = section_body(output, "Portfolio session summary")
        table_body = section_body(output, "Per-position session table")
        notes_body = section_body(output, "Session notes")

        self.assertIn(
            "Current premarket movement is unavailable for 2026-06-22",
            summary_body,
        )
        self.assertIn(
            "newest available premarket observations are from 2026-06-18",
            summary_body,
        )
        self.assertNotIn("+5.00%", summary_body)
        self.assertIn("BROK | unavailable | unavailable | unavailable", table_body)
        self.assertNotIn("105.00", table_body)
        self.assertNotIn("+5.00%", table_body)
        self.assertIn("not 2026-06-22", notes_body)

    def test_premarket_before_open_reports_not_started(self) -> None:
        result = session_portfolio_result()
        summary = replace(
            result.session_summary,
            biggest_premarket_gainer=None,
            weighted_premarket_move_pct=None,
            weighted_positions_count=0,
            requested_market_date_et="2026-06-22",
            latest_observed_market_date_et="2026-06-18",
            session_started=False,
            current_date_positions_count=0,
        )
        output = format_portfolio_analysis(replace(result, session_summary=summary))

        self.assertIn(
            "Premarket has not begun for 2026-06-22; no current-date movement is available",
            output,
        )

    def test_after_hours_question_filters_detected_activity_without_recomputing_fields(self) -> None:
        output = format_portfolio_analysis(session_portfolio_result(PortfolioQuestionKind.AFTER_HOURS))

        self.assertIn("After-hours activity was detected for 1/3 held positions", output)
        self.assertIn("Holdings with detected after-hours activity: EST", output)
        self.assertIn("Holdings marked abnormal_move: BROK", output)

    def test_output_has_no_forbidden_language(self) -> None:
        output = format_portfolio_analysis(portfolio_result())

        validate_advisory_text(output)
        lowered = output.lower()
        for phrase in ("buy now", "sell now", "stop loss", "place an order", "execute this trade"):
            self.assertNotIn(phrase, lowered)

    def test_risk_lens_output_has_no_forbidden_language(self) -> None:
        output = format_portfolio_analysis(risk_lens_result())

        validate_advisory_text(output)
        lowered = output.lower()
        for phrase in ("buy now", "sell now", "stop loss", "place an order", "execute this trade"):
            self.assertNotIn(phrase, lowered)


if __name__ == "__main__":
    unittest.main()
