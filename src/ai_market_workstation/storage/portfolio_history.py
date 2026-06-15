"""SQLite storage foundation for PI-2 portfolio history."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from enum import Enum
from pathlib import Path
from typing import Iterable

from ai_market_workstation.models import (
    Freshness,
    PortfolioScope,
    PortfolioSnapshot,
    PortfolioSnapshotMetadata,
    PortfolioSnapshotPosition,
    PortfolioSnapshotRanking,
    PortfolioSnapshotRankName,
    PortfolioSnapshotVersionMetadata,
    SnapshotKind,
)


DEFAULT_PORTFOLIO_HISTORY_DB = Path("data/portfolio_history.sqlite")
MIGRATION_PATH = Path(__file__).with_name("migrations") / "002_portfolio_history.sql"


class PortfolioHistoryStorageError(RuntimeError):
    """Raised when local portfolio history cannot be safely read or written."""


class PortfolioHistoryStore:
    def __init__(self, db_path: str | Path = DEFAULT_PORTFOLIO_HISTORY_DB) -> None:
        self.db_path = Path(db_path)

    def initialize_database(self) -> None:
        if not MIGRATION_PATH.exists():
            raise PortfolioHistoryStorageError(f"Portfolio history migration is missing: {MIGRATION_PATH}")
        self._ensure_parent_directory()
        try:
            with closing(self._connect()) as connection:
                connection.executescript(MIGRATION_PATH.read_text())
                connection.commit()
        except sqlite3.DatabaseError as exc:
            raise PortfolioHistoryStorageError(
                f"Portfolio history database is unavailable or corrupt: {self.db_path}"
            ) from exc

    def initialize(self) -> None:
        self.initialize_database()

    def insert_snapshot(self, snapshot: PortfolioSnapshot) -> int:
        self._ensure_parent_directory()
        connection = self._connect()
        try:
            connection.execute("BEGIN")
            snapshot_id = self._insert_snapshot_metadata(connection, snapshot)
            self._insert_positions(connection, snapshot_id, snapshot.positions)
            self._insert_rankings(connection, snapshot_id, snapshot.rankings)
            connection.commit()
        except sqlite3.DatabaseError as exc:
            connection.rollback()
            raise PortfolioHistoryStorageError(
                f"Portfolio history snapshot insert failed atomically: {self.db_path}"
            ) from exc
        finally:
            connection.close()
        return snapshot_id

    def get_latest_snapshot(self, portfolio_scope_id: str | None = None) -> PortfolioSnapshot | None:
        try:
            with closing(self._connect()) as connection:
                if portfolio_scope_id is None:
                    row = connection.execute(
                        """
                        SELECT id
                        FROM portfolio_history_snapshots
                        ORDER BY captured_at_utc DESC, id DESC
                        LIMIT 1
                        """
                    ).fetchone()
                else:
                    row = connection.execute(
                        """
                        SELECT id
                        FROM portfolio_history_snapshots
                        WHERE portfolio_scope_id = ?
                        ORDER BY captured_at_utc DESC, id DESC
                        LIMIT 1
                        """,
                        (portfolio_scope_id,),
                    ).fetchone()
        except sqlite3.DatabaseError as exc:
            raise PortfolioHistoryStorageError(
                f"Portfolio history database is unavailable or corrupt: {self.db_path}"
            ) from exc
        return None if row is None else self.get_snapshot_by_id(int(row["id"]))

    def get_previous_snapshot(self, current: PortfolioSnapshot) -> PortfolioSnapshot | None:
        if current.snapshot_id is None:
            return None
        try:
            with closing(self._connect()) as connection:
                row = connection.execute(
                    """
                    SELECT id
                    FROM portfolio_history_snapshots
                    WHERE portfolio_scope_id = ?
                      AND (
                        captured_at_utc < ?
                        OR (captured_at_utc = ? AND id < ?)
                      )
                    ORDER BY captured_at_utc DESC, id DESC
                    LIMIT 1
                    """,
                    (
                        current.scope.portfolio_scope_id,
                        current.captured_at_utc,
                        current.captured_at_utc,
                        current.snapshot_id,
                    ),
                ).fetchone()
        except sqlite3.DatabaseError as exc:
            raise PortfolioHistoryStorageError(
                f"Portfolio history database is unavailable or corrupt: {self.db_path}"
            ) from exc
        return None if row is None else self.get_snapshot_by_id(int(row["id"]))

    def get_latest_snapshot_for_market_date(
        self,
        portfolio_scope_id: str,
        market_date_et: str,
        *,
        before_snapshot: PortfolioSnapshot | None = None,
    ) -> PortfolioSnapshot | None:
        before_clause = ""
        params: list[object] = [portfolio_scope_id, market_date_et]
        if before_snapshot and before_snapshot.snapshot_id is not None:
            before_clause = """
              AND (
                captured_at_utc < ?
                OR (captured_at_utc = ? AND id < ?)
              )
            """
            params.extend(
                [
                    before_snapshot.captured_at_utc,
                    before_snapshot.captured_at_utc,
                    before_snapshot.snapshot_id,
                ]
            )
        try:
            with closing(self._connect()) as connection:
                row = connection.execute(
                    f"""
                    SELECT id
                    FROM portfolio_history_snapshots
                    WHERE portfolio_scope_id = ?
                      AND market_date_et = ?
                    {before_clause}
                    ORDER BY captured_at_utc DESC, id DESC
                    LIMIT 1
                    """,
                    tuple(params),
                ).fetchone()
        except sqlite3.DatabaseError as exc:
            raise PortfolioHistoryStorageError(
                f"Portfolio history database is unavailable or corrupt: {self.db_path}"
            ) from exc
        return None if row is None else self.get_snapshot_by_id(int(row["id"]))

    def get_latest_review_snapshot(
        self,
        portfolio_scope_id: str,
        *,
        before_snapshot: PortfolioSnapshot | None = None,
    ) -> PortfolioSnapshot | None:
        before_clause = ""
        params: list[object] = [portfolio_scope_id, SnapshotKind.REVIEW.value]
        if before_snapshot and before_snapshot.snapshot_id is not None:
            before_clause = """
              AND (
                captured_at_utc < ?
                OR (captured_at_utc = ? AND id < ?)
              )
            """
            params.extend(
                [
                    before_snapshot.captured_at_utc,
                    before_snapshot.captured_at_utc,
                    before_snapshot.snapshot_id,
                ]
            )
        try:
            with closing(self._connect()) as connection:
                row = connection.execute(
                    f"""
                    SELECT id
                    FROM portfolio_history_snapshots
                    WHERE portfolio_scope_id = ?
                      AND snapshot_kind = ?
                    {before_clause}
                    ORDER BY captured_at_utc DESC, id DESC
                    LIMIT 1
                    """,
                    tuple(params),
                ).fetchone()
        except sqlite3.DatabaseError as exc:
            raise PortfolioHistoryStorageError(
                f"Portfolio history database is unavailable or corrupt: {self.db_path}"
            ) from exc
        return None if row is None else self.get_snapshot_by_id(int(row["id"]))

    def list_snapshots_metadata(
        self,
        portfolio_scope_id: str | None = None,
    ) -> tuple[PortfolioSnapshotMetadata, ...]:
        try:
            with closing(self._connect()) as connection:
                if portfolio_scope_id is None:
                    rows = connection.execute(
                        """
                        SELECT *
                        FROM portfolio_history_snapshots
                        ORDER BY captured_at_utc DESC, id DESC
                        """
                    ).fetchall()
                else:
                    rows = connection.execute(
                        """
                        SELECT *
                        FROM portfolio_history_snapshots
                        WHERE portfolio_scope_id = ?
                        ORDER BY captured_at_utc DESC, id DESC
                        """,
                        (portfolio_scope_id,),
                    ).fetchall()
        except sqlite3.DatabaseError as exc:
            raise PortfolioHistoryStorageError(
                f"Portfolio history database is unavailable or corrupt: {self.db_path}"
            ) from exc
        return tuple(_metadata_from_row(row) for row in rows)

    def get_snapshot_by_id(self, snapshot_id: int) -> PortfolioSnapshot | None:
        try:
            with closing(self._connect()) as connection:
                snapshot_row = connection.execute(
                    """
                    SELECT *
                    FROM portfolio_history_snapshots
                    WHERE id = ?
                    """,
                    (snapshot_id,),
                ).fetchone()
                if snapshot_row is None:
                    return None
                position_rows = connection.execute(
                    """
                    SELECT *
                    FROM portfolio_history_snapshot_positions
                    WHERE snapshot_id = ?
                    ORDER BY canonical_symbol
                    """,
                    (snapshot_id,),
                ).fetchall()
                ranking_rows = connection.execute(
                    """
                    SELECT *
                    FROM portfolio_history_snapshot_rankings
                    WHERE snapshot_id = ?
                    ORDER BY ranking_name, rank
                    """,
                    (snapshot_id,),
                ).fetchall()
        except sqlite3.DatabaseError as exc:
            raise PortfolioHistoryStorageError(
                f"Portfolio history database is unavailable or corrupt: {self.db_path}"
            ) from exc
        return _snapshot_from_rows(snapshot_row, position_rows, ranking_rows)

    def _connect(self) -> sqlite3.Connection:
        connection: sqlite3.Connection | None = None
        try:
            connection = sqlite3.connect(self.db_path)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys=ON")
            quick_check = connection.execute("PRAGMA quick_check").fetchone()
            if quick_check is None or quick_check[0] != "ok":
                connection.close()
                raise PortfolioHistoryStorageError(
                    f"Portfolio history database failed integrity check: {self.db_path}"
                )
        except sqlite3.DatabaseError as exc:
            if connection is not None:
                connection.close()
            raise PortfolioHistoryStorageError(
                f"Portfolio history database is unavailable or corrupt: {self.db_path}"
            ) from exc
        return connection

    def _ensure_parent_directory(self) -> None:
        try:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise PortfolioHistoryStorageError(
                f"Portfolio history database directory is unavailable: {self.db_path.parent}"
            ) from exc

    def _insert_snapshot_metadata(
        self,
        connection: sqlite3.Connection,
        snapshot: PortfolioSnapshot,
    ) -> int:
        cursor = connection.execute(
            """
            INSERT INTO portfolio_history_snapshots (
                portfolio_scope_id,
                account_alias_hash,
                scope_label,
                snapshot_kind,
                review_note,
                captured_at_utc,
                captured_at_israel,
                market_date_et,
                market_session,
                source,
                positions_provider,
                positions_freshness,
                positions_timestamp,
                position_count,
                total_market_value,
                total_broker_reported_pnl,
                total_estimated_pnl,
                portfolio_confidence,
                confidence_band,
                limitations_json,
                snapshot_schema_version,
                engine_version,
                confidence_model_version,
                pi_version
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                snapshot.scope.portfolio_scope_id,
                snapshot.scope.account_alias_hash,
                snapshot.scope.label,
                _value(snapshot.snapshot_kind),
                snapshot.review_note,
                snapshot.captured_at_utc,
                snapshot.captured_at_israel,
                snapshot.market_date_et,
                snapshot.market_session,
                snapshot.source,
                snapshot.positions_provider,
                _value(snapshot.positions_freshness),
                snapshot.positions_timestamp,
                snapshot.position_count,
                snapshot.total_market_value,
                snapshot.total_broker_reported_pnl,
                snapshot.total_estimated_pnl,
                snapshot.portfolio_confidence,
                snapshot.confidence_band,
                _json_list(snapshot.limitations),
                snapshot.version.snapshot_schema_version,
                snapshot.version.engine_version,
                snapshot.version.confidence_model_version,
                snapshot.version.pi_version,
            ),
        )
        return int(cursor.lastrowid)

    def _insert_positions(
        self,
        connection: sqlite3.Connection,
        snapshot_id: int,
        positions: Iterable[PortfolioSnapshotPosition],
    ) -> None:
        connection.executemany(
            """
            INSERT INTO portfolio_history_snapshot_positions (
                snapshot_id,
                canonical_symbol,
                provider_symbol,
                instrument_id,
                currency,
                security_type,
                quantity,
                market_value,
                broker_pnl,
                broker_pnl_pct,
                pnl_source,
                support_distance_pct,
                support,
                latest_price,
                technical_score,
                technical_trend,
                attention_score,
                data_quality_score,
                health_score_inputs_json,
                confidence_score,
                confidence_band,
                freshness,
                data_quality_flags_json,
                limitations_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                (
                    snapshot_id,
                    position.canonical_symbol,
                    position.provider_symbol,
                    position.instrument_id,
                    position.currency,
                    position.security_type,
                    position.quantity,
                    position.market_value,
                    position.broker_pnl,
                    position.broker_pnl_pct,
                    position.pnl_source,
                    position.support_distance_pct,
                    position.support,
                    position.latest_price,
                    position.technical_score,
                    position.technical_trend,
                    position.attention_score,
                    position.data_quality_score,
                    json.dumps(position.health_score_inputs, sort_keys=True),
                    position.confidence_score,
                    position.confidence_band,
                    _value(position.freshness),
                    _json_list(position.data_quality_flags),
                    _json_list(position.limitations),
                )
                for position in positions
            ),
        )

    def _insert_rankings(
        self,
        connection: sqlite3.Connection,
        snapshot_id: int,
        rankings: Iterable[PortfolioSnapshotRanking],
    ) -> None:
        connection.executemany(
            """
            INSERT INTO portfolio_history_snapshot_rankings (
                snapshot_id,
                ranking_name,
                ranking_method,
                ranking_version,
                canonical_symbol,
                rank,
                score,
                label,
                evidence_json,
                limitations_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                (
                    snapshot_id,
                    _value(ranking.ranking_name),
                    ranking.ranking_method,
                    ranking.ranking_version,
                    ranking.canonical_symbol,
                    ranking.rank,
                    ranking.score,
                    ranking.label,
                    _json_list(ranking.evidence),
                    _json_list(ranking.limitations),
                )
                for ranking in rankings
            ),
        )


