"""SQLite-backed market memory repository."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from ai_market_workstation.memory import MarketMemoryStore
from ai_market_workstation.models import MemoryObservation, OutcomeObservation


class SqliteMarketMemoryStore(MarketMemoryStore):
    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self._connection = sqlite3.connect(self.db_path)
        super().__init__(
            observations=list(self._load_observations()),
            outcomes=list(self._load_outcomes()),
        )

    def close(self) -> None:
        self._connection.close()

    def record_analysis_memory(self, observation: MemoryObservation) -> None:
        super().record_analysis_memory(observation)
        self._connection.execute(
            """
            INSERT INTO market_memory_entries (
                symbol_or_group,
                memory_type,
                summary,
                narrative_tags,
                confidence_at_time,
                outcome_status,
                evidence_refs,
                created_at,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                observation.symbol_or_group,
                observation.memory_type,
                observation.summary,
                json.dumps(list(observation.narrative_tags)),
                observation.confidence_at_time,
                observation.outcome_status,
                "[]",
                observation.created_at,
                observation.created_at,
            ),
        )
        self._connection.commit()

    def record_outcome(self, outcome: OutcomeObservation) -> None:
        super().record_outcome(outcome)
        self._connection.execute(
            """
            INSERT INTO analysis_outcomes (
                analysis_id,
                symbol,
                horizon,
                observed_move,
                outcome_label,
                notes,
                evaluated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                None,
                outcome.symbol,
                outcome.horizon,
                outcome.observed_move,
                outcome.outcome_label,
                outcome.notes,
                outcome.evaluated_at,
            ),
        )
        self._connection.commit()

    def _load_observations(self) -> tuple[MemoryObservation, ...]:
        try:
            rows = self._connection.execute(
                """
                SELECT symbol_or_group, memory_type, summary, narrative_tags,
                       confidence_at_time, outcome_status, created_at
                FROM market_memory_entries
                ORDER BY updated_at DESC, id DESC
                """
            ).fetchall()
        except sqlite3.OperationalError:
            return ()
        return tuple(
            MemoryObservation(
                symbol_or_group=row[0],
                memory_type=row[1],
                summary=row[2],
                narrative_tags=tuple(json.loads(row[3] or "[]")),
                confidence_at_time=row[4],
                outcome_status=row[5],
                created_at=row[6],
            )
            for row in rows
        )

    def _load_outcomes(self) -> tuple[OutcomeObservation, ...]:
        try:
            rows = self._connection.execute(
                """
                SELECT symbol, horizon, observed_move, outcome_label, notes, evaluated_at
                FROM analysis_outcomes
                ORDER BY evaluated_at DESC, id DESC
                """
            ).fetchall()
        except sqlite3.OperationalError:
            return ()
        return tuple(
            OutcomeObservation(
                symbol=row[0],
                horizon=row[1],
                observed_move=row[2],
                outcome_label=row[3],
                notes=row[4] or "",
                evaluated_at=row[5],
            )
            for row in rows
        )
