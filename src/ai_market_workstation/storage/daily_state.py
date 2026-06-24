"""SQLite storage for local Daily State snapshots."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from enum import Enum
from pathlib import Path
from typing import Iterable

from ai_market_workstation.daily_attention import AttentionLane
from ai_market_workstation.daily_state import (
    DailyStateSnapshot,
    DailyStateSymbolSnapshot,
)
from ai_market_workstation.trade_intel import (
    CatalystKind,
    SetupKind,
    SetupStatus,
    VolumeState,
)

DEFAULT_DAILY_STATE_DB = Path("data/daily_state.sqlite")
MIGRATION_PATH = Path(__file__).with_name("migrations") / "003_daily_state.sql"
DAILY_STATE_SCHEMA_VERSION = 1
DAILY_STATE_ENGINE_VERSION = "daily-state-v1"


class DailyStateStorageError(RuntimeError):
    """Raised when local Daily State storage cannot be safely read or written."""


class DailyStateStore:
    def __init__(self, db_path: str | Path = DEFAULT_DAILY_STATE_DB) -> None:
        self.db_path = Path(db_path)

    def initialize_database(self) -> None:
        if not MIGRATION_PATH.exists():
            raise DailyStateStorageError(
                f"Daily State migration is missing: {MIGRATION_PATH}"
            )
        self._ensure_parent_directory()
        try:
            with closing(self._connect()) as connection:
                connection.executescript(MIGRATION_PATH.read_text())
                connection.commit()
        except sqlite3.DatabaseError as exc:
            raise DailyStateStorageError(
                f"Daily State database is unavailable or corrupt: {self.db_path}"
            ) from exc

    def initialize(self) -> None:
        self.initialize_database()

    def insert_snapshot(self, snapshot: DailyStateSnapshot) -> int:
        self._ensure_parent_directory()
        connection = self._connect()
        try:
            connection.execute("BEGIN")
            snapshot_id = self._insert_snapshot_metadata(connection, snapshot)
            self._insert_symbols(connection, snapshot_id, snapshot.symbols)
            connection.commit()
        except (sqlite3.DatabaseError, TypeError, ValueError) as exc:
            connection.rollback()
            raise DailyStateStorageError(
                f"Daily State snapshot insert failed atomically: {self.db_path}"
            ) from exc
        finally:
            connection.close()
        return snapshot_id

    def get_snapshot(self, snapshot_id: int) -> DailyStateSnapshot | None:
        try:
            with closing(self._connect()) as connection:
                return self._get_snapshot_with_connection(connection, snapshot_id)
        except (json.JSONDecodeError, sqlite3.DatabaseError, TypeError, ValueError) as exc:
            raise DailyStateStorageError(
                f"Daily State database is unavailable or corrupt: {self.db_path}"
            ) from exc

    def get_latest_snapshot(self, scope_id: str | None = None) -> DailyStateSnapshot | None:
        try:
            with closing(self._connect()) as connection:
                if scope_id is None:
                    row = connection.execute(
                        """
                        SELECT id
                        FROM daily_state_snapshots
                        ORDER BY captured_at_utc DESC, id DESC
                        LIMIT 1
                        """
                    ).fetchone()
                else:
                    row = connection.execute(
                        """
                        SELECT id
                        FROM daily_state_snapshots
                        WHERE scope_id = ?
                        ORDER BY captured_at_utc DESC, id DESC
                        LIMIT 1
                        """,
                        (scope_id,),
                    ).fetchone()
                if row is None:
                    return None
                return self._get_snapshot_with_connection(connection, int(row["id"]))
        except (json.JSONDecodeError, sqlite3.DatabaseError, TypeError, ValueError) as exc:
            raise DailyStateStorageError(
                f"Daily State database is unavailable or corrupt: {self.db_path}"
            ) from exc

    def get_previous_snapshot(
        self,
        before_snapshot_id: int | None = None,
    ) -> DailyStateSnapshot | None:
        try:
            with closing(self._connect()) as connection:
                before_row = self._before_snapshot_row(connection, before_snapshot_id)
                if before_row is None:
                    return None
                row = connection.execute(
                    """
                    SELECT id
                    FROM daily_state_snapshots
                    WHERE scope_id = ?
                      AND (
                        captured_at_utc < ?
                        OR (captured_at_utc = ? AND id < ?)
                      )
                    ORDER BY captured_at_utc DESC, id DESC
                    LIMIT 1
                    """,
                    (
                        before_row["scope_id"],
                        before_row["captured_at_utc"],
                        before_row["captured_at_utc"],
                        before_row["id"],
                    ),
                ).fetchone()
                if row is None:
                    return None
                return self._get_snapshot_with_connection(connection, int(row["id"]))
        except (json.JSONDecodeError, sqlite3.DatabaseError, TypeError, ValueError) as exc:
            raise DailyStateStorageError(
                f"Daily State database is unavailable or corrupt: {self.db_path}"
            ) from exc

    def get_latest_snapshot_for_market_date(
        self,
        market_date_et: str,
        before_snapshot_id: int | None = None,
    ) -> DailyStateSnapshot | None:
        try:
            with closing(self._connect()) as connection:
                before_row = None
                before_clause = ""
                params: list[object] = [market_date_et]
                if before_snapshot_id is not None:
                    before_row = self._snapshot_row(connection, before_snapshot_id)
                    if before_row is None:
                        return None
                    before_clause = """
                      AND scope_id = ?
                      AND (
                        captured_at_utc < ?
                        OR (captured_at_utc = ? AND id < ?)
                      )
                    """
                    params.extend(
                        [
                            before_row["scope_id"],
                            before_row["captured_at_utc"],
                            before_row["captured_at_utc"],
                            before_row["id"],
                        ]
                    )

                row = connection.execute(
                    f"""
                    SELECT id
                    FROM daily_state_snapshots
                    WHERE market_date_et = ?
                    {before_clause}
                    ORDER BY captured_at_utc DESC, id DESC
                    LIMIT 1
                    """,
                    tuple(params),
                ).fetchone()
                if row is None:
                    return None
                return self._get_snapshot_with_connection(connection, int(row["id"]))
        except (json.JSONDecodeError, sqlite3.DatabaseError, TypeError, ValueError) as exc:
            raise DailyStateStorageError(
                f"Daily State database is unavailable or corrupt: {self.db_path}"
            ) from exc

    def _get_snapshot_with_connection(
        self,
        connection: sqlite3.Connection,
        snapshot_id: int,
    ) -> DailyStateSnapshot | None:
        snapshot_row = self._snapshot_row(connection, snapshot_id)
        if snapshot_row is None:
            return None
        symbol_rows = connection.execute(
            """
            SELECT *
            FROM daily_state_snapshot_symbols
            WHERE snapshot_id = ?
            ORDER BY ordinal, symbol
            """,
            (snapshot_id,),
        ).fetchall()
        return _snapshot_from_rows(snapshot_row, symbol_rows)

    def _before_snapshot_row(
        self,
        connection: sqlite3.Connection,
        before_snapshot_id: int | None,
    ) -> sqlite3.Row | None:
        if before_snapshot_id is not None:
            return self._snapshot_row(connection, before_snapshot_id)
        return connection.execute(
            """
            SELECT *
            FROM daily_state_snapshots
            ORDER BY captured_at_utc DESC, id DESC
            LIMIT 1
            """
        ).fetchone()

    def _snapshot_row(
        self,
        connection: sqlite3.Connection,
        snapshot_id: int,
    ) -> sqlite3.Row | None:
        return connection.execute(
            """
            SELECT *
            FROM daily_state_snapshots
            WHERE id = ?
            """,
            (snapshot_id,),
        ).fetchone()

    def _connect(self) -> sqlite3.Connection:
        connection: sqlite3.Connection | None = None
        try:
            connection = sqlite3.connect(self.db_path)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys=ON")
            quick_check = connection.execute("PRAGMA quick_check").fetchone()
            if quick_check is None or quick_check[0] != "ok":
                connection.close()
                raise DailyStateStorageError(
                    f"Daily State database failed integrity check: {self.db_path}"
                )
        except sqlite3.DatabaseError as exc:
            if connection is not None:
                connection.close()
            raise DailyStateStorageError(
                f"Daily State database is unavailable or corrupt: {self.db_path}"
            ) from exc
        return connection

    def _ensure_parent_directory(self) -> None:
        try:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise DailyStateStorageError(
                f"Daily State database directory is unavailable: {self.db_path.parent}"
            ) from exc

    def _insert_snapshot_metadata(
        self,
        connection: sqlite3.Connection,
        snapshot: DailyStateSnapshot,
    ) -> int:
        cursor = connection.execute(
            """
            INSERT INTO daily_state_snapshots (
                scope_id,
                question,
                scope_symbols_json,
                enabled_watchlists_json,
                captured_at_utc,
                captured_at_israel,
                market_date_et,
                market_session,
                available,
                limitations_json,
                daily_state_schema_version,
                engine_version
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                daily_state_scope_id(
                    snapshot.scope_symbols,
                    snapshot.enabled_watchlists,
                ),
                snapshot.question,
                _json_list(snapshot.scope_symbols),
                _json_list(snapshot.enabled_watchlists),
                snapshot.captured_at_utc,
                snapshot.captured_at_israel,
                snapshot.market_date_et,
                snapshot.market_session,
                1 if snapshot.available else 0,
                _json_list(snapshot.limitations),
                DAILY_STATE_SCHEMA_VERSION,
                DAILY_STATE_ENGINE_VERSION,
            ),
        )
        return int(cursor.lastrowid)

    def _insert_symbols(
        self,
        connection: sqlite3.Connection,
        snapshot_id: int,
        symbols: Iterable[DailyStateSymbolSnapshot],
    ) -> None:
        connection.executemany(
            """
            INSERT INTO daily_state_snapshot_symbols (
                snapshot_id,
                ordinal,
                symbol,
                sources_json,
                attention_lane,
                setup_kind,
                setup_status,
                confidence_score,
                confidence_band,
                confidence_caps_json,
                support_anchor_price,
                support_anchor_quality,
                resistance_anchor_price,
                resistance_anchor_quality,
                invalidation_available,
                volume_state,
                catalyst_kind,
                session_state,
                limitations_json,
                provider_provenance_json,
                captured_at_utc,
                captured_at_israel,
                market_date_et,
                market_session
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                (
                    snapshot_id,
                    ordinal,
                    symbol.symbol,
                    _json_list(symbol.sources),
                    _value(symbol.attention_lane),
                    _value(symbol.setup_kind),
                    _value(symbol.setup_status),
                    symbol.confidence_score,
                    symbol.confidence_band,
                    _json_list(symbol.confidence_caps),
                    symbol.support_anchor_price,
                    symbol.support_anchor_quality,
                    symbol.resistance_anchor_price,
                    symbol.resistance_anchor_quality,
                    1 if symbol.invalidation_available else 0,
                    _value(symbol.volume_state),
                    _value(symbol.catalyst_kind),
                    symbol.session_state,
                    _json_list(symbol.limitations),
                    _json_list(symbol.provider_provenance),
                    symbol.captured_at_utc,
                    symbol.captured_at_israel,
                    symbol.market_date_et,
                    symbol.market_session,
                )
                for ordinal, symbol in enumerate(symbols)
            ),
        )


def daily_state_scope_id(
    scope_symbols: tuple[str, ...],
    enabled_watchlists: tuple[str, ...],
) -> str:
    symbols = ",".join(symbol.strip().upper() for symbol in scope_symbols)
    watchlists = ",".join(enabled_watchlists)
    return f"daily-state:v1:symbols={symbols}:watchlists={watchlists}"


def _snapshot_from_rows(
    snapshot_row: sqlite3.Row,
    symbol_rows: Iterable[sqlite3.Row],
) -> DailyStateSnapshot:
    return DailyStateSnapshot(
        snapshot_id=int(snapshot_row["id"]),
        question=snapshot_row["question"],
        scope_symbols=tuple(json.loads(snapshot_row["scope_symbols_json"] or "[]")),
        enabled_watchlists=tuple(json.loads(snapshot_row["enabled_watchlists_json"] or "[]")),
        captured_at_utc=snapshot_row["captured_at_utc"],
        captured_at_israel=snapshot_row["captured_at_israel"],
        market_date_et=snapshot_row["market_date_et"],
        market_session=snapshot_row["market_session"],
        available=bool(snapshot_row["available"]),
        symbols=tuple(_symbol_from_row(row) for row in symbol_rows),
        limitations=tuple(json.loads(snapshot_row["limitations_json"] or "[]")),
    )


def _symbol_from_row(row: sqlite3.Row) -> DailyStateSymbolSnapshot:
    return DailyStateSymbolSnapshot(
        symbol=row["symbol"],
        sources=tuple(json.loads(row["sources_json"] or "[]")),
        attention_lane=AttentionLane(row["attention_lane"]),
        setup_kind=SetupKind(row["setup_kind"]),
        setup_status=SetupStatus(row["setup_status"]),
        confidence_score=row["confidence_score"],
        confidence_band=row["confidence_band"],
        confidence_caps=tuple(json.loads(row["confidence_caps_json"] or "[]")),
        support_anchor_price=row["support_anchor_price"],
        support_anchor_quality=row["support_anchor_quality"],
        resistance_anchor_price=row["resistance_anchor_price"],
        resistance_anchor_quality=row["resistance_anchor_quality"],
        invalidation_available=bool(row["invalidation_available"]),
        volume_state=VolumeState(row["volume_state"]),
        catalyst_kind=CatalystKind(row["catalyst_kind"]),
        session_state=row["session_state"],
        limitations=tuple(json.loads(row["limitations_json"] or "[]")),
        provider_provenance=tuple(json.loads(row["provider_provenance_json"] or "[]")),
        captured_at_utc=row["captured_at_utc"],
        captured_at_israel=row["captured_at_israel"],
        market_date_et=row["market_date_et"],
        market_session=row["market_session"],
    )


def _value(value: str | Enum) -> str:
    if isinstance(value, Enum):
        return str(value.value)
    return str(value)


def _json_list(values: Iterable[str]) -> str:
    return json.dumps(list(values))


__all__ = [
    "DAILY_STATE_ENGINE_VERSION",
    "DAILY_STATE_SCHEMA_VERSION",
    "DEFAULT_DAILY_STATE_DB",
    "DailyStateStorageError",
    "DailyStateStore",
    "daily_state_scope_id",
]
