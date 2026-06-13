from __future__ import annotations

import sqlite3
import unittest
from pathlib import Path


class SchemaTests(unittest.TestCase):
    def test_initial_schema_applies_to_empty_database(self) -> None:
        root = Path(__file__).resolve().parents[1]
        migration = root / "src" / "ai_market_workstation" / "storage" / "migrations" / "001_initial_schema.sql"
        sql = migration.read_text()
        with sqlite3.connect(":memory:") as conn:
            conn.executescript(sql)
            tables = {
                row[0]
                for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
        self.assertIn("quotes", tables)
        self.assertIn("analysis_provenance", tables)
        self.assertIn("market_memory_entries", tables)
        self.assertIn("pattern_observations", tables)


if __name__ == "__main__":
    unittest.main()
