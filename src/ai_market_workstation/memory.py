"""Market memory and outcome tracking v1."""

from __future__ import annotations

from dataclasses import dataclass

from ai_market_workstation.models import (
    MemoryObservation,
    MemorySummary,
    NarrativeSummary,
    OutcomeObservation,
    TaxonomyProfile,
)


@dataclass
class MarketMemoryStore:
    observations: list[MemoryObservation]
    outcomes: list[OutcomeObservation]

    def retrieve(
        self,
        symbol: str,
        taxonomy: TaxonomyProfile,
        narratives: NarrativeSummary,
    ) -> MemorySummary:
        upper = symbol.upper()
        tags = set(taxonomy.narrative_tags)
        tags.update(signal.tag for signal in narratives.signals)

        observations = tuple(
            item
            for item in self.observations
            if item.symbol_or_group.upper() == upper
            or item.symbol_or_group == taxonomy.key
            or (item.symbol_or_group == "global" and bool(tags.intersection(item.narrative_tags)))
        )[:3]
        outcomes = tuple(item for item in self.outcomes if item.symbol.upper() == upper)[:2]
        patterns = tuple(_recurring_pattern(item) for item in observations if item.outcome_status)[:2]
        impact = _confidence_impact(observations, outcomes)
        explanation = _explanation(observations, outcomes)
        return MemorySummary(
            observations=observations,
            outcomes=outcomes,
            recurring_patterns=patterns,
            confidence_impact=impact,
            explanation=explanation,
        )

    def record_analysis_memory(self, observation: MemoryObservation) -> None:
        self.observations.insert(0, observation)

    def record_outcome(self, outcome: OutcomeObservation) -> None:
        self.outcomes.insert(0, outcome)


def build_default_memory_store() -> MarketMemoryStore:
    return MarketMemoryStore(
        observations=[
            MemoryObservation(
                symbol_or_group="bitcoin_infrastructure",
                memory_type="recurring_behavior",
                summary=(
                    "Bitcoin infrastructure names have recently needed BTC/ETF momentum and volume confirmation "
                    "to sustain intraday strength."
                ),
                narrative_tags=("bitcoin_linked_momentum", "ai_infrastructure_rotation"),
                confidence_at_time=58,
                outcome_status="mixed",
                created_at="2026-05-10T14:30:00Z",
            ),
            MemoryObservation(
                symbol_or_group="ai_compute_semiconductors",
                memory_type="previous_analysis",
                summary=(
                    "Prior semiconductor weakness reads were more reliable when sector ETFs and major peers "
                    "confirmed the same direction."
                ),
                narrative_tags=("semiconductor_weakness", "ai_infrastructure_rotation"),
                confidence_at_time=61,
                outcome_status="confirmed",
                created_at="2026-05-09T14:30:00Z",
            ),
            MemoryObservation(
                symbol_or_group="memory_semiconductors",
                memory_type="pattern_observation",
                summary=(
                    "Memory recovery setups worked better when company news matched DRAM/NAND pricing strength "
                    "and the broader chip tape was not weakening."
                ),
                narrative_tags=("memory_recovery_cycle", "semiconductor_weakness"),
                confidence_at_time=64,
                outcome_status="mixed",
                created_at="2026-05-08T14:30:00Z",
            ),
            MemoryObservation(
                symbol_or_group="consumer_payments",
                memory_type="previous_analysis",
                summary=(
                    "Payments names recently needed company-specific checkout or transaction-volume catalysts; "
                    "generic market headlines did not explain durable moves."
                ),
                narrative_tags=("consumer_spending", "risk_off_rotation"),
                confidence_at_time=57,
                outcome_status="confirmed",
                created_at="2026-05-07T14:30:00Z",
            ),
        ],
        outcomes=[
            OutcomeObservation(
                symbol="IREN",
                horizon="next_session",
                observed_move=-2.4,
                outcome_label="warning_partly_confirmed",
                notes="A prior strong open faded when peer momentum cooled and volume confirmation weakened.",
                evaluated_at="2026-05-11T20:00:00Z",
            ),
            OutcomeObservation(
                symbol="INTC",
                horizon="next_session",
                observed_move=-1.7,
                outcome_label="caution_confirmed",
                notes="A prior semiconductor-weakness read held because sector ETFs and peers stayed weak.",
                evaluated_at="2026-05-10T20:00:00Z",
            ),
            OutcomeObservation(
                symbol="PYPL",
                horizon="two_sessions",
                observed_move=1.1,
                outcome_label="base_case_confirmed",
                notes="A prior setup improved only after company-specific guidance headlines appeared.",
                evaluated_at="2026-05-09T20:00:00Z",
            ),
        ],
    )


def _confidence_impact(
    observations: tuple[MemoryObservation, ...],
    outcomes: tuple[OutcomeObservation, ...],
) -> int:
    if not observations and not outcomes:
        return 0
    labels = {item.outcome_label for item in outcomes}
    statuses = {item.outcome_status for item in observations if item.outcome_status}
    if "mixed" in statuses or any("partly" in label for label in labels):
        return -2
    if "confirmed" in statuses or any("confirmed" in label for label in labels):
        return 1
    return 0


def _explanation(
    observations: tuple[MemoryObservation, ...],
    outcomes: tuple[OutcomeObservation, ...],
) -> str:
    if not observations and not outcomes:
        return "No relevant market memory was found for this symbol or taxonomy group."
    return "Historical context is available and should be used for explainability, not as a prediction."


def _recurring_pattern(observation: MemoryObservation) -> str:
    return f"{observation.memory_type}: {observation.summary} Outcome history: {observation.outcome_status}."
