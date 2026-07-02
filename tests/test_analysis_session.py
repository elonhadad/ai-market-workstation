from __future__ import annotations

import unittest
from dataclasses import replace

from ai_market_workstation.analysis_session import (
    AnalysisSession,
    build_analysis_session_from_attention,
)
from ai_market_workstation.daily_attention import (
    AttentionLane,
    DailyAttentionResult,
    DailyAttentionScope,
    DailyAttentionScopeSymbol,
    DailyAttentionSymbolState,
)
from ai_market_workstation.trade_intel import (
    CatalystKind,
    SetupKind,
    SetupStatus,
    VolumeState,
    analyze_trade_intel_from_analysis,
)
from tests.fixtures.trade_intel_fixtures import analysis_result


class AnalysisSessionTests(unittest.TestCase):
    def test_builds_session_from_daily_attention_without_copying_analysis(self) -> None:
        analysis = replace(analysis_result(), symbol="DRAM", is_held=True)
        trade_intel = analyze_trade_intel_from_analysis(analysis, "Today")
        attention = DailyAttentionResult(
            question="Today",
            available=True,
            scope=DailyAttentionScope(
                symbols=(DailyAttentionScopeSymbol("DRAM", ("portfolio",)),),
                enabled_watchlists=(),
            ),
            items=(),
            portfolio_result=None,
            symbol_states=(_symbol_state("DRAM"),),
            analysis_results=(analysis,),
            trade_intel_results=(trade_intel,),
            captured_at_utc="2026-06-29T13:30:00Z",
            captured_at_israel="2026-06-29T16:30:00+03:00",
            market_date_et="2026-06-29",
            market_session="regular",
        )

        session = build_analysis_session_from_attention(attention)

        self.assertIsInstance(session, AnalysisSession)
        assert session is not None
        item = session.get("DRAM")
        self.assertIsNotNone(item)
        assert item is not None
        self.assertIs(item.analysis, analysis)
        self.assertIs(item.trade_intel, trade_intel)
        self.assertEqual(item.sources, ("portfolio",))
        self.assertEqual(item.confidence, "60% - Medium confidence")
        self.assertEqual(session.scope_symbols, ("DRAM",))
        self.assertEqual(session.market_session, "regular")

    def test_empty_attention_analysis_returns_none(self) -> None:
        attention = DailyAttentionResult(
            question="Today",
            available=False,
            scope=None,
            items=(),
            portfolio_result=None,
        )

        self.assertIsNone(build_analysis_session_from_attention(attention))


def _symbol_state(symbol: str) -> DailyAttentionSymbolState:
    return DailyAttentionSymbolState(
        symbol=symbol,
        sources=("portfolio",),
        attention_lane=AttentionLane.NEAR_CONFIRMATION,
        setup_kind=SetupKind.RECLAIM,
        setup_status=SetupStatus.PENDING_CONFIRMATION,
        confidence_score=60,
        confidence_band="Medium confidence",
        confidence_caps=(),
        support_anchor_price=10.0,
        support_anchor_quality="usable",
        resistance_anchor_price=12.0,
        resistance_anchor_quality="usable",
        invalidation_available=True,
        volume_state=VolumeState.ALIGNED,
        catalyst_kind=CatalystKind.NONE_FOUND,
        session_state="regular",
        limitations=("Fallback candles affect the current setup read.",),
        provider_provenance=("candles:mock:delayed",),
        captured_at_utc="2026-06-29T13:30:00Z",
        captured_at_israel="2026-06-29T16:30:00+03:00",
        market_date_et="2026-06-29",
        market_session="regular",
    )


if __name__ == "__main__":
    unittest.main()
