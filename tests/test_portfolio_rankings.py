from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_market_workstation.models import Freshness, PortfolioPositionAssessment  # noqa: E402
from ai_market_workstation.portfolio import (  # noqa: E402
    PNL_SOURCE_BROKER,
    PNL_SOURCE_ESTIMATED,
    attention_first_score,
    rank_attention_first,
    rank_biggest_loss,
    rank_biggest_negative_contributor,
    rank_biggest_positive_contributor,
    rank_closest_to_support,
    rank_highest_data_quality_risk,
    rank_largest_market_value,
    rank_stale_data_risk,
    rank_strongest_technical,
    rank_weakest_technical,
)
from ai_market_workstation.safety import validate_advisory_text  # noqa: E402


def assessment(
    symbol: str,
    *,
    market_value: float | None = 1000.0,
    pnl: float | None = 0.0,
    pnl_pct: float | None = 0.0,
    pnl_source: str = PNL_SOURCE_BROKER,
    latest_price: float | None = 100.0,
    support: float | None = 90.0,
    distance_to_support_pct: float | None = None,
    technical_score: int | None = 60,
    technical_trend: str | None = "mixed",
    freshness: Freshness = Freshness.REALTIME,
    data_quality_flags: tuple[str, ...] = (),
    concentration_pct: float | None = 5.0,
    limitations: tuple[str, ...] = (),
) -> PortfolioPositionAssessment:
    return PortfolioPositionAssessment(
        symbol=symbol,
        quantity=10,
        market_value=market_value,
        pnl=pnl,
        pnl_pct=pnl_pct,
        pnl_source=pnl_source,
        concentration_pct=concentration_pct,
        correlation_cluster=None,
        latest_price=latest_price,
        support=support,
        resistance=120.0,
        distance_to_support_pct=distance_to_support_pct,
        technical_score=technical_score,
        technical_trend=technical_trend,
        confidence_score=70,
        confidence_band="Good confidence",
        freshness=freshness,
        data_quality_flags=data_quality_flags,
        limitations=limitations,
    )