def _snapshot_from_rows(
    snapshot_row: sqlite3.Row,
    position_rows: Iterable[sqlite3.Row],
    ranking_rows: Iterable[sqlite3.Row],
) -> PortfolioSnapshot:
    metadata = _metadata_from_row(snapshot_row)
    return PortfolioSnapshot(
        snapshot_id=metadata.snapshot_id,
        scope=metadata.scope,
        snapshot_kind=metadata.snapshot_kind,
        review_note=metadata.review_note,
        captured_at_utc=metadata.captured_at_utc,
        captured_at_israel=metadata.captured_at_israel,
        market_date_et=metadata.market_date_et,
        market_session=metadata.market_session,
        source=snapshot_row["source"],
        positions_provider=snapshot_row["positions_provider"],
        positions_freshness=Freshness(snapshot_row["positions_freshness"]),
        positions_timestamp=snapshot_row["positions_timestamp"],
        position_count=metadata.position_count,
        total_market_value=snapshot_row["total_market_value"],
        total_broker_reported_pnl=snapshot_row["total_broker_reported_pnl"],
        total_estimated_pnl=snapshot_row["total_estimated_pnl"],
        portfolio_confidence=metadata.portfolio_confidence,
        confidence_band=metadata.confidence_band,
        version=metadata.version,
        limitations=metadata.limitations,
        positions=tuple(_position_from_row(row) for row in position_rows),
        rankings=tuple(_ranking_from_row(row) for row in ranking_rows),
    )


