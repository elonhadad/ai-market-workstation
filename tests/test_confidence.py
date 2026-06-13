from __future__ import annotations

import sys
import unittest
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_market_workstation.analysis import _quote_candle_disagreement, build_mock_router  # noqa: E402
from ai_market_workstation.confidence import compute_confidence  # noqa: E402
from ai_market_workstation.models import Freshness, NewsSummary, SectorContext  # noqa: E402


class ConfidenceTests(unittest.TestCase):
    def test_delayed_data_cap_is_applied(self) -> None:
        router = build_mock_router()
        quote = replace(router.get_quote("INTC"), timestamp=datetime.now(UTC).replace(microsecond=0).isoformat())
        news = router.get_news("INTC")
        status = router.get_data_status(quote, news)
        confidence = compute_confidence(status, is_held=True)
        self.assertLessEqual(confidence.final_score, 85)
        self.assertIn("delayed_data_only:85", confidence.caps_applied)

    def test_provider_disagreement_cap_is_applied(self) -> None:
        router = build_mock_router()
        status = router.get_data_status(router.get_quote("INTC"), router.get_news("INTC"))
        confidence = compute_confidence(status, is_held=True, provider_disagreement=True)
        self.assertLessEqual(confidence.final_score, 80)
        self.assertIn("significant_provider_disagreement:80", confidence.caps_applied)

    def test_quote_candle_disagreement_detection_is_active(self) -> None:
        router = build_mock_router()
        quote = router.get_quote("INTC")
        candles = router.get_candles("INTC", "5 mins")
        adjusted_quote = replace(quote, data=replace(quote.data, last=50.0))
        status = router.get_data_status(adjusted_quote, router.get_news("INTC"), candles)

        self.assertTrue(_quote_candle_disagreement(status))

    def test_stale_cache_cap_is_applied(self) -> None:
        router = build_mock_router()
        status = router.get_data_status(router.get_quote("INTC"), router.get_news("INTC"))
        stale_price = replace(status.price, freshness=Freshness.STALE_CACHE, cached=True)
        stale_status = replace(status, price=stale_price, volume_reliable=False)
        confidence = compute_confidence(stale_status, is_held=True)
        self.assertLessEqual(confidence.final_score, 65)
        self.assertIn("stale_cache_primary_source:65", confidence.caps_applied)

    def test_non_held_omits_position_score(self) -> None:
        router = build_mock_router()
        status = router.get_data_status(router.get_quote("PYPL"), router.get_news("PYPL"))
        confidence = compute_confidence(status, is_held=False)
        self.assertIsNone(confidence.position)

    def test_combined_news_and_sector_cap_activates_when_both_missing(self) -> None:
        """Cap activates when BOTH news AND sector context are insufficient."""
        router = build_mock_router()
        quote = router.get_quote("INTC")
        news = router.get_news("INTC")
        status = router.get_data_status(quote, news)
        # Make news unavailable (freshness must be UNAVAILABLE for .available to return False)
        unavailable_news = replace(status.news, data=None, freshness=Freshness.UNAVAILABLE)
        unavailable_status = replace(status, news=unavailable_news)

        confidence = compute_confidence(
            unavailable_status,
            is_held=True,
            sector_context=None,  # No sector context
        )
        self.assertLessEqual(confidence.final_score, 70)
        self.assertIn("missing_news_and_sector_context:70", confidence.caps_applied)

    def test_combined_cap_activates_with_weak_news_and_no_peer_data(self) -> None:
        """Cap activates when news is very weak quality AND sector has no peer data."""
        router = build_mock_router()
        status = router.get_data_status(router.get_quote("INTC"), router.get_news("INTC"))
        weak_news = NewsSummary(
            items=(),
            top_items=(),
            strong_company_specific_count=0,
            sector_specific_count=0,
            generic_count=3,
            low_quality_count=3,
            average_relevance=20,
            average_quality=30,
            has_strong_company_catalyst=False,
            confidence_impact=0,
            explanation="Generic coverage only.",
        )
        no_peer_sector = SectorContext(
            group=None,
            peers=(),
            sector_symbols=(),
            average_peer_change_pct=None,
            symbol_change_pct=None,
            sector_trend="unknown",
            divergence=None,
            correlated_risk_cluster=None,
            note="No reliable peer data.",
        )
        confidence = compute_confidence(
            status,
            is_held=True,
            news_summary=weak_news,
            sector_context=no_peer_sector,
        )
        self.assertLessEqual(confidence.final_score, 70)
        self.assertIn("missing_news_and_sector_context:70", confidence.caps_applied)

    def test_combined_cap_does_not_activate_when_only_news_missing(self) -> None:
        """Cap must NOT activate when only news is missing but sector is fine."""
        router = build_mock_router()
        status = router.get_data_status(router.get_quote("INTC"), router.get_news("INTC"))
        unavailable_news = replace(status.news, data=None, freshness=Freshness.UNAVAILABLE)
        unavailable_status = replace(status, news=unavailable_news)
        good_sector = SectorContext(
            group="semiconductor",
            peers=("MU", "AMD"),
            sector_symbols=("MU", "AMD", "NVDA"),
            average_peer_change_pct=1.2,
            symbol_change_pct=-0.5,
            sector_trend="strong",
            divergence=None,
            correlated_risk_cluster="semiconductor",
            note="Peer basket is strong.",
        )
        confidence = compute_confidence(
            unavailable_status,
            is_held=True,
            sector_context=good_sector,
        )
        self.assertNotIn("missing_news_and_sector_context:70", confidence.caps_applied)

    def test_combined_cap_does_not_activate_when_only_sector_missing(self) -> None:
        """Cap must NOT activate when only sector is missing but news is strong."""
        router = build_mock_router()
        status = router.get_data_status(router.get_quote("INTC"), router.get_news("INTC"))
        strong_news = NewsSummary(
            items=(),
            top_items=(),
            strong_company_specific_count=2,
            sector_specific_count=1,
            generic_count=0,
            low_quality_count=0,
            average_relevance=80,
            average_quality=75,
            has_strong_company_catalyst=True,
            confidence_impact=3,
            explanation="Strong company-specific coverage.",
        )
        confidence = compute_confidence(
            status,
            is_held=True,
            news_summary=strong_news,
            sector_context=None,
        )
        self.assertNotIn("missing_news_and_sector_context:70", confidence.caps_applied)


if __name__ == "__main__":
    unittest.main()
