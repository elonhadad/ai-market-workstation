from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_market_workstation.analysis import analyze_with_mocks  # noqa: E402
from ai_market_workstation.models import (  # noqa: E402
    AnalysisMode,
    AnalysisRequest,
    ExtendedHoursSummary,
    Candle,
    CostTier,
    Freshness,
    MemoryObservation,
    NewsItem,
    OutcomeObservation,
    ProviderCapability,
    ProviderResult,
    SectorContext,
    TechnicalSummary,
)
from ai_market_workstation.narratives import detect_narratives  # noqa: E402
from ai_market_workstation.news import analyze_news  # noqa: E402
from ai_market_workstation.response import format_analysis  # noqa: E402
from ai_market_workstation.sector import _peer_data_limitation, analyze_sector_context  # noqa: E402
from ai_market_workstation.storage.memory import SqliteMarketMemoryStore  # noqa: E402
from ai_market_workstation.taxonomy import taxonomy_for  # noqa: E402


class Phase5MemoryNarrativeTests(unittest.TestCase):
    def test_iren_uses_precise_bitcoin_infrastructure_taxonomy(self) -> None:
        profile = taxonomy_for("IREN")

        self.assertEqual(profile.key, "bitcoin_infrastructure")
        self.assertIn("HPC / AI compute", profile.themes)

    def test_clickbait_finance_headlines_are_not_strong_catalysts(self) -> None:
        summary = analyze_news(
            "IREN",
            [
                NewsItem(
                    "IREN",
                    "10 Information Technology Stocks Whale Activity In Today's Session",
                    "mock",
                    "2026-05-12T14:30:00Z",
                    "company_specific",
                    "medium",
                ),
                NewsItem(
                    "IREN",
                    "What's Going On With IREN Stock Tuesday?",
                    "mock",
                    "2026-05-12T14:30:00Z",
                    "company_specific",
                    "medium",
                ),
            ],
        )

        self.assertEqual(summary.low_quality_count, 2)
        self.assertFalse(summary.has_strong_company_catalyst)
        self.assertLess(summary.average_relevance, 50)
        self.assertLess(summary.confidence_impact, 0)

    def test_company_financing_headline_is_specific_catalyst(self) -> None:
        summary = analyze_news(
            "IREN",
            [
                NewsItem(
                    "IREN",
                    "IREN Prices Upsized $2.6 Billion Convertible Notes Offering",
                    "mock",
                    "2026-05-13T14:30:00Z",
                    "company_specific",
                    "medium",
                )
            ],
        )

        self.assertEqual(summary.strong_company_specific_count, 1)
        self.assertGreaterEqual(summary.average_relevance, 70)
        self.assertGreater(summary.confidence_impact, 0)

    def test_deep_response_includes_narrative_memory_and_outcomes(self) -> None:
        result = analyze_with_mocks(AnalysisRequest("IREN", AnalysisMode.DEEP))
        output = format_analysis(result)

        self.assertIn("Narrative intelligence", output)
        self.assertIn("bitcoin-linked momentum", output)
        self.assertIn("Market memory", output)
        self.assertIn("Prior outcomes", output)
        self.assertIn("warning_partly_confirmed", output)

    def test_response_includes_explainability_and_news_quality(self) -> None:
        result = analyze_with_mocks(AnalysisRequest("INTC", AnalysisMode.DEEP))
        output = format_analysis(result)

        self.assertIn("Explainability", output)
        self.assertIn("Why it may be wrong", output)
        self.assertIn("News quality", output)
        self.assertIn("semiconductor weakness", output)
        self.assertIn("No durable secondary narrative detected", output)

    def test_weak_news_does_not_create_secondary_narratives(self) -> None:
        news = analyze_news(
            "INTC",
            [
                NewsItem(
                    "INTC",
                    "QuickLogic Q1 Earnings Call Highlights",
                    "mock",
                    "2026-05-13T14:30:00Z",
                    "company_specific",
                    "medium",
                ),
                NewsItem(
                    "INTC",
                    "1 No-Brainer S&P 500 Vanguard ETF to Buy Right Now",
                    "mock",
                    "2026-05-13T14:30:00Z",
                    "market",
                    "medium",
                ),
            ],
        )
        narratives = detect_narratives(
            "INTC",
            taxonomy_for("INTC"),
            TechnicalSummary("down", 117.56, 115.00, 129.77, True, 192, "weak"),
            news,
            SectorContext(
                "ai_compute_semiconductors",
                ("MU", "SNDK"),
                ("SOXX", "SMH"),
                -3.7,
                -6.8,
                "weak",
                None,
                "semiconductors_and_ai",
                "weak sector",
            ),
            ExtendedHoursSummary(True, True, True, 1.6, 117.27, 129.77, False, "overnight gap"),
        )

        self.assertEqual(tuple(item.tag for item in narratives.signals), ("semiconductor_weakness",))

    def test_peer_fallback_is_disclosed_without_raw_provider_error(self) -> None:
        context = analyze_sector_context("PYPL", _PeerFallbackRouter())

        self.assertIn("Some peer/sector data was unavailable from the primary provider", context.note)
        self.assertIn("SQ", context.note)
        self.assertNotIn("reqId", context.note)
        self.assertNotIn("contract", context.note.lower())

    def test_peer_fallback_limitation_deduplicates_symbols(self) -> None:
        note = _peer_data_limitation(("MU", "SNDK", "SMH", "SOXX", "SOXX", "SMH", "SOXL"), ())

        self.assertIn("MU, SNDK, SMH, SOXX, SOXL", note)
        self.assertEqual(note.count("SOXX"), 1)
        self.assertEqual(note.count("SMH"), 1)

    def test_sqlite_market_memory_records_and_retrieves_outcomes(self) -> None:
        migration = Path(__file__).resolve().parents[1] / "src/ai_market_workstation/storage/migrations/001_initial_schema.sql"
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "memory.sqlite"
            store = SqliteMarketMemoryStore(db_path)
            store._connection.executescript(migration.read_text())

            store.record_analysis_memory(
                MemoryObservation(
                    symbol_or_group="bitcoin_infrastructure",
                    memory_type="pattern_observation",
                    summary="Bitcoin infrastructure rallies faded when ETF momentum cooled.",
                    narrative_tags=("bitcoin_linked_momentum",),
                    confidence_at_time=58,
                    outcome_status="mixed",
                    created_at="2026-05-12T14:30:00Z",
                )
            )
            store.record_outcome(
                OutcomeObservation(
                    symbol="IREN",
                    horizon="next_session",
                    observed_move=-2.0,
                    outcome_label="warning_partly_confirmed",
                    notes="Strength faded after related peers cooled.",
                    evaluated_at="2026-05-13T20:00:00Z",
                )
            )
            store.close()

            reopened = SqliteMarketMemoryStore(db_path)
            summary = reopened.retrieve(
                "IREN",
                taxonomy_for("IREN"),
                analyze_with_mocks(AnalysisRequest("IREN", AnalysisMode.DEEP)).narrative_summary,
            )
            reopened.close()

        self.assertEqual(summary.observations[0].memory_type, "pattern_observation")
        self.assertEqual(summary.outcomes[0].outcome_label, "warning_partly_confirmed")


class _PeerFallbackRouter:
    def get_candles(
        self,
        symbol: str,
        timeframe: str,
        extended_hours: bool = True,
        duration: str = "1 D",
    ) -> ProviderResult[list[Candle]]:
        upper = symbol.upper()
        candle = Candle(upper, timeframe, "2026-05-13T14:30:00Z", 100.0, 102.0, 99.0, 101.0, 1000, extended_hours)
        fallback = upper == "SQ"
        return ProviderResult(
            provider="yahoo_fallback" if fallback else "ibkr",
            capability=ProviderCapability.CANDLES,
            data=[candle],
            timestamp=candle.timestamp,
            freshness=Freshness.HISTORICAL_ONLY,
            latency_ms=1,
            cost_tier=CostTier.FREE_UNOFFICIAL if fallback else CostTier.PREMIUM_LOCAL,
            cached=False,
            fallback_chain=("ibkr", "yahoo_fallback") if fallback else ("ibkr",),
            is_fallback=fallback,
        )


if __name__ == "__main__":
    unittest.main()
