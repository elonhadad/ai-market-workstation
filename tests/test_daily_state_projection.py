from __future__ import annotations

import ast
import inspect
import unittest

from ai_market_workstation.daily_attention import (
    AttentionLane,
    DailyAttentionItem,
    DailyAttentionResult,
    DailyAttentionScope,
    DailyAttentionScopeSymbol,
    DailyAttentionSymbolState,
)
import ai_market_workstation.daily_state as daily_state
from ai_market_workstation.daily_state import (
    DailyStateSymbolSnapshot,
    build_daily_state_snapshot_from_attention,
)
from ai_market_workstation.trade_intel import (
    CatalystKind,
    SetupKind,
    SetupStatus,
    VolumeState,
)


def _attention_symbol_state(
    symbol: str = "RGTI",
    *,
    sources: tuple[str, ...] = ("portfolio", "watchlist:focus"),
    lane: AttentionLane = AttentionLane.NEAR_CONFIRMATION,
) -> DailyAttentionSymbolState:
    return DailyAttentionSymbolState(
        symbol=symbol,
        sources=sources,
        attention_lane=lane,
        setup_kind=SetupKind.BREAKOUT,
        setup_status=SetupStatus.PENDING_CONFIRMATION,
        confidence_score=64,
        confidence_band="Medium confidence",
        confidence_caps=(
            "analysis:stale_price:70",
            "mv_tic:65:abnormal premarket overlap",
        ),
        support_anchor_price=10.25,
        support_anchor_quality="usable",
        resistance_anchor_price=12.0,
        resistance_anchor_quality="strong",
        invalidation_available=True,
        volume_state=VolumeState.ALIGNED,
        catalyst_kind=CatalystKind.COMPANY_SPECIFIC,
        session_state="regular",
        limitations=("Candles are from a fallback provider.",),
        provider_provenance=(
            "quote:ibkr:recent_cache",
            "candles:yahoo:historical_only:fallback=ibkr>yahoo",
            "news:finnhub:delayed",
        ),
        captured_at_utc="2026-06-24T13:30:00Z",
        captured_at_israel="2026-06-24T16:30:00+03:00",
        market_date_et="2026-06-24",
        market_session="regular",
    )


def _attention_result(
    *,
    symbol_states: tuple[DailyAttentionSymbolState, ...],
    items: tuple[DailyAttentionItem, ...] = (),
) -> DailyAttentionResult:
    return DailyAttentionResult(
        question="What deserves my attention today?",
        available=True,
        scope=DailyAttentionScope(
            symbols=(
                DailyAttentionScopeSymbol(
                    symbol="RGTI",
                    sources=("portfolio", "watchlist:focus"),
                ),
                DailyAttentionScopeSymbol(
                    symbol="QBTS",
                    sources=("watchlist:focus",),
                ),
            ),
            enabled_watchlists=("focus",),
        ),
        items=items,
        portfolio_result=None,
        limitations=("Daily Attention fixture limitation.",),
        symbol_states=symbol_states,
        captured_at_utc="2026-06-24T13:30:00Z",
        captured_at_israel="2026-06-24T16:30:00+03:00",
        market_date_et="2026-06-24",
        market_session="regular",
    )


