from __future__ import annotations

import unittest
from pathlib import Path


TEMPLATE = Path("docs/templates/codex-market-workstation-skill/SKILL.md")


class CodexSkillTemplateTests(unittest.TestCase):
    def test_primary_tools_share_question_aware_routing(self) -> None:
        text = TEMPLATE.read_text()

        self.assertIn(
            "both delegate natural-language questions to the same completed",
            text,
        )
        self.assertIn("question-aware workstation flow", text)
        self.assertIn("either must preserve the engine-selected route", text)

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

    def test_portfolio_session_prompts_use_portfolio_briefing(self) -> None:
        text = TEMPLATE.read_text()

        self.assertIn("premarket, after-hours", text)
        self.assertIn("How does the premarket look for my portfolio?", text)
        self.assertIn("Which holdings have after-hours activity?", text)
        self.assertIn("call `portfolio_briefing` with the user's question", text)

    def test_rank_movement_requires_snapshot_evidence(self) -> None:
        text = TEMPLATE.read_text().lower()

        self.assertIn("do not assert rank movement", text)
        self.assertIn("without snapshot\n  evidence", text)
        self.assertIn("if no prior portfolio snapshot is available", text)
        self.assertIn("rank movement is unavailable", text)

    def test_pi3_prompts_use_pi3_tools(self) -> None:
        text = TEMPLATE.read_text()

        self.assertIn("portfolio_trend_briefing(days?)", text)
        self.assertIn("portfolio_weekly_summary()", text)
        self.assertIn("portfolio_recurring_risks(days?)", text)
        self.assertIn("portfolio_health_briefing()", text)
        self.assertIn("portfolio_review_briefing(baseline?)", text)
        self.assertIn("What got riskier this week?", text)
        self.assertIn("What risks keep recurring?", text)
        self.assertIn("How healthy is my portfolio?", text)
        self.assertIn("What should I review first?", text)

    def test_yesterday_change_remains_pi2_by_default(self) -> None:
        text = TEMPLATE.read_text()

        self.assertIn("What changed since yesterday?", text)
        self.assertIn('portfolio_change_briefing` with `baseline="yesterday"', text)
        self.assertIn("unless the user asks for trend, weekly, or multi-snapshot analysis", text)


if __name__ == "__main__":
    unittest.main()