def _metadata_from_row(row: sqlite3.Row) -> PortfolioSnapshotMetadata:
    return PortfolioSnapshotMetadata(
        snapshot_id=int(row["id"]),
        scope=PortfolioScope(
            portfolio_scope_id=row["portfolio_scope_id"],
            account_alias_hash=row["account_alias_hash"],
            label=row["scope_label"],
        ),
        snapshot_kind=SnapshotKind(row["snapshot_kind"]),
        review_note=row["review_note"],
        captured_at_utc=row["captured_at_utc"],
        captured_at_israel=row["captured_at_israel"],
        market_date_et=row["market_date_et"],
        market_session=row["market_session"],
        position_count=int(row["position_count"]),
        portfolio_confidence=int(row["portfolio_confidence"]),
        confidence_band=row["confidence_band"],
        version=PortfolioSnapshotVersionMetadata(
            snapshot_schema_version=int(row["snapshot_schema_version"]),
            engine_version=row["engine_version"],
            confidence_model_version=row["confidence_model_version"],
            pi_version=row["pi_version"],
        ),
        limitations=tuple(json.loads(row["limitations_json"] or "[]")),
    )


def _position_from_row(row: sqlite3.Row) -> PortfolioSnapshotPosition:
    return PortfolioSnapshotPosition(
        canonical_symbol=row["canonical_symbol"],
        provider_symbol=row["provider_symbol"],
        instrument_id=row["instrument_id"],
        currency=row["currency"],
        security_type=row["security_type"],
        quantity=row["quantity"],
        market_value=row["market_value"],
        broker_pnl=row["broker_pnl"],
        broker_pnl_pct=row["broker_pnl_pct"],
        pnl_source=row["pnl_source"],
        support_distance_pct=row["support_distance_pct"],
        support=row["support"],
        latest_price=row["latest_price"],
        technical_score=row["technical_score"],
        technical_trend=row["technical_trend"],
        attention_score=row["attention_score"],
        data_quality_score=row["data_quality_score"],
        health_score_inputs=dict(json.loads(row["health_score_inputs_json"] or "{}")),
        confidence_score=int(row["confidence_score"]),
        confidence_band=row["confidence_band"],
        freshness=Freshness(row["freshness"]),
        data_quality_flags=tuple(json.loads(row["data_quality_flags_json"] or "[]")),
        limitations=tuple(json.loads(row["limitations_json"] or "[]")),
    )


def _ranking_from_row(row: sqlite3.Row) -> PortfolioSnapshotRanking:
    return PortfolioSnapshotRanking(
        ranking_name=PortfolioSnapshotRankName(row["ranking_name"]),
        ranking_method=row["ranking_method"],
        ranking_version=row["ranking_version"],
        canonical_symbol=row["canonical_symbol"],
        rank=int(row["rank"]),
        score=row["score"],
        label=row["label"],
        evidence=tuple(json.loads(row["evidence_json"] or "[]")),
        limitations=tuple(json.loads(row["limitations_json"] or "[]")),
    )


def _value(value: str | Enum) -> str:
    if isinstance(value, Enum):
        return str(value.value)
    return str(value)


def _json_list(values: Iterable[str]) -> str:
    return json.dumps(list(values))
