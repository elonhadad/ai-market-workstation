from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path("scripts/sync-codex-skill")
TARGET = Path(".agents") / "skills" / "market-workstation" / "SKILL.md"


class SyncCodexSkillTests(unittest.TestCase):
    def test_check_fails_when_source_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            result = self._run(
                tmp_path,
                tmp_path / "missing.md",
                "--check",
            )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("source skill template is missing", result.stderr)

    def test_sync_copies_skill_and_check_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            source = tmp_path / "source" / "SKILL.md"
            source.parent.mkdir()
            source.write_text("skill body\n")

            missing = self._run(tmp_path, source, "--check")
            self.assertEqual(missing.returncode, 1)
            self.assertIn("installed skill is missing", missing.stdout)

            synced = self._run(tmp_path, source)
            self.assertEqual(synced.returncode, 0)
            self.assertIn("Skill sync OK", synced.stdout)
            self.assertIn("restart Codex", synced.stdout)
            self.assertEqual((tmp_path / TARGET).read_text(), "skill body\n")

            checked = self._run(tmp_path, source, "--check")
            self.assertEqual(checked.returncode, 0)
            self.assertIn("Skill check OK", checked.stdout)

    def test_check_fails_when_installed_skill_differs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            source = tmp_path / "source" / "SKILL.md"
            source.parent.mkdir()
            source.write_text("repo skill\n")

            self.assertEqual(self._run(tmp_path, source).returncode, 0)
            (tmp_path / TARGET).write_text("stale skill\n")

            result = self._run(tmp_path, source, "--check")

        self.assertEqual(result.returncode, 1)
        self.assertIn("differs from the repo template", result.stdout)

    def _run(self, home: Path, source: Path, *args: str) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env["MARKET_WORKSTATION_SKILL_HOME"] = str(home)
        env["MARKET_WORKSTATION_SKILL_SOURCE"] = str(source)
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            text=True,
            capture_output=True,
            check=False,
            env=env,
        )


if __name__ == "__main__":
    unittest.main()
