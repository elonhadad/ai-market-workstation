import unittest

from ai_market_workstation.confidence_wording import (
    format_trader_confidence_limits,
    trader_confidence_limit,
    trader_limitation,
)


class ConfidenceWordingTests(unittest.TestCase):
    def test_raw_cap_identifier_translates_to_trader_wording(self) -> None:
        self.assertEqual(
            trader_confidence_limit("stale_cache_primary_source:65"),
            "price data is stale or cached (confidence cap: 65%)",
        )

    def test_mv_tic_cap_identifier_translates_without_internal_name(self) -> None:
        output = trader_confidence_limit(
            "mv_tic:50:Candle context is historical-only"
        )

        self.assertEqual(
            output,
            "candle data is historical-only (confidence cap: 50%)",
        )
        self.assertNotIn("mv_tic", output)

    def test_confidence_limit_summary_uses_plain_english(self) -> None:
        output = format_trader_confidence_limits(
            (
                "delayed_data_only:85",
                "no_fresh_volume:75",
                "analysis:fallback_candles",
            )
        )

        self.assertIn("Confidence is limited mainly because:", output)
        self.assertIn("price data is delayed", output)
        self.assertIn("volume confirmation is incomplete", output)
        self.assertIn("candle data comes from fallback or historical sources", output)
        self.assertNotIn("delayed_data_only", output)
        self.assertNotIn("no_fresh_volume", output)

    def test_normal_limitation_preserves_sentence_but_hides_internal_engine_names(self) -> None:
        self.assertEqual(
            trader_limitation("Daily State baseline was unavailable."),
            "Today baseline was unavailable.",
        )
        self.assertEqual(
            trader_limitation("MV-TIC setup read used fallback candles."),
            "setup read used fallback candles.",
        )


if __name__ == "__main__":
    unittest.main()
