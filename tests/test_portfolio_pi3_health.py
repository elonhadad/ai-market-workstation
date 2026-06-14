from __future__ import annotations

import unittest

from ai_market_workstation.models import (
    PortfolioHealthComponent,
    PortfolioHealthMovementDirection,
    PortfolioHealthScore,
)
from ai_market_workstation.portfolio_pi3 import (
    PORTFOLIO_HEALTH_SCORE_VERSION,
    classify_health_band,
    classify_health_movement,
    score_portfolio_health,
    validate_pi3_snapshot_compatibility,
)
from tests.fixtures.portfolio_pi3_fixtures import make_pi3_health_snapshot, make_pi3_snapshot


class PortfolioPI3HealthScoreTests(unittest.TestCase):
    def test_classifies_health_bands(self) -> None:
        self.assertEqual(classify_health_band(39.0), "weak")
        self.assertEqual(classify_health_band(40.0), "pressured_or_mixed")
        self.assertEqual(classify_health_band(59.0), "pressured_or_mixed")
        self.assertEqual(classify_health_band(60.0), "stable")
        self.assertEqual(classify_health_band(74.0), "stable")
        self.assertEqual(classify_health_band(75.0), "strong")

    def test_health_score_uses_deterministic_components(self) -> None:
        snapshot = make_pi3_health_snapshot(
            snapshot_id=1,
            broker_pnls=(600.0, 450.0, 300.0),
            market_values=(10000.0, 10000.0, 10000.0),
            support_distances=(18.0, 16.0, 14.0),
            technical_scores=(88, 84, 82),
            confidence_scores=(82, 80, 78),
        )

        health = score_portfolio_health(snapshot)
        components = {component.name: component for component in health.components}
        weighted_total = sum(component.weighted_score or 0.0 for component in health.components)

        self.assertEqual(health.score_version, PORTFOLIO_HEALTH_SCORE_VERSION)
        self.assertEqual(health.band, "strong")
        self.assertGreaterEqual(health.final_score, 75.0)
        self.assertAlmostEqual(health.final_score, weighted_total, places=3)
        self.assertEqual(health.coverage_pct, 100.0)
        self.assertIn("pnl_contribution_quality", components)
        self.assertIn("concentration_exposure_pressure", components)
        self.assertIn("technical_structure", components)
        self.assertIn("support_downside_pressure", components)
        self.assertIn("confidence_data_quality", components)
        self.assertTrue(components["pnl_contribution_quality"].available)
        self.assertTrue(components["technical_structure"].available)
        self.assertFalse(components["recurring_trend_persistence"].available)
        self.assertIn("missing_health_inputs", health.confidence_caps)

    def test_health_score_does_not_reward_missing_inputs_as_healthy(self) -> None:
        snapshot = make_pi3_health_snapshot(
            snapshot_id=1,
            broker_pnls=(None, None),
            market_values=(10000.0, None),
            support_distances=(None, None),
            technical_scores=(None, None),
            confidence_scores=(70, 70),
        )

        health = score_portfolio_health(snapshot)
        unavailable = {component.name for component in health.components if not component.available}

        self.assertIn("pnl_contribution_quality", unavailable)
        self.assertIn("support_downside_pressure", unavailable)
        self.assertLess(health.final_score, 60.0)
        self.assertLess(health.coverage_pct, 100.0)
        self.assertIn("missing_health_inputs", health.confidence_caps)

    def test_health_movement_reports_stronger_only_after_material_non_coverage_change(self) -> None:
        baseline_snapshot = make_pi3_health_snapshot(
            snapshot_id=1,
            broker_pnls=(-600.0, -300.0, -150.0),
            market_values=(10000.0, 10000.0, 10000.0),
            support_distances=(3.0, 4.0, 5.0),
            technical_scores=(42, 45, 48),
            confidence_scores=(70, 70, 70),
        )
        current_snapshot = make_pi3_health_snapshot(
            snapshot_id=2,
            broker_pnls=(600.0, 350.0, 200.0),
            market_values=(10000.0, 10000.0, 10000.0),
            support_distances=(14.0, 12.0, 10.0),
            technical_scores=(66, 68, 70),
            confidence_scores=(72, 72, 72),
        )
        compatibility = validate_pi3_snapshot_compatibility(
            (baseline_snapshot, current_snapshot),
            portfolio_scope_id="scope-main",
        )

        movement = classify_health_movement(
            current=score_portfolio_health(current_snapshot),
            baseline=score_portfolio_health(baseline_snapshot),
            compatibility=compatibility,
        )

        self.assertTrue(movement.movement_available)
        self.assertEqual(movement.direction, PortfolioHealthMovementDirection.STRONGER)
        self.assertTrue(movement.material)
        self.assertFalse(movement.coverage_driven)
        self.assertGreaterEqual(movement.raw_delta, 5.0)

    def test_health_movement_below_materiality_is_unchanged(self) -> None:
        movement = classify_health_movement(
            current=_health_score(
                64.0,
                components=(
                    _component("technical_structure", 64.0),
                    _component("support_downside_pressure", 64.0),
                    _component("confidence_data_quality", 70.0, category="coverage", coverage_driven=True),
                ),
            ),
            baseline=_health_score(
                60.0,
                components=(
                    _component("technical_structure", 60.0),
                    _component("support_downside_pressure", 60.0),
                    _component("confidence_data_quality", 70.0, category="coverage", coverage_driven=True),
                ),
            ),
        )

        self.assertEqual(movement.direction, PortfolioHealthMovementDirection.UNCHANGED)
        self.assertFalse(movement.material)
        self.assertIn("below materiality", " ".join(movement.limitations).lower())

    def test_health_movement_respects_band_hysteresis(self) -> None:
        movement = classify_health_movement(
            current=_health_score(
                60.0,
                components=(
                    _component("technical_structure", 66.0),
                    _component("support_downside_pressure", 66.0),
                ),
            ),
            baseline=_health_score(
                55.0,
                components=(
                    _component("technical_structure", 55.0),
                    _component("support_downside_pressure", 55.0),
                ),
            ),
        )

        self.assertEqual(movement.direction, PortfolioHealthMovementDirection.UNCHANGED)
        self.assertTrue(movement.band_changed)
        self.assertFalse(movement.band_change_confirmed)
        self.assertIn("hysteresis", " ".join(movement.limitations).lower())

    def test_health_movement_allows_band_change_beyond_hysteresis_margin(self) -> None:
        movement = classify_health_movement(
            current=_health_score(
                63.0,
                components=(
                    _component("technical_structure", 67.0),
                    _component("support_downside_pressure", 67.0),
                ),
            ),
            baseline=_health_score(
                55.0,
                components=(
                    _component("technical_structure", 55.0),
                    _component("support_downside_pressure", 55.0),
                ),
            ),
        )

        self.assertEqual(movement.direction, PortfolioHealthMovementDirection.STRONGER)
        self.assertTrue(movement.band_changed)
        self.assertTrue(movement.band_change_confirmed)

    def test_coverage_driven_only_movement_does_not_report_stronger(self) -> None:
        movement = classify_health_movement(
            current=_health_score(
                70.0,
                coverage_pct=100.0,
                components=(
                    _component("technical_structure", 60.0),
                    _component("support_downside_pressure", 60.0),
                    _component("confidence_data_quality", 100.0, category="coverage", coverage_driven=True),
                ),
            ),
            baseline=_health_score(
                60.0,
                coverage_pct=80.0,
                components=(
                    _component("technical_structure", 60.0),
                    _component("support_downside_pressure", 60.0),
                    _component("confidence_data_quality", 50.0, category="coverage", coverage_driven=True),
                ),
            ),
        )

        self.assertEqual(movement.direction, PortfolioHealthMovementDirection.COVERAGE_DRIVEN)
        self.assertTrue(movement.coverage_driven)
        self.assertNotEqual(movement.direction, PortfolioHealthMovementDirection.STRONGER)
        self.assertIn("coverage-driven", " ".join(movement.limitations).lower())

    def test_health_movement_fails_closed_on_schema_mismatch(self) -> None:
        baseline_snapshot = make_pi3_snapshot(snapshot_id=1, snapshot_schema_version=1)
        current_snapshot = make_pi3_snapshot(snapshot_id=2, snapshot_schema_version=2)
        compatibility = validate_pi3_snapshot_compatibility(
            (baseline_snapshot, current_snapshot),
            portfolio_scope_id="scope-main",
        )

        movement = classify_health_movement(
            current=score_portfolio_health(current_snapshot),
            baseline=score_portfolio_health(baseline_snapshot),
            compatibility=compatibility,
        )

        self.assertFalse(movement.movement_available)
        self.assertEqual(movement.direction, PortfolioHealthMovementDirection.UNAVAILABLE)
        self.assertIn("snapshot_schema_version_mismatch", movement.blocking_reasons)

    def test_health_movement_fails_closed_on_health_score_version_mismatch(self) -> None:
        movement = classify_health_movement(
            current=_health_score(70.0, score_version="portfolio_health_score_v2"),
            baseline=_health_score(60.0, score_version=PORTFOLIO_HEALTH_SCORE_VERSION),
        )

        self.assertFalse(movement.movement_available)
        self.assertEqual(movement.direction, PortfolioHealthMovementDirection.UNAVAILABLE)
        self.assertIn("health_score_version_mismatch", movement.blocking_reasons)


def _health_score(
    score: float,
    *,
    score_version: str = PORTFOLIO_HEALTH_SCORE_VERSION,
    coverage_pct: float = 100.0,
    components: tuple[PortfolioHealthComponent, ...] = (),
) -> PortfolioHealthScore:
    if not components:
        components = (
            _component("technical_structure", score),
            _component("support_downside_pressure", score),
        )
    return PortfolioHealthScore(
        snapshot_id=1,
        score_version=score_version,
        final_score=score,
        band=classify_health_band(score),
        components=components,
        coverage_pct=coverage_pct,
        available_field_count=10,
        total_field_count=10,
    )


def _component(
    name: str,
    score: float,
    *,
    weight: float = 10.0,
    category: str = "technical",
    coverage_driven: bool = False,
) -> PortfolioHealthComponent:
    return PortfolioHealthComponent(
        name=name,
        label=name.replace("_", " "),
        score=score,
        weight=weight,
        category=category,
        available=True,
        coverage_driven=coverage_driven,
    )


if __name__ == "__main__":
    unittest.main()