class DailyStateProjectionTests(unittest.TestCase):
    def test_projection_includes_all_scoped_symbols(self) -> None:
        result = _attention_result(symbol_states=(_attention_symbol_state(),))

        snapshot = build_daily_state_snapshot_from_attention(
            result,
            question="What deserves my attention today?",
        )

        self.assertEqual(snapshot.scope_symbols, ("RGTI", "QBTS"))
        self.assertEqual(
            tuple(symbol.symbol for symbol in snapshot.symbols),
            ("RGTI", "QBTS"),
        )

    def test_projection_preserves_structured_symbol_state(self) -> None:
        result = _attention_result(symbol_states=(_attention_symbol_state(),))

        snapshot = build_daily_state_snapshot_from_attention(
            result,
            question="What deserves my attention today?",
        )
        rgti = snapshot.symbols[0]

        self.assertIsInstance(rgti, DailyStateSymbolSnapshot)
        self.assertEqual(rgti.sources, ("portfolio", "watchlist:focus"))
        self.assertIs(rgti.attention_lane, AttentionLane.NEAR_CONFIRMATION)
        self.assertIs(rgti.setup_kind, SetupKind.BREAKOUT)
        self.assertIs(rgti.setup_status, SetupStatus.PENDING_CONFIRMATION)
        self.assertEqual(rgti.confidence_score, 64)
        self.assertEqual(rgti.confidence_band, "Medium confidence")
        self.assertEqual(
            rgti.confidence_caps,
            (
                "analysis:stale_price:70",
                "mv_tic:65:abnormal premarket overlap",
            ),
        )
        self.assertEqual(rgti.support_anchor_price, 10.25)
        self.assertEqual(rgti.support_anchor_quality, "usable")
        self.assertEqual(rgti.resistance_anchor_price, 12.0)
        self.assertEqual(rgti.resistance_anchor_quality, "strong")
        self.assertTrue(rgti.invalidation_available)
        self.assertIs(rgti.volume_state, VolumeState.ALIGNED)
        self.assertIs(rgti.catalyst_kind, CatalystKind.COMPANY_SPECIFIC)
        self.assertEqual(rgti.session_state, "regular")
        self.assertEqual(
            rgti.provider_provenance,
            (
                "quote:ibkr:recent_cache",
                "candles:yahoo:historical_only:fallback=ibkr>yahoo",
                "news:finnhub:delayed",
            ),
        )
        self.assertEqual(rgti.captured_at_utc, "2026-06-24T13:30:00Z")
        self.assertEqual(rgti.captured_at_israel, "2026-06-24T16:30:00+03:00")
        self.assertEqual(rgti.market_date_et, "2026-06-24")
        self.assertEqual(rgti.market_session, "regular")

    def test_unavailable_fields_stay_unavailable_when_state_missing(self) -> None:
        result = _attention_result(
            symbol_states=(_attention_symbol_state(),),
            items=(
                DailyAttentionItem(
                    symbol="QBTS",
                    source=("watchlist:focus",),
                    attention_lane=AttentionLane.DATA_LIMITED,
                    evidence=("Existing symbol analysis is unavailable.",),
                    confidence="Confidence unavailable.",
                    limitations=("Fixture missing analysis.",),
                ),
            ),
        )

        snapshot = build_daily_state_snapshot_from_attention(
            result,
            question="What deserves my attention today?",
        )
        qbts = snapshot.symbols[1]

        self.assertEqual(qbts.symbol, "QBTS")
        self.assertEqual(qbts.sources, ("watchlist:focus",))
        self.assertIs(qbts.attention_lane, AttentionLane.DATA_LIMITED)
        self.assertIs(qbts.setup_kind, SetupKind.NONE)
        self.assertIs(qbts.setup_status, SetupStatus.UNAVAILABLE)
        self.assertIsNone(qbts.confidence_score)
        self.assertEqual(qbts.confidence_band, "unavailable")
        self.assertEqual(qbts.confidence_caps, ())
        self.assertIsNone(qbts.support_anchor_price)
        self.assertIsNone(qbts.support_anchor_quality)
        self.assertIsNone(qbts.resistance_anchor_price)
        self.assertIsNone(qbts.resistance_anchor_quality)
        self.assertFalse(qbts.invalidation_available)
        self.assertIs(qbts.volume_state, VolumeState.UNAVAILABLE)
        self.assertIs(qbts.catalyst_kind, CatalystKind.UNAVAILABLE)
        self.assertEqual(qbts.session_state, "unavailable")
        self.assertEqual(qbts.provider_provenance, ())
        self.assertIn("Fixture missing analysis.", qbts.limitations)

    def test_projection_preserves_snapshot_metadata(self) -> None:
        result = _attention_result(symbol_states=(_attention_symbol_state(),))

        snapshot = build_daily_state_snapshot_from_attention(
            result,
            question="  What deserves   my attention today?  ",
        )

        self.assertIsNone(snapshot.snapshot_id)
        self.assertEqual(snapshot.question, "What deserves my attention today?")
        self.assertEqual(snapshot.enabled_watchlists, ("focus",))
        self.assertTrue(snapshot.available)
        self.assertEqual(snapshot.captured_at_utc, "2026-06-24T13:30:00Z")
        self.assertEqual(snapshot.captured_at_israel, "2026-06-24T16:30:00+03:00")
        self.assertEqual(snapshot.market_date_et, "2026-06-24")
        self.assertEqual(snapshot.market_session, "regular")
        self.assertEqual(
            snapshot.limitations,
            ("Daily Attention fixture limitation.",),
        )

    def test_projection_is_deterministic(self) -> None:
        result = _attention_result(symbol_states=(_attention_symbol_state(),))

        first = build_daily_state_snapshot_from_attention(
            result,
            question="What deserves my attention today?",
        )
        second = build_daily_state_snapshot_from_attention(
            result,
            question="What deserves my attention today?",
        )

        self.assertEqual(first, second)

    def test_projection_does_not_mutate_daily_attention_result(self) -> None:
        result = _attention_result(symbol_states=(_attention_symbol_state(),))
        before = result

        build_daily_state_snapshot_from_attention(
            result,
            question="What deserves my attention today?",
        )

        self.assertEqual(result, before)

    def test_no_provider_or_router_imports(self) -> None:
        tree = ast.parse(inspect.getsource(daily_state))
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

    def test_projection_phase_does_not_expose_engine_routing_or_formatter(self) -> None:
        self.assertFalse(hasattr(daily_state, "classify_daily_state_transition"))
        self.assertFalse(hasattr(daily_state, "analyze_daily_state"))
        self.assertFalse(hasattr(daily_state, "format_daily_state"))


if __name__ == "__main__":
    unittest.main()