class PortfolioRankingTests(unittest.TestCase):
    def test_mixed_winners_and_losers_ranked_correctly(self) -> None:
        items = (
            assessment("WIN", pnl=250, pnl_pct=12),
            assessment("LOSS", pnl=-500, pnl_pct=-20),
            assessment("FLAT", pnl=0, pnl_pct=0),
        )

        ranking = rank_biggest_loss(items)

        self.assertEqual(ranking[0].symbol, "LOSS")
        self.assertEqual(ranking[0].score, 500)
        self.assertIn("Broker-reported PnL", ranking[0].evidence[0])

    def test_missing_pnl_is_limited_not_zero(self) -> None:
        items = (
            assessment("LOSS", pnl=-100, pnl_pct=-5),
            assessment("MISS", pnl=None, pnl_pct=None),
        )

        ranking = rank_biggest_loss(items)

        self.assertEqual(ranking[0].symbol, "LOSS")
        self.assertEqual(ranking[-1].symbol, "MISS")
        self.assertLess(ranking[-1].score, 0)
        self.assertIn("missing PnL was not treated as zero", " ".join(ranking[-1].limitations))

    def test_largest_market_value_ranking(self) -> None:
        items = (
            assessment("SMALL", market_value=200),
            assessment("BIG", market_value=5000),
            assessment("MISS", market_value=None),
        )

        ranking = rank_largest_market_value(items)

        self.assertEqual(ranking[0].symbol, "BIG")
        self.assertEqual(ranking[-1].symbol, "MISS")
        self.assertIn("missing market value was not treated as zero", " ".join(ranking[-1].limitations))

    def test_closest_to_support_ranking(self) -> None:
        items = (
            assessment("FAR", latest_price=100, support=80),
            assessment("CLOSE", latest_price=100, support=98),
        )

        ranking = rank_closest_to_support(items)

        self.assertEqual(ranking[0].symbol, "CLOSE")
        self.assertIn("2.0% above modeled support", " ".join(ranking[0].evidence))

    def test_below_support_ranks_first(self) -> None:
        items = (
            assessment("CLOSE", latest_price=100, support=98),
            assessment("BELOW", latest_price=95, support=100),
        )

        ranking = rank_closest_to_support(items)

        self.assertEqual(ranking[0].symbol, "BELOW")
        self.assertGreater(ranking[0].score, ranking[1].score)
        self.assertIn("below modeled support", " ".join(ranking[0].evidence))

    def test_missing_support_is_disclosed(self) -> None:
        item = assessment("MISS", latest_price=100, support=None)

        ranking = rank_closest_to_support((item,))

        self.assertEqual(ranking[0].symbol, "MISS")
        self.assertLess(ranking[0].score, 0)
        self.assertIn("Support distance is unavailable", " ".join(ranking[0].limitations))

    def test_strongest_technical(self) -> None:
        items = (
            assessment("WEAK", technical_score=35, technical_trend="down", pnl=-50, pnl_pct=-5),
            assessment("STRONG", technical_score=82, technical_trend="up", pnl=300, pnl_pct=15),
        )

        ranking = rank_strongest_technical(items)

        self.assertEqual(ranking[0].symbol, "STRONG")
        self.assertIn("strongest current technical read", ranking[0].label)

    def test_weakest_technical(self) -> None:
        items = (
            assessment("STRONG", technical_score=82, technical_trend="up", pnl=300, pnl_pct=15),
            assessment("WEAK", technical_score=35, technical_trend="down", latest_price=100, support=99),
        )

        ranking = rank_weakest_technical(items)

        self.assertEqual(ranking[0].symbol, "WEAK")
        self.assertIn("weakest current technical picture", ranking[0].label)

    def test_biggest_positive_and_negative_contributors(self) -> None:
        items = (
            assessment("GAIN", pnl=600, pnl_pct=30),
            assessment("LOSS", pnl=-700, pnl_pct=-25),
            assessment("EST", pnl=100, pnl_pct=8, pnl_source=PNL_SOURCE_ESTIMATED),
        )

        positive = rank_biggest_positive_contributor(items)
        negative = rank_biggest_negative_contributor(items)

        self.assertEqual(positive[0].symbol, "GAIN")
        self.assertEqual(negative[0].symbol, "LOSS")
        self.assertIn("Estimated PnL", " ".join(positive[1].evidence))

    def test_highest_data_quality_risk(self) -> None:
        items = (
            assessment("CLEAN"),
            assessment("RISK", data_quality_flags=("fallback_price", "missing_news"), pnl=None, market_value=None),
        )

        ranking = rank_highest_data_quality_risk(items)

        self.assertEqual(ranking[0].symbol, "RISK")
        self.assertGreater(ranking[0].score, ranking[1].score)
        self.assertIn("fallback price", " ".join(ranking[0].evidence))
        self.assertIn("PnL is unavailable", " ".join(ranking[0].evidence))

    def test_stale_data_risk(self) -> None:
        items = (
            assessment("CLEAN"),
            assessment("STALE", freshness=Freshness.STALE_CACHE, data_quality_flags=("stale_candles",)),
        )

        ranking = rank_stale_data_risk(items)

        self.assertEqual(ranking[0].symbol, "STALE")
        self.assertGreater(ranking[0].score, 0)
        self.assertIn("stale", " ".join(ranking[0].evidence).lower())

    def test_attention_first_with_missing_components(self) -> None:
        item = assessment(
            "PARTIAL",
            pnl=None,
            pnl_pct=None,
            latest_price=None,
            support=None,
            concentration_pct=None,
            data_quality_flags=("fallback_price",),
        )

        ranking = rank_attention_first((item,))

        self.assertEqual(ranking[0].symbol, "PARTIAL")
        self.assertEqual(attention_first_score(item), ranking[0].score)
        limitations = " ".join(ranking[0].limitations)
        self.assertIn("Omitted support proximity", limitations)
        self.assertIn("Omitted negative contribution", limitations)
        self.assertIn("Omitted concentration", limitations)

    def test_deterministic_explanations(self) -> None:
        item = assessment("DET", technical_score=70, technical_trend="up")

        first = rank_strongest_technical((item,))[0]
        second = rank_strongest_technical((item,))[0]

        self.assertEqual(first.explanation, second.explanation)
        self.assertEqual(first.evidence, second.evidence)
        self.assertIn("Score", first.explanation)
        self.assertIn("This is an evidence ranking", first.explanation)

    def test_generated_labels_evidence_and_explanations_have_no_forbidden_language(self) -> None:
        items = (
            assessment("GAIN", pnl=600, pnl_pct=30, technical_score=85, technical_trend="up"),
            assessment("LOSS", pnl=-700, pnl_pct=-25, technical_score=30, technical_trend="down"),
            assessment("STALE", freshness=Freshness.STALE_CACHE, data_quality_flags=("stale_candles",)),
        )
        rankings = (
            rank_biggest_loss(items)
            + rank_largest_market_value(items)
            + rank_closest_to_support(items)
            + rank_weakest_technical(items)
            + rank_strongest_technical(items)
            + rank_biggest_positive_contributor(items)
            + rank_biggest_negative_contributor(items)
            + rank_highest_data_quality_risk(items)
            + rank_stale_data_risk(items)
            + rank_attention_first(items)
        )

        for item in rankings:
            with self.subTest(symbol=item.symbol, label=item.label):
                validate_advisory_text(item.label)
                validate_advisory_text("\n".join(item.evidence))
                validate_advisory_text(item.explanation)


if __name__ == "__main__":
    unittest.main()
