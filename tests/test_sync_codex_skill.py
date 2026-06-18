from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path("scripts/sync-codex-skill")
TARGET = Path(".agents") / "skills" / "market-workstation" / "SKILL.md"
CONFIG = Path(".codex") / "config.toml"
REQUIRED_TOOLS = (
    "ask_market",
    "portfolio_briefing",
    "capture_portfolio_snapshot",
    "portfolio_history_status",
    "portfolio_change_briefing",
    "portfolio_trend_briefing",
    "portfolio_weekly_summary",
    "portfolio_recurring_risks",
    "portfolio_health_briefing",
    "portfolio_review_briefing",
    "check_positions",
    "market_health",
)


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
            self._write_config(tmp_path, enabled_tools=("ask_market", "portfolio_briefing"))

            missing = self._run(tmp_path, source, "--check")
            self.assertEqual(missing.returncode, 1)
            self.assertIn("installed skill is missing", missing.stdout)
            self.assertIn("enabled_tools is missing required tools", missing.stdout)

            synced = self._run(tmp_path, source)
            self.assertEqual(synced.returncode, 0)
            self.assertIn("Skill sync OK", synced.stdout)
            self.assertIn("Codex MCP config updated", synced.stdout)
            self.assertIn("restart Codex", synced.stdout)
            self.assertEqual((tmp_path / TARGET).read_text(), "skill body\n")
            config_text = (tmp_path / CONFIG).read_text()
            self.assertIn('model = "gpt-test"', config_text)
            self.assertIn('default_tools_approval_mode = "prompt"', config_text)
            self.assertIn('[projects."/tmp/example"]', config_text)
            for tool in REQUIRED_TOOLS:
                self.assertIn(f'"{tool}"', config_text)

            checked = self._run(tmp_path, source, "--check")
            self.assertEqual(checked.returncode, 0)
            self.assertIn("Skill check OK", checked.stdout)
            self.assertIn("Codex MCP config check OK", checked.stdout)

    def test_check_fails_when_installed_skill_differs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            source = tmp_path / "source" / "SKILL.md"
            source.parent.mkdir()
            source.write_text("repo skill\n")
            self._write_config(tmp_path)

            self.assertEqual(self._run(tmp_path, source).returncode, 0)
            (tmp_path / TARGET).write_text("stale skill\n")

            result = self._run(tmp_path, source, "--check")

        self.assertEqual(result.returncode, 1)
        self.assertIn("differs from the repo template", result.stdout)

    def test_check_fails_when_codex_config_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            source = tmp_path / "source" / "SKILL.md"
            source.parent.mkdir()
            source.write_text("skill body\n")
            self.assertEqual(self._run(tmp_path, source).returncode, 1)

            result = self._run(tmp_path, source, "--check")

        self.assertEqual(result.returncode, 1)
        self.assertIn("config file is missing", result.stdout)
        self.assertIn("Required Codex MCP server block", result.stdout)

    def test_sync_updates_multiline_enabled_tools(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            source = tmp_path / "source" / "SKILL.md"
            source.parent.mkdir()
            source.write_text("skill body\n")
            self._write_config(
                tmp_path,
                enabled_tools=("ask_market", "check_positions"),
                multiline=True,
            )

            result = self._run(tmp_path, source)
            config_text = (tmp_path / CONFIG).read_text()

        self.assertEqual(result.returncode, 0)
        self.assertIn("Codex MCP config updated", result.stdout)
        self.assertIn("tool_timeout_sec = 120", config_text)
        for tool in REQUIRED_TOOLS:
            self.assertIn(f'"{tool}"', config_text)

    def test_sync_inserts_enabled_tools_when_server_block_has_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            source = tmp_path / "source" / "SKILL.md"
            source.parent.mkdir()
            source.write_text("skill body\n")
            config_path = tmp_path / CONFIG
            config_path.parent.mkdir(parents=True)
            config_path.write_text(
                "\n".join(
                    (
                        'model = "gpt-test"',
                        "[mcp_servers.ai_market_workstation]",
                        'command = "/tmp/repo/.venv/bin/python"',
                        'args = ["-m", "ai_market_workstation.mcp_server"]',
                        'cwd = "/tmp/repo"',
                        'default_tools_approval_mode = "prompt"',
                        "",
                    )
                )
            )

            result = self._run(tmp_path, source)
            config_text = config_path.read_text()

        self.assertEqual(result.returncode, 0)
        self.assertIn("enabled_tools includes all required", result.stdout)
        self.assertIn("enabled_tools = [", config_text)
        for tool in REQUIRED_TOOLS:
            self.assertIn(f'"{tool}"', config_text)

    def test_sync_fails_clearly_when_server_block_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            source = tmp_path / "source" / "SKILL.md"
            source.parent.mkdir()
            source.write_text("skill body\n")
            config_path = tmp_path / CONFIG
            config_path.parent.mkdir(parents=True)
            config_path.write_text('model = "gpt-test"\n')

            result = self._run(tmp_path, source)

        self.assertEqual(result.returncode, 1)
        self.assertIn("missing [mcp_servers.ai_market_workstation] block", result.stdout)
        self.assertIn("Required Codex MCP server block", result.stdout)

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

    def _write_config(
        self,
        home: Path,
        *,
        enabled_tools: tuple[str, ...] = REQUIRED_TOOLS,
        multiline: bool = False,
    ) -> None:
        config_path = home / CONFIG
        config_path.parent.mkdir(parents=True)
        if multiline:
            tools_text = "\n".join(f'  "{tool}",' for tool in enabled_tools)
            enabled_tools_text = f"enabled_tools = [\n{tools_text}\n]"
        else:
            tools_text = ", ".join(f'"{tool}"' for tool in enabled_tools)
            enabled_tools_text = f"enabled_tools = [{tools_text}]"
        config_path.write_text(
            "\n".join(
                (
                    'model = "gpt-test"',
                    "[mcp_servers.ai_market_workstation]",
                    'command = "/tmp/repo/.venv/bin/python"',
                    'args = ["-m", "ai_market_workstation.mcp_server"]',
                    'cwd = "/tmp/repo"',
                    "startup_timeout_sec = 10",
                    "tool_timeout_sec = 120",
                    enabled_tools_text,
                    'default_tools_approval_mode = "prompt"',
                    '[projects."/tmp/example"]',
                    'trust_level = "trusted"',
                    "",
                )
            )
        )


if __name__ == "__main__":
    unittest.main()
