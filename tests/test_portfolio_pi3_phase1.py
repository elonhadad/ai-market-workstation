from __future__ import annotations

import unittest

from ai_market_workstation.models import (
    PortfolioPI3QuestionKind,
    PortfolioPI3Request,
    PortfolioTrendWindowPolicy,
    PortfolioTrendWindowRequest,
)
from ai_market_workstation.portfolio_pi3 import (
    PORTFOLIO_PI3_COMPATIBILITY_MODEL_VERSION,
    PORTFOLIO_TREND_WINDOW_POLICY_VERSION,
    PortfolioPI3WindowSelectionError,
    select_trend_window,
    validate_pi3_snapshot_compatibility,
)
from tests.fixtures.portfolio_pi3_fixtures import make_pi3_snapshot, make_pi3_snapshot_series


class PortfolioPI3Phase1Tests(unittest.TestCase):
    def test_pi3_request_defaults_to_trend_lookback(self) -> None:
        request = PortfolioPI3Request(portfolio_scope_id="scope-main")

        self.assertEqual(request.kind, PortfolioPI3QuestionKind.TREND)
        self.assertEqual(request.window.policy, PortfolioTrendWindowPolicy.LOOKBACK_DAYS)
        self.assertEqual(request.window.lookback_days, 7)

    def test_lookback_window_selects_scoped_snapshots_in_date_range(self) -> None:
        snapshots = (
            *make_pi3_snapshot_series(
                ("2026-06-08", "2026-06-10", "2026-06-12"),
                scope_id="scope-main",
            ),
            make_pi3_snapshot(snapshot_id=99, market_date_et="2026-06-12", scope_id="scope-alt"),
        )
        request = PortfolioPI3Request(
            portfolio_scope_id="scope-main",
            window=PortfolioTrendWindowRequest(
                policy=PortfolioTrendWindowPolicy.LOOKBACK_DAYS,
                lookback_days=3,
                anchor_market_date_et="2026-06-12",
            ),
        )

        selection = select_trend_window(snapshots, request)

        self.assertEqual(selection.policy_version, PORTFOLIO_TREND_WINDOW_POLICY_VERSION)
        self.assertEqual(selection.anchor_market_date_et, "2026-06-12")
        self.assertEqual(selection.start_market_date_et, "2026-06-10")
        self.assertEqual(selection.end_market_date_et, "2026-06-12")
        self.assertEqual(selection.selected_snapshot_ids, (2, 3))
        self.assertEqual(selection.excluded_snapshot_ids, (99,))
        self.assertIn("different portfolio scope", selection.limitations[0])

    def test_week_to_date_window_uses_anchor_week_monday(self) -> None:
        snapshots = make_pi3_snapshot_series(
            ("2026-06-05", "2026-06-08", "2026-06-10", "2026-06-12")
        )
        request = PortfolioPI3Request(
            portfolio_scope_id="scope-main",
            window=PortfolioTrendWindowRequest(
                policy=PortfolioTrendWindowPolicy.WEEK_TO_DATE,
                anchor_market_date_et="2026-06-12",
            ),
        )

        selection = select_trend_window(snapshots, request)

        self.assertEqual(selection.start_market_date_et, "2026-06-08")
        self.assertEqual(selection.end_market_date_et, "2026-06-12")
        self.assertEqual(selection.selected_snapshot_ids, (2, 3, 4))

    def test_last_completed_week_window_uses_prior_monday_to_friday(self) -> None:
        snapshots = make_pi3_snapshot_series(
            ("2026-06-01", "2026-06-03", "2026-06-05", "2026-06-08")
        )
        request = PortfolioPI3Request(
            portfolio_scope_id="scope-main",
            window=PortfolioTrendWindowRequest(
                policy=PortfolioTrendWindowPolicy.LAST_COMPLETED_WEEK,
                anchor_market_date_et="2026-06-10",
            ),
        )

        selection = select_trend_window(snapshots, request)

        self.assertEqual(selection.start_market_date_et, "2026-06-01")
        self.assertEqual(selection.end_market_date_et, "2026-06-05")
        self.assertEqual(selection.selected_snapshot_ids, (1, 2, 3))

    def test_custom_window_requires_start_and_end_dates(self) -> None:
        request = PortfolioPI3Request(
            portfolio_scope_id="scope-main",
            window=PortfolioTrendWindowRequest(
                policy=PortfolioTrendWindowPolicy.CUSTOM_MARKET_DATE_RANGE,
                start_market_date_et="2026-06-10",
            ),
        )

        with self.assertRaises(PortfolioPI3WindowSelectionError):
            select_trend_window(make_pi3_snapshot_series(("2026-06-10",)), request)

    def test_compatibility_validation_passes_same_scope_and_versions(self) -> None:
        snapshots = make_pi3_snapshot_series(("2026-06-10", "2026-06-12"))

        validation = validate_pi3_snapshot_compatibility(snapshots, portfolio_scope_id="scope-main")

        self.assertEqual(validation.model_version, PORTFOLIO_PI3_COMPATIBILITY_MODEL_VERSION)
        self.assertTrue(validation.comparable)
        self.assertTrue(validation.trend_available)
        self.assertTrue(validation.rank_trend_available)
        self.assertEqual(validation.confidence_caps, ())
        self.assertEqual(validation.blocking_reasons, ())

    def test_compatibility_validation_blocks_scope_mismatch(self) -> None:
        snapshots = (
            make_pi3_snapshot(snapshot_id=1, scope_id="scope-main"),
            make_pi3_snapshot(snapshot_id=2, scope_id="scope-alt"),
        )

        validation = validate_pi3_snapshot_compatibility(snapshots, portfolio_scope_id="scope-main")

        self.assertFalse(validation.comparable)
        self.assertFalse(validation.trend_available)
        self.assertIn("scope_mismatch", validation.blocking_reasons)

    def test_compatibility_validation_blocks_schema_mismatch(self) -> None:
        snapshots = (
            make_pi3_snapshot(snapshot_id=1, snapshot_schema_version=1),
            make_pi3_snapshot(snapshot_id=2, snapshot_schema_version=2),
        )

        validation = validate_pi3_snapshot_compatibility(snapshots, portfolio_scope_id="scope-main")

        self.assertFalse(validation.comparable)
        self.assertFalse(validation.trend_available)
        self.assertIn("snapshot_schema_version_mismatch", validation.blocking_reasons)

    def test_compatibility_validation_caps_engine_mismatch(self) -> None:
        snapshots = (
            make_pi3_snapshot(snapshot_id=1, engine_version="portfolio_engine_v1"),
            make_pi3_snapshot(snapshot_id=2, engine_version="portfolio_engine_v2"),
        )

        validation = validate_pi3_snapshot_compatibility(snapshots, portfolio_scope_id="scope-main")

        self.assertTrue(validation.comparable)
        self.assertTrue(validation.trend_available)
        self.assertIn("engine_version_mismatch:65", validation.confidence_caps)
        self.assertIn("Engine version mismatch", validation.limitations[0])

    def test_compatibility_validation_disables_rank_trend_on_ranking_version_mismatch(self) -> None:
        snapshots = (
            make_pi3_snapshot(snapshot_id=1, ranking_version="pi1_ranking_v1"),
            make_pi3_snapshot(snapshot_id=2, ranking_version="pi1_ranking_v2"),
        )

        validation = validate_pi3_snapshot_compatibility(snapshots, portfolio_scope_id="scope-main")

        self.assertTrue(validation.comparable)
        self.assertTrue(validation.trend_available)
        self.assertFalse(validation.rank_trend_available)
        self.assertIn("ranking_version_mismatch", validation.limitations[0])

    def test_fixture_builder_is_deterministic(self) -> None:
        first = make_pi3_snapshot_series(("2026-06-10", "2026-06-12"))
        second = make_pi3_snapshot_series(("2026-06-10", "2026-06-12"))

        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
