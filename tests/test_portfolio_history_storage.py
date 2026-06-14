from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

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
from ai_market_workstation.storage.portfolio_history import (
    PortfolioHistoryStorageError,
    PortfolioHistoryStore,
)


class PortfolioHistoryStorageTests(unittest.TestCase):
    def test_schema_initialization_creates_history_tables(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            store = PortfolioHistoryStore(db_path)
            store.initialize_database()

            with sqlite3.connect(db_path) as connection:
                tables = {
                    row[0]
                    for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type = 'table'"
                    )
                }

        self.assertIn("portfolio_history_snapshots", tables)
        self.assertIn("portfolio_history_snapshot_positions", tables)
        self.assertIn("portfolio_history_snapshot_rankings", tables)

    def test_insert_and_get_snapshot_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = _initialized_store(tmpdir)
            snapshot_id = store.insert_snapshot(_snapshot())

            stored = store.get_snapshot_by_id(snapshot_id)

        self.assertIsNotNone(stored)
        assert stored is not None
        self.assertEqual(stored.snapshot_id, snapshot_id)
        self.assertEqual(stored.scope.portfolio_scope_id, "scope-main")
        self.assertEqual(stored.positions[0].canonical_symbol, "DRAM")
        self.assertEqual(stored.positions[0].market_value, 12500.0)
        self.assertEqual(stored.positions[0].broker_pnl, -250.0)
        self.assertEqual(stored.positions[0].broker_pnl_pct, -1.9)
        self.assertEqual(stored.positions[0].attention_score, 7.5)
        self.assertEqual(stored.positions[0].data_quality_score, 1.0)
        self.assertEqual(stored.rankings[0].ranking_name, PortfolioSnapshotRankName.BIGGEST_DAMAGE)
        self.assertEqual(stored.rankings[0].ranking_method, "pi1_deterministic")
        self.assertEqual(stored.rankings[0].ranking_version, "1")

    def test_failed_insert_rolls_back_partial_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            store = _initialized_store(tmpdir)
            duplicate_rankings = (
                _ranking(PortfolioSnapshotRankName.BIGGEST_DAMAGE, "DRAM", 1),
                _ranking(PortfolioSnapshotRankName.BIGGEST_DAMAGE, "MNTS", 1),
            )

            with self.assertRaises(PortfolioHistoryStorageError):
                store.insert_snapshot(_snapshot(rankings=duplicate_rankings))

            with sqlite3.connect(db_path) as connection:
                snapshot_count = _count(connection, "portfolio_history_snapshots")
                position_count = _count(connection, "portfolio_history_snapshot_positions")
                ranking_count = _count(connection, "portfolio_history_snapshot_rankings")

        self.assertEqual(snapshot_count, 0)
        self.assertEqual(position_count, 0)
        self.assertEqual(ranking_count, 0)

    def test_foreign_key_enforcement_rejects_orphan_position(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            _initialized_store(tmpdir)

            with sqlite3.connect(db_path) as connection:
                connection.execute("PRAGMA foreign_keys=ON")
                with self.assertRaises(sqlite3.IntegrityError):
                    connection.execute(
                        """
                        INSERT INTO portfolio_history_snapshot_positions (
                            snapshot_id,
                            canonical_symbol,
                            provider_symbol,
                            currency,
                            security_type,
                            quantity,
                            pnl_source,
                            health_score_inputs_json,
                            confidence_score,
                            confidence_band,
                            freshness,
                            data_quality_flags_json,
                            limitations_json
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            999,
                            "DRAM",
                            "DRAM",
                            "USD",
                            "STK",
                            10.0,
                            "broker_reported",
                            "{}",
                            70,
                            "medium",
                            Freshness.REALTIME.value,
                            "[]",
                            "[]",
                        ),
                    )

    def test_latest_snapshot_ordering_uses_timestamp_then_id(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = _initialized_store(tmpdir)
            older_id = store.insert_snapshot(_snapshot(captured_at_utc="2026-06-11T14:00:00Z"))
            newer_id = store.insert_snapshot(_snapshot(captured_at_utc="2026-06-12T14:00:00Z"))

            latest = store.get_latest_snapshot()

        self.assertIsNotNone(latest)
        assert latest is not None
        self.assertEqual(older_id + 1, newer_id)
        self.assertEqual(latest.snapshot_id, newer_id)

    def test_list_snapshots_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = _initialized_store(tmpdir)
            first_id = store.insert_snapshot(_snapshot(captured_at_utc="2026-06-11T14:00:00Z"))
            second_id = store.insert_snapshot(_snapshot(captured_at_utc="2026-06-12T14:00:00Z"))

            metadata = store.list_snapshots_metadata()

        self.assertEqual(tuple(item.snapshot_id for item in metadata), (second_id, first_id))
        self.assertIsInstance(metadata[0], PortfolioSnapshotMetadata)
        self.assertEqual(metadata[0].scope.portfolio_scope_id, "scope-main")
        self.assertEqual(metadata[0].position_count, 1)

    def test_corrupt_db_fails_closed_without_recreating(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            original_bytes = b"not a sqlite database"
            db_path.write_bytes(original_bytes)
            store = PortfolioHistoryStore(db_path)

            with self.assertRaises(PortfolioHistoryStorageError):
                store.initialize_database()

            self.assertEqual(db_path.read_bytes(), original_bytes)

    def test_scope_and_version_metadata_are_persisted(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = _initialized_store(tmpdir)
            snapshot_id = store.insert_snapshot(
                _snapshot(
                    scope=PortfolioScope(
                        portfolio_scope_id="scope-alt",
                        account_alias_hash="hash-only",
                        label="Local account alias",
                    ),
                    version=PortfolioSnapshotVersionMetadata(
                        snapshot_schema_version=2,
                        engine_version="engine-2026.06",
                        confidence_model_version="confidence-3",
                        pi_version="pi-2",
                    ),
                )
            )

            stored = store.get_snapshot_by_id(snapshot_id)

        self.assertIsNotNone(stored)
        assert stored is not None
        self.assertEqual(stored.scope.portfolio_scope_id, "scope-alt")
        self.assertEqual(stored.scope.account_alias_hash, "hash-only")
        self.assertEqual(stored.version.snapshot_schema_version, 2)
        self.assertEqual(stored.version.engine_version, "engine-2026.06")
        self.assertEqual(stored.version.confidence_model_version, "confidence-3")
        self.assertEqual(stored.version.pi_version, "pi-2")

    def test_review_snapshot_preserves_review_note(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = _initialized_store(tmpdir)
            snapshot_id = store.insert_snapshot(
                _snapshot(
                    snapshot_kind=SnapshotKind.REVIEW,
                    review_note="manual morning review",
                )
            )

            stored = store.get_snapshot_by_id(snapshot_id)

        self.assertIsNotNone(stored)
        assert stored is not None
        self.assertEqual(stored.snapshot_kind, SnapshotKind.REVIEW)
        self.assertEqual(stored.review_note, "manual morning review")

    def test_schema_does_not_require_broker_account_number(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "portfolio_history.sqlite"
            store = _initialized_store(tmpdir)
            snapshot_id = store.insert_snapshot(
                _snapshot(scope=PortfolioScope(portfolio_scope_id="scope-without-account"))
            )

            with sqlite3.connect(db_path) as connection:
                columns = {
                    row[1]
                    for row in connection.execute(
                        "PRAGMA table_info(portfolio_history_snapshots)"
                    )
                }

        self.assertIsInstance(snapshot_id, int)
        self.assertNotIn("account_id", columns)
        self.assertNotIn("account_number", columns)

    def test_generic_risk_rank_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = _initialized_store(tmpdir)
            generic_rank = PortfolioSnapshotRanking(
                ranking_name="risk_rank_change",  # type: ignore[arg-type]
                ranking_method="generic",
                ranking_version="1",
                canonical_symbol="DRAM",
                rank=1,
                score=1.0,
                label="generic risk rank",
            )

            with self.assertRaises(PortfolioHistoryStorageError):
                store.insert_snapshot(_snapshot(rankings=(generic_rank,)))


def _initialized_store(tmpdir: str) -> PortfolioHistoryStore:
    store = PortfolioHistoryStore(Path(tmpdir) / "portfolio_history.sqlite")
    store.initialize_database()
    return store


def _snapshot(
    *,
    scope: PortfolioScope | None = None,
    snapshot_kind: SnapshotKind = SnapshotKind.CAPTURE,
    review_note: str | None = None,
    captured_at_utc: str = "2026-06-12T14:30:00Z",
    version: PortfolioSnapshotVersionMetadata | None = None,
    rankings: tuple[PortfolioSnapshotRanking, ...] | None = None,
) -> PortfolioSnapshot:
    positions = (_position(),)
    return PortfolioSnapshot(
        snapshot_id=None,
        scope=scope or PortfolioScope(portfolio_scope_id="scope-main"),
        snapshot_kind=snapshot_kind,
        review_note=review_note,
        captured_at_utc=captured_at_utc,
        captured_at_israel="2026-06-12T17:30:00+03:00",
        market_date_et="2026-06-12",
        market_session="regular",
        source="portfolio_analysis",
        positions_provider="mock",
        positions_freshness=Freshness.REALTIME,
        positions_timestamp="2026-06-12T14:29:59Z",
        position_count=len(positions),
        total_market_value=12500.0,
        total_broker_reported_pnl=-250.0,
        total_estimated_pnl=None,
        portfolio_confidence=72,
        confidence_band="medium",
        version=version
        or PortfolioSnapshotVersionMetadata(
            snapshot_schema_version=1,
            engine_version="engine-1",
            confidence_model_version="confidence-1",
            pi_version="pi-2",
        ),
        limitations=("mock snapshot",),
        positions=positions,
        rankings=rankings
        if rankings is not None
        else (_ranking(PortfolioSnapshotRankName.BIGGEST_DAMAGE, "DRAM", 1),),
    )


def _position() -> PortfolioSnapshotPosition:
    return PortfolioSnapshotPosition(
        canonical_symbol="DRAM",
        provider_symbol="DRAM",
        instrument_id=None,
        currency="USD",
        security_type="STK",
        quantity=100.0,
        market_value=12500.0,
        broker_pnl=-250.0,
        broker_pnl_pct=-1.9,
        pnl_source="broker_reported",
        support_distance_pct=2.5,
        support=121.0,
        latest_price=124.0,
        technical_score=58,
        technical_trend="mixed",
        attention_score=7.5,
        data_quality_score=1.0,
        health_score_inputs={"attention": 7.5, "data_quality": 1.0},
        confidence_score=72,
        confidence_band="medium",
        freshness=Freshness.REALTIME,
        data_quality_flags=("broker_pnl",),
        limitations=("mock data",),
    )


def _ranking(
    ranking_name: PortfolioSnapshotRankName,
    symbol: str,
    rank: int,
) -> PortfolioSnapshotRanking:
    return PortfolioSnapshotRanking(
        ranking_name=ranking_name,
        ranking_method="pi1_deterministic",
        ranking_version="1",
        canonical_symbol=symbol,
        rank=rank,
        score=10.0 - rank,
        label=f"{symbol} rank {rank}",
        evidence=("deterministic evidence",),
        limitations=("mock ranking",),
    )


def _count(connection: sqlite3.Connection, table: str) -> int:
    return int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


if __name__ == "__main__":
    unittest.main()
