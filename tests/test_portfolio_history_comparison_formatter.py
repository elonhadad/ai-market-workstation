from __future__ import annotations

import re
import tempfile
import unittest
from dataclasses import replace

from ai_market_workstation.models import (
    PortfolioComparisonRequest,
    PortfolioSnapshotRankName,
    PortfolioSnapshotVersionMetadata,
)
from ai_market_workstation.portfolio_history import compare_portfolio_history, compare_portfolio_snapshots
from ai_market_workstation.response import format_portfolio_comparison
from tests.test_portfolio_history_comparison import _store, _rankings, _snapshot, _version


class PortfolioHistoryComparisonFormatterTests(unittest.TestCase):
    def test_required_sections_appear(self) -> None:
        output = format_portfolio_comparison(_comparison_result())

        for section in (
            "Comparison summary",
            "Baseline/current snapshots",
            "Portfolio health direction",
            "Biggest improvements",
            "Biggest deteriorations",
            "Rank movement",
            "Added/removed positions",
            "Quantity changes",
            "Data/compatibility limitations",
            "Confidence",
            "Advisory note",
        ):
            with self.subTest(section=section):
                self.assertIn(section, output)

    def test_no_baseline_output_fails_closed_without_movement_claim(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = _store(tmpdir)
            store.insert_snapshot(_snapshot(snapshot_id=None))

            result = compare_portfolio_history(
                store,
                PortfolioComparisonRequest(portfolio_scope_id="scope-main"),
            )

        output = format_portfolio_comparison(result)

        self.assertIn("No baseline snapshot exists", output)
        self.assertIn("Unavailable because no comparable stored baseline was available", output)
        self.assertIn("Rank movement is unavailable", output)
        self.assertNotIn("top symbol changed", output)

    def test_previous_snapshot_comparison_output(self) -> None:
        output = format_portfolio_comparison(_comparison_result())

        self.assertIn("Compared stored portfolio snapshot 1 to 2", output)
        self.assertIn("Interval: previous snapshot", output)
        self.assertIn("Snapshots used: 2", output)

    def test_rank_movement_output(self) -> None:
        result = compare_portfolio_snapshots(
            current=_snapshot(
                snapshot_id=2,
                rankings=_rankings({PortfolioSnapshotRankName.ATTENTION_FIRST: ("MNTS", "v1")}),
            ),
            baseline=_snapshot(
                snapshot_id=1,
                rankings=_rankings({PortfolioSnapshotRankName.ATTENTION_FIRST: ("DRAM", "v1")}),
            ),
            comparison_interval="previous snapshot",
        )

        output = format_portfolio_comparison(result)

        self.assertIn("attention first: top symbol changed from DRAM to MNTS", output)
        self.assertNotIn("risk_rank_change", output)

    def test_improvement_and_deterioration_output(self) -> None:
        output = format_portfolio_comparison(_comparison_result())

        self.assertIn("Biggest improvements", output)
        self.assertIn("IMPR", output)
        self.assertIn("broker PnL change +50.00", output)
        self.assertIn("Biggest deteriorations", output)
        self.assertIn("DETR", output)
        self.assertIn("broker PnL change -60.00", output)

    def test_added_removed_output(self) -> None:
        result = compare_portfolio_snapshots(
            current=_snapshot(snapshot_id=2, symbols=("DRAM", "NEW")),
            baseline=_snapshot(snapshot_id=1, symbols=("DRAM", "OLD")),
            comparison_interval="previous snapshot",
        )

        output = format_portfolio_comparison(result)

        self.assertIn("Added: NEW", output)
        self.assertIn("Removed: OLD", output)

    def test_quantity_change_warning(self) -> None:
        result = compare_portfolio_snapshots(
            current=_snapshot(snapshot_id=2, quantity=25.0),
            baseline=_snapshot(snapshot_id=1, quantity=10.0),
            comparison_interval="previous snapshot",
        )

        output = format_portfolio_comparison(result)

        self.assertIn("quantity changed from 10.00 to 25.00", output)
        self.assertIn("position-size effects", output)

    def test_incompatible_versions_output(self) -> None:
        result = compare_portfolio_snapshots(
            current=_snapshot(
                snapshot_id=2,
                version=_version(confidence_model_version="confidence-v2"),
            ),
            baseline=_snapshot(snapshot_id=1),
            comparison_interval="previous snapshot",
        )

        output = format_portfolio_comparison(result, verbose=True)

        self.assertIn("Confidence model version mismatch caps comparison confidence", output)
        self.assertIn("confidence model mismatch (confidence cap: 60%)", output)
        self.assertNotIn("confidence_model_mismatch:60", output)

    def test_no_forbidden_trading_language(self) -> None:
        output = format_portfolio_comparison(_comparison_result()).lower()

        for word in ("buy", "sell", "hold", "stop", "action", "trade", "trading", "order"):
            with self.subTest(word=word):
                self.assertIsNone(re.search(rf"\b{word}\b", output))


def _comparison_result():
    baseline = _snapshot_with_pnls(
        snapshot_id=1,
        symbol_pnls={"IMPR": -100.0, "DETR": -40.0},
    )
    current = _snapshot_with_pnls(
        snapshot_id=2,
        symbol_pnls={"IMPR": -50.0, "DETR": -100.0},
    )
    return compare_portfolio_snapshots(
        current=current,
        baseline=baseline,
        comparison_interval="previous snapshot",
    )


def _snapshot_with_pnls(
    *,
    snapshot_id: int,
    symbol_pnls: dict[str, float],
    version: PortfolioSnapshotVersionMetadata | None = None,
):
    base = _snapshot(
        snapshot_id=snapshot_id,
        symbols=tuple(symbol_pnls),
        version=version,
    )
    positions = tuple(
        replace(
            position,
            broker_pnl=symbol_pnls[position.canonical_symbol],
            broker_pnl_pct=symbol_pnls[position.canonical_symbol] / (position.market_value or 1.0),
        )
        for position in base.positions
    )
    return replace(
        base,
        positions=positions,
        total_broker_reported_pnl=sum(symbol_pnls.values()),
    )


if __name__ == "__main__":
    unittest.main()
