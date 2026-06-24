from __future__ import annotations

import ast
import inspect
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from ai_market_workstation.daily_attention import AttentionLane
from ai_market_workstation.daily_state import (
    DailyStateSnapshot,
    DailyStateSymbolSnapshot,
)
from ai_market_workstation.storage.daily_state import (
    DAILY_STATE_ENGINE_VERSION,
    DAILY_STATE_SCHEMA_VERSION,
    DailyStateStorageError,
    DailyStateStore,
    daily_state_scope_id,
)
import ai_market_workstation.storage.daily_state as daily_state_storage
from ai_market_workstation.trade_intel import (
    CatalystKind,
    SetupKind,
    SetupStatus,
    VolumeState,
)


class DailyStateStorageTests(unittest.TestCase):
    def test_schema_initialization_creates_daily_state_tables(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "daily_state.sqlite"
            store = DailyStateStore(db_path)
            store.initialize_database()

            with closing(sqlite3.connect(db_path)) as connection:
                tables = {
                    row[0]
                    for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type = 'table'"
                    )
                }

        self.assertIn("daily_state_snapshots", tables)
        self.assertIn("daily_state_snapshot_symbols", tables)

    def test_insert_and_get_snapshot_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = _initialized_store(tmpdir)
            snapshot = _snapshot()
            snapshot_id = store.insert_snapshot(snapshot)

            stored = store.get_snapshot(snapshot_id)

        self.assertIsNotNone(stored)
        assert stored is not None
        self.assertEqual(stored.snapshot_id, snapshot_id)
        self.assertEqual(stored.question, snapshot.question)
        self.assertEqual(stored.scope_symbols, ("RGTI", "QBTS"))
        self.assertEqual(stored.enabled_watchlists, ("focus",))
        self.assertEqual(stored.captured_at_utc, "2026-06-24T13:30:00Z")
        self.assertEqual(stored.captured_at_israel, "2026-06-24T16:30:00+03:00")
        self.assertEqual(stored.market_date_et, "2026-06-24")
        self.assertEqual(stored.market_session, "regular")
        self.assertTrue(stored.available)
        self.assertEqual(stored.limitations, ("snapshot limitation",))
        self.assertEqual(tuple(symbol.symbol for symbol in stored.symbols), ("RGTI", "QBTS"))

    def test_tuple_json_fields_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = _initialized_store(tmpdir)
            snapshot_id = store.insert_snapshot(_snapshot())

            stored = store.get_snapshot(snapshot_id)

        self.assertIsNotNone(stored)
        assert stored is not None
        rgti = stored.symbols[0]
        self.assertEqual(rgti.sources, ("portfolio", "watchlist:focus"))
        self.assertEqual(stored.scope_symbols, ("RGTI", "QBTS"))
        self.assertEqual(stored.enabled_watchlists, ("focus",))

    def test_provider_provenance_confidence_caps_and_limitations_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = _initialized_store(tmpdir)
            snapshot_id = store.insert_snapshot(_snapshot())

            stored = store.get_snapshot(snapshot_id)

        self.assertIsNotNone(stored)
        assert stored is not None
        rgti = stored.symbols[0]
        self.assertEqual(
            rgti.provider_provenance,
            (
                "quote:ibkr:recent_cache",
                "candles:yahoo:historical_only:fallback=ibkr>yahoo",
            ),
        )
        self.assertEqual(
            rgti.confidence_caps,
            ("analysis:stale_price:70", "mv_tic:65:abnormal premarket overlap"),
        )
        self.assertEqual(
            rgti.limitations,
            ("Candles are from a fallback provider.", "Volume data is unreliable."),
        )

    def test_symbol_state_round_trip_preserves_enums_and_optional_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = _initialized_store(tmpdir)
            snapshot_id = store.insert_snapshot(_snapshot())

            stored = store.get_snapshot(snapshot_id)

        self.assertIsNotNone(stored)
        assert stored is not None
        rgti = stored.symbols[0]
        qbts = stored.symbols[1]
        self.assertIs(rgti.attention_lane, AttentionLane.NEAR_CONFIRMATION)
        self.assertIs(rgti.setup_kind, SetupKind.BREAKOUT)
        self.assertIs(rgti.setup_status, SetupStatus.PENDING_CONFIRMATION)
        self.assertEqual(rgti.confidence_score, 64)
        self.assertEqual(rgti.support_anchor_price, 10.25)
        self.assertEqual(rgti.support_anchor_quality, "usable")
        self.assertEqual(rgti.resistance_anchor_price, 12.0)
        self.assertEqual(rgti.resistance_anchor_quality, "strong")
        self.assertTrue(rgti.invalidation_available)
        self.assertIs(rgti.volume_state, VolumeState.ALIGNED)
        self.assertIs(rgti.catalyst_kind, CatalystKind.COMPANY_SPECIFIC)
        self.assertIs(qbts.attention_lane, AttentionLane.DATA_LIMITED)
        self.assertIs(qbts.setup_kind, SetupKind.NONE)
        self.assertIs(qbts.setup_status, SetupStatus.UNAVAILABLE)
        self.assertIsNone(qbts.confidence_score)
        self.assertIsNone(qbts.support_anchor_price)
        self.assertFalse(qbts.invalidation_available)
        self.assertIs(qbts.volume_state, VolumeState.UNAVAILABLE)
        self.assertIs(qbts.catalyst_kind, CatalystKind.UNAVAILABLE)

    def test_symbol_order_is_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = _initialized_store(tmpdir)
            snapshot_id = store.insert_snapshot(
                _snapshot(symbols=(_symbol("QBTS"), _symbol("RGTI")))
            )

            stored = store.get_snapshot(snapshot_id)

        self.assertIsNotNone(stored)
        assert stored is not None
        self.assertEqual(tuple(symbol.symbol for symbol in stored.symbols), ("QBTS", "RGTI"))

    def test_latest_snapshot_lookup(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = _initialized_store(tmpdir)
            older_id = store.insert_snapshot(
                _snapshot(captured_at_utc="2026-06-24T13:30:00Z")
            )
            newer_id = store.insert_snapshot(
                _snapshot(captured_at_utc="2026-06-24T14:30:00Z")
            )

            latest = store.get_latest_snapshot()

        self.assertIsNotNone(latest)
        assert latest is not None
        self.assertEqual(older_id + 1, newer_id)
        self.assertEqual(latest.snapshot_id, newer_id)

    def test_latest_snapshot_lookup_by_scope_id(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = _initialized_store(tmpdir)
            target = _snapshot(scope_symbols=("RGTI", "QBTS"), enabled_watchlists=("focus",))
            other = _snapshot(scope_symbols=("DRAM",), enabled_watchlists=())
            target_id = store.insert_snapshot(target)
            store.insert_snapshot(other)
            scope_id = daily_state_scope_id(target.scope_symbols, target.enabled_watchlists)

            latest = store.get_latest_snapshot(scope_id)

        self.assertIsNotNone(latest)
        assert latest is not None
        self.assertEqual(latest.snapshot_id, target_id)
        self.assertEqual(latest.scope_symbols, ("RGTI", "QBTS"))

    def test_previous_snapshot_lookup(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = _initialized_store(tmpdir)
            first_id = store.insert_snapshot(
                _snapshot(captured_at_utc="2026-06-24T13:30:00Z")
            )
            second_id = store.insert_snapshot(
                _snapshot(captured_at_utc="2026-06-24T14:30:00Z")
            )

            previous = store.get_previous_snapshot(second_id)
            implicit_previous = store.get_previous_snapshot()

        self.assertIsNotNone(previous)
        self.assertIsNotNone(implicit_previous)
        assert previous is not None
        assert implicit_previous is not None
        self.assertEqual(previous.snapshot_id, first_id)
        self.assertEqual(implicit_previous.snapshot_id, first_id)

    def test_market_date_lookup(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = _initialized_store(tmpdir)
            store.insert_snapshot(
                _snapshot(
                    captured_at_utc="2026-06-23T20:00:00Z",
                    market_date_et="2026-06-23",
                )
            )
            first_target_id = store.insert_snapshot(
                _snapshot(
                    captured_at_utc="2026-06-24T13:30:00Z",
                    market_date_et="2026-06-24",
                )
            )
            second_target_id = store.insert_snapshot(
                _snapshot(
                    captured_at_utc="2026-06-24T14:30:00Z",
                    market_date_et="2026-06-24",
                )
            )

            latest_for_date = store.get_latest_snapshot_for_market_date("2026-06-24")
            previous_for_date = store.get_latest_snapshot_for_market_date(
                "2026-06-24",
                before_snapshot_id=second_target_id,
            )

        self.assertIsNotNone(latest_for_date)
        self.assertIsNotNone(previous_for_date)
        assert latest_for_date is not None
        assert previous_for_date is not None
        self.assertEqual(latest_for_date.snapshot_id, second_target_id)
        self.assertEqual(previous_for_date.snapshot_id, first_target_id)

    def test_empty_initialized_db_returns_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = _initialized_store(tmpdir)

            missing = store.get_snapshot(999)
            latest = store.get_latest_snapshot()
            previous = store.get_previous_snapshot()
            by_date = store.get_latest_snapshot_for_market_date("2026-06-24")

        self.assertIsNone(missing)
        self.assertIsNone(latest)
        self.assertIsNone(previous)
        self.assertIsNone(by_date)

    def test_corrupt_db_fails_closed_without_recreating(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "daily_state.sqlite"
            original_bytes = b"not a sqlite database"
            db_path.write_bytes(original_bytes)
            store = DailyStateStore(db_path)

            with self.assertRaises(DailyStateStorageError):
                store.initialize_database()

            self.assertEqual(db_path.read_bytes(), original_bytes)

    def test_incompatible_rows_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "daily_state.sqlite"
            store = _initialized_store(tmpdir)
            snapshot_id = store.insert_snapshot(_snapshot())
            with closing(sqlite3.connect(db_path)) as connection:
                connection.execute(
                    """
                    UPDATE daily_state_snapshot_symbols
                    SET attention_lane = 'not_a_lane'
                    WHERE snapshot_id = ?
                    """,
                    (snapshot_id,),
                )
                connection.commit()

            with self.assertRaises(DailyStateStorageError):
                store.get_snapshot(snapshot_id)

    def test_failed_insert_rolls_back_partial_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "daily_state.sqlite"
            store = _initialized_store(tmpdir)
            duplicate_symbols = (_symbol("RGTI"), _symbol("RGTI"))

            with self.assertRaises(DailyStateStorageError):
                store.insert_snapshot(_snapshot(symbols=duplicate_symbols))

            with closing(sqlite3.connect(db_path)) as connection:
                snapshot_count = _count(connection, "daily_state_snapshots")
                symbol_count = _count(connection, "daily_state_snapshot_symbols")

        self.assertEqual(snapshot_count, 0)
        self.assertEqual(symbol_count, 0)

    def test_schema_version_metadata_is_stored(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "daily_state.sqlite"
            store = _initialized_store(tmpdir)
            snapshot_id = store.insert_snapshot(_snapshot())

            with closing(sqlite3.connect(db_path)) as connection:
                row = connection.execute(
                    """
                    SELECT daily_state_schema_version, engine_version
                    FROM daily_state_snapshots
                    WHERE id = ?
                    """,
                    (snapshot_id,),
                ).fetchone()

        self.assertEqual(row[0], DAILY_STATE_SCHEMA_VERSION)
        self.assertEqual(row[1], DAILY_STATE_ENGINE_VERSION)

    def test_no_provider_or_router_imports(self) -> None:
        tree = ast.parse(inspect.getsource(daily_state_storage))
        imported_modules = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
            and node.module is not None
        }
        imported_names = {
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.Import)
            for alias in node.names
        }

        self.assertNotIn("ai_market_workstation.router", imported_modules)
        self.assertNotIn("ai_market_workstation.providers", imported_modules)
        self.assertFalse(
            any(name.startswith("ai_market_workstation.router") for name in imported_names)
        )
        self.assertFalse(
            any(name.startswith("ai_market_workstation.providers") for name in imported_names)
        )


def _initialized_store(tmpdir: str) -> DailyStateStore:
    store = DailyStateStore(Path(tmpdir) / "daily_state.sqlite")
    store.initialize_database()
    return store


def _snapshot(
    *,
    scope_symbols: tuple[str, ...] = ("RGTI", "QBTS"),
    enabled_watchlists: tuple[str, ...] = ("focus",),
    captured_at_utc: str = "2026-06-24T13:30:00Z",
    market_date_et: str = "2026-06-24",
    symbols: tuple[DailyStateSymbolSnapshot, ...] | None = None,
) -> DailyStateSnapshot:
    if symbols is None:
        symbols = (
            _symbol("RGTI", sources=("portfolio", "watchlist:focus")),
            _symbol(
                "QBTS",
                sources=("watchlist:focus",),
                lane=AttentionLane.DATA_LIMITED,
                setup_kind=SetupKind.NONE,
                setup_status=SetupStatus.UNAVAILABLE,
                confidence_score=None,
                confidence_band="unavailable",
                confidence_caps=(),
                support_anchor_price=None,
                support_anchor_quality=None,
                resistance_anchor_price=None,
                resistance_anchor_quality=None,
                invalidation_available=False,
                volume_state=VolumeState.UNAVAILABLE,
                catalyst_kind=CatalystKind.UNAVAILABLE,
                limitations=("Daily Attention did not expose structured symbol state.",),
                provider_provenance=(),
            ),
        )
    return DailyStateSnapshot(
        snapshot_id=None,
        question="What deserves my attention today?",
        scope_symbols=scope_symbols,
        enabled_watchlists=enabled_watchlists,
        captured_at_utc=captured_at_utc,
        captured_at_israel="2026-06-24T16:30:00+03:00",
        market_date_et=market_date_et,
        market_session="regular",
        available=True,
        symbols=symbols,
        limitations=("snapshot limitation",),
    )


def _symbol(
    symbol: str,
    *,
    sources: tuple[str, ...] = ("watchlist:focus",),
    lane: AttentionLane = AttentionLane.NEAR_CONFIRMATION,
    setup_kind: SetupKind = SetupKind.BREAKOUT,
    setup_status: SetupStatus = SetupStatus.PENDING_CONFIRMATION,
    confidence_score: int | None = 64,
    confidence_band: str = "Medium confidence",
    confidence_caps: tuple[str, ...] = (
        "analysis:stale_price:70",
        "mv_tic:65:abnormal premarket overlap",
    ),
    support_anchor_price: float | None = 10.25,
    support_anchor_quality: str | None = "usable",
    resistance_anchor_price: float | None = 12.0,
    resistance_anchor_quality: str | None = "strong",
    invalidation_available: bool = True,
    volume_state: VolumeState = VolumeState.ALIGNED,
    catalyst_kind: CatalystKind = CatalystKind.COMPANY_SPECIFIC,
    limitations: tuple[str, ...] = (
        "Candles are from a fallback provider.",
        "Volume data is unreliable.",
    ),
    provider_provenance: tuple[str, ...] = (
        "quote:ibkr:recent_cache",
        "candles:yahoo:historical_only:fallback=ibkr>yahoo",
    ),
) -> DailyStateSymbolSnapshot:
    return DailyStateSymbolSnapshot(
        symbol=symbol,
        sources=sources,
        attention_lane=lane,
        setup_kind=setup_kind,
        setup_status=setup_status,
        confidence_score=confidence_score,
        confidence_band=confidence_band,
        confidence_caps=confidence_caps,
        support_anchor_price=support_anchor_price,
        support_anchor_quality=support_anchor_quality,
        resistance_anchor_price=resistance_anchor_price,
        resistance_anchor_quality=resistance_anchor_quality,
        invalidation_available=invalidation_available,
        volume_state=volume_state,
        catalyst_kind=catalyst_kind,
        session_state="regular",
        limitations=limitations,
        provider_provenance=provider_provenance,
        captured_at_utc="2026-06-24T13:30:00Z",
        captured_at_israel="2026-06-24T16:30:00+03:00",
        market_date_et="2026-06-24",
        market_session="regular",
    )


def _count(connection: sqlite3.Connection, table: str) -> int:
    return int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


if __name__ == "__main__":
    unittest.main()
