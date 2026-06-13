from __future__ import annotations

import contextlib
import io
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_market_workstation.cli import main  # noqa: E402


class CliIbkrTests(unittest.TestCase):
    def test_ibkr_health_command_degrades_without_live_dependency(self) -> None:
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            exit_code = main(["ibkr", "health", "--timeout", "0.01"])
        output = buffer.getvalue()
        self.assertEqual(exit_code, 0)
        self.assertIn("IBKR health", output)
        self.assertIn("Status:", output)


if __name__ == "__main__":
    unittest.main()
