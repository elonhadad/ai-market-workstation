from __future__ import annotations

import unittest
from pathlib import Path


TEMPLATE = Path("docs/templates/codex-market-workstation-skill/SKILL.md")


class CodexSkillTemplateTests(unittest.TestCase):
    def test_ticker_bearing_portfolio_prompts_use_portfolio_briefing(self) -> None:
        text = TEMPLATE.read_text()

        self.assertIn("portfolio_briefing(question?)", text)
        self.assertIn("even when the\n  prompt mentions one or more ticker symbols", text)
        self.assertIn("unless the user is asking for\n  stored history", text)

    def test_history_prompts_use_pi2_tools(self) -> None:
        text = TEMPLATE.read_text()

        self.assertIn("portfolio_change_briefing(baseline?)", text)
        self.assertIn('baseline="yesterday"', text)
        self.assertIn('baseline="last-review"', text)
        self.assertIn("capture_portfolio_snapshot(snapshot_kind?, review_note?)", text)
        self.assertIn("portfolio_history_status(limit?, verbose?)", text)
        self.assertIn("writes only to the\n  local SQLite history DB", text)
        self.assertIn('portfolio_change_briefing` with `baseline="previous"', text)

    def test_rank_movement_requires_snapshot_evidence(self) -> None:
        text = TEMPLATE.read_text().lower()

        self.assertIn("do not assert rank movement", text)
        self.assertIn("without snapshot\n  evidence", text)
        self.assertIn("if no prior portfolio snapshot is available", text)
        self.assertIn("rank movement is unavailable", text)


if __name__ == "__main__":
    unittest.main()
