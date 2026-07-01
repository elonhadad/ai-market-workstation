from __future__ import annotations

import ast
import inspect
import unittest
from unittest.mock import patch

from ai_market_workstation.daily_attention import (
    AttentionLane,
    DailyAttentionResult,
    DailyAttentionScope,
    DailyAttentionScopeSymbol,
    DailyAttentionSymbolState,
)
import ai_market_workstation.daily_state as daily_state
from ai_market_workstation.daily_state import (
    DailyStateSnapshot,
    DailyStateTransitionType,
    analyze_daily_state,
)
from ai_market_workstation.trade_intel import (
    CatalystKind,
    SetupKind,
    SetupStatus,
    VolumeState,
)


class DailyStateEngineTests(unittest.TestCase):
    def test_current_daily_attention_unavailable_fails_closed(self) -> None:
        repository = _FakeDailyStateRepository()

        result = _run_engine(
            _attention_result(available=False),
            repository=repository,
            persist_current=True,
        )

        self.assertFalse(result.available)
        self.assertIsNotNone(result.current_snapshot)
        self.assertIsNone(result.baseline_snapshot)
        self.assertEqual(result.transitions, ())
        self.assertIn("current_daily_attention_unavailable", result.confidence_caps)
        self.assertEqual(repository.writes, [])

    def test_repository_none_returns_baseline_unavailable_without_writing(self) -> None:
        result = _run_engine(
            _attention_result(),
            repository=None,
            persist_current=True,
        )

        self.assertFalse(result.available)
        self.assertIsNotNone(result.current_snapshot)
        self.assertIsNone(result.baseline_snapshot)
        self.assertEqual(result.transitions, ())
        self.assertIn("baseline_unavailable", result.confidence_caps)
        self.assertIn(
            "No Daily State repository was provided for baseline lookup.",
            result.limitations,
        )

    def test_persist_current_false_writes_nothing_and_uses_latest_previous_baseline(self) -> None:
        baseline = _snapshot(
            _symbol(setup_status=SetupStatus.DEVELOPING),
            snapshot_id=1,
        )
        repository = _FakeDailyStateRepository(latest=baseline)

        result = _run_engine(_attention_result(), repository=repository)

        self.assertTrue(result.available)
        self.assertEqual(repository.writes, [])
        self.assertEqual(repository.calls, (("get_latest_snapshot", None),))
        self.assertIs(result.baseline_snapshot, baseline)

    def test_persist_current_true_writes_current_snapshot(self) -> None:
        baseline = _snapshot(
            _symbol(setup_status=SetupStatus.DEVELOPING),
            snapshot_id=1,
        )
        repository = _FakeDailyStateRepository(previous=baseline, write_id=7)

        result = _run_engine(
            _attention_result(),
            repository=repository,
            persist_current=True,
        )

        self.assertTrue(result.available)
        self.assertEqual(len(repository.writes), 1)
        self.assertEqual(result.current_snapshot.snapshot_id, 7)
        self.assertEqual(repository.calls[-1], ("get_previous_snapshot", 7))

    def test_previous_baseline_lookup_with_persisted_current(self) -> None:
        baseline = _snapshot(
            _symbol(setup_status=SetupStatus.DEVELOPING),
            snapshot_id=1,
        )
        repository = _FakeDailyStateRepository(previous=baseline, write_id=4)

        result = _run_engine(
            _attention_result(),
            repository=repository,
            baseline="previous",
            persist_current=True,
        )

        self.assertTrue(result.available)
        self.assertEqual(repository.calls, (("insert_snapshot", None), ("get_previous_snapshot", 4)))
        self.assertIs(result.baseline_snapshot, baseline)

    def test_yesterday_baseline_lookup(self) -> None:
        baseline = _snapshot(
            _symbol(setup_status=SetupStatus.DEVELOPING),
            snapshot_id=1,
            market_date_et="2026-06-23",
        )
        repository = _FakeDailyStateRepository(by_date={"2026-06-23": baseline})

        result = _run_engine(
            _attention_result(),
            repository=repository,
            baseline="yesterday",
        )

        self.assertTrue(result.available)
        self.assertEqual(
            repository.calls,
            (("get_latest_snapshot_for_market_date", "2026-06-23", None),),
        )
        self.assertIs(result.baseline_snapshot, baseline)

    def test_missing_baseline_fails_closed_without_inventing_transitions(self) -> None:
        repository = _FakeDailyStateRepository()

        result = _run_engine(_attention_result(), repository=repository)

        self.assertFalse(result.available)
        self.assertIsNotNone(result.current_snapshot)
        self.assertIsNone(result.baseline_snapshot)
        self.assertEqual(result.transitions, ())
        self.assertIn("baseline_unavailable", result.confidence_caps)
        self.assertIn(
            "No prior Daily State previous baseline snapshot is available.",
            result.limitations,
        )

    def test_last_review_baseline_fails_closed_when_metadata_unsupported(self) -> None:
        repository = _FakeDailyStateRepository(latest=_snapshot(_symbol()))

        result = _run_engine(
            _attention_result(),
            repository=repository,
            baseline="last_review",
        )

        self.assertFalse(result.available)
        self.assertEqual(result.transitions, ())
        self.assertIn(
            "Daily State last_review baseline is unavailable because Daily State snapshots do not store review metadata yet.",
            result.limitations,
        )

    def test_transition_comparison_is_wired(self) -> None:
        baseline = _snapshot(
            _symbol(
                attention_lane=AttentionLane.DEVELOPING_SETUP,
                setup_status=SetupStatus.DEVELOPING,
            ),
            snapshot_id=1,
        )
        repository = _FakeDailyStateRepository(latest=baseline)

        result = _run_engine(_attention_result(), repository=repository)

        self.assertTrue(result.available)
        self.assertEqual(len(result.transitions), 1)
        self.assertIs(
            result.transitions[0].transition_type,
            DailyStateTransitionType.NEAR_CONFIRMATION,
        )
        self.assertIn("RGTI: near_confirmation", result.answer)

    def test_scope_mismatch_fails_closed_with_limitation(self) -> None:
        baseline = _snapshot(
            _symbol("QBTS"),
            snapshot_id=1,
            scope_symbols=("QBTS",),
        )
        repository = _FakeDailyStateRepository(latest=baseline)

        result = _run_engine(_attention_result(), repository=repository)

        self.assertFalse(result.available)
        self.assertIs(result.baseline_snapshot, baseline)
        self.assertEqual(result.transitions, ())
        self.assertIn("baseline_scope_mismatch", result.confidence_caps)
        self.assertIn(
            "Daily State baseline scope symbols differ from the current scope; transitions are not comparable.",
            result.limitations,
        )

    def test_no_provider_calls_beyond_daily_attention(self) -> None:
        router = _ExplodingRouter()
        attention_result = _attention_result()
        repository = _FakeDailyStateRepository(latest=_snapshot(_symbol()))

        with patch(
            "ai_market_workstation.daily_state.analyze_daily_attention",
            return_value=attention_result,
        ) as analyze:
            result = analyze_daily_state(
                "What changed?",
                router,
                repository=repository,
            )

        self.assertTrue(result.available)
        analyze.assert_called_once_with(
            "What changed?",
            router,
            symbols_config_path="config/symbols.yaml",
            portfolio_history_store=None,
        )

    def test_no_routing_or_formatter_imports(self) -> None:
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

        prohibited = (
            "ai_market_workstation.cli",
            "ai_market_workstation.interaction",
            "ai_market_workstation.routing_contracts",
            "ai_market_workstation.concise_response",
            "ai_market_workstation.mcp_server",
        )
        for module in prohibited:
            self.assertNotIn(module, imported_modules)
            self.assertFalse(any(name.startswith(module) for name in imported_names))
        self.assertFalse(hasattr(daily_state, "route_daily_state_question"))

    def test_deterministic_result(self) -> None:
        attention_result = _attention_result()
        baseline = _snapshot(
            _symbol(setup_status=SetupStatus.DEVELOPING),
            snapshot_id=1,
        )
        first_repository = _FakeDailyStateRepository(latest=baseline)
        second_repository = _FakeDailyStateRepository(latest=baseline)

        first = _run_engine(attention_result, repository=first_repository)
        second = _run_engine(attention_result, repository=second_repository)

        self.assertEqual(first, second)


class _FakeDailyStateRepository:
    def __init__(
        self,
        *,
        latest: DailyStateSnapshot | None = None,
        previous: DailyStateSnapshot | None = None,
        by_date: dict[str, DailyStateSnapshot] | None = None,
        write_id: int = 99,
    ) -> None:
        self.latest = latest
        self.previous = previous
        self.by_date = by_date or {}
        self.write_id = write_id
        self.writes: list[DailyStateSnapshot] = []
        self._calls: list[tuple[object, ...]] = []

    @property
    def calls(self) -> tuple[tuple[object, ...], ...]:
        return tuple(self._calls)

    def insert_snapshot(self, snapshot: DailyStateSnapshot) -> int:
        self._calls.append(("insert_snapshot", None))
        self.writes.append(snapshot)
        return self.write_id

    def get_latest_snapshot(self, scope_id: str | None = None) -> DailyStateSnapshot | None:
        self._calls.append(("get_latest_snapshot", scope_id))
        return self.latest

    def get_previous_snapshot(
        self,
        before_snapshot_id: int | None = None,
    ) -> DailyStateSnapshot | None:
        self._calls.append(("get_previous_snapshot", before_snapshot_id))
        return self.previous

    def get_latest_snapshot_for_market_date(
        self,
        market_date_et: str,
        before_snapshot_id: int | None = None,
    ) -> DailyStateSnapshot | None:
        self._calls.append(
            ("get_latest_snapshot_for_market_date", market_date_et, before_snapshot_id)
        )
        return self.by_date.get(market_date_et)


class _ExplodingRouter:
    def __getattr__(self, name: str):
        raise AssertionError(f"Daily State engine made unexpected router call: {name}")


def _run_engine(
    attention_result: DailyAttentionResult,
    *,
    repository: _FakeDailyStateRepository | None,
    baseline: str = "previous",
    persist_current: bool = False,
):
    router = object()
    with patch(
        "ai_market_workstation.daily_state.analyze_daily_attention",
        return_value=attention_result,
    ) as analyze:
        result = analyze_daily_state(
            "  What changed?  ",
            router,
            repository=repository,
            baseline=baseline,  # type: ignore[arg-type]
            persist_current=persist_current,
        )
    analyze.assert_called_once_with(
        "What changed?",
        router,
        symbols_config_path="config/symbols.yaml",
        portfolio_history_store=None,
    )
    return result


def _attention_result(
    *,
    available: bool = True,
    symbol_state: DailyAttentionSymbolState | None = None,
) -> DailyAttentionResult:
    state = symbol_state if symbol_state is not None else _attention_symbol_state()
    return DailyAttentionResult(
        question="What changed?",
        available=available,
        scope=DailyAttentionScope(
            symbols=(
                DailyAttentionScopeSymbol(
                    symbol=state.symbol,
                    sources=state.sources,
                ),
            ),
            enabled_watchlists=("focus",),
        ),
        items=(),
        portfolio_result=None,
        limitations=("Daily Attention fixture limitation.",),
        symbol_states=(state,),
        captured_at_utc=state.captured_at_utc,
        captured_at_israel=state.captured_at_israel,
        market_date_et=state.market_date_et,
        market_session=state.market_session,
    )


def _attention_symbol_state(
    symbol: str = "RGTI",
    *,
    sources: tuple[str, ...] = ("portfolio", "watchlist:focus"),
    attention_lane: AttentionLane = AttentionLane.NEAR_CONFIRMATION,
    setup_kind: SetupKind = SetupKind.BREAKOUT,
    setup_status: SetupStatus = SetupStatus.PENDING_CONFIRMATION,
    confidence_score: int | None = 64,
    confidence_band: str = "Medium confidence",
    confidence_caps: tuple[str, ...] = ("fallback_candles:75",),
) -> DailyAttentionSymbolState:
    return DailyAttentionSymbolState(
        symbol=symbol,
        sources=sources,
        attention_lane=attention_lane,
        setup_kind=setup_kind,
        setup_status=setup_status,
        confidence_score=confidence_score,
        confidence_band=confidence_band,
        confidence_caps=confidence_caps,
        support_anchor_price=10.25,
        support_anchor_quality="usable",
        resistance_anchor_price=12.0,
        resistance_anchor_quality="strong",
        invalidation_available=True,
        volume_state=VolumeState.ALIGNED,
        catalyst_kind=CatalystKind.COMPANY_SPECIFIC,
        session_state="regular",
        limitations=("Candles are from a fallback provider.",),
        provider_provenance=("candles:yahoo:historical_only",),
        captured_at_utc="2026-06-24T13:30:00Z",
        captured_at_israel="2026-06-24T16:30:00+03:00",
        market_date_et="2026-06-24",
        market_session="regular",
    )


def _snapshot(
    symbol: daily_state.DailyStateSymbolSnapshot,
    *,
    snapshot_id: int | None = None,
    scope_symbols: tuple[str, ...] | None = None,
    enabled_watchlists: tuple[str, ...] = ("focus",),
    market_date_et: str = "2026-06-24",
) -> DailyStateSnapshot:
    return DailyStateSnapshot(
        snapshot_id=snapshot_id,
        question="What changed?",
        scope_symbols=scope_symbols or (symbol.symbol,),
        enabled_watchlists=enabled_watchlists,
        captured_at_utc=symbol.captured_at_utc,
        captured_at_israel=symbol.captured_at_israel,
        market_date_et=market_date_et,
        market_session=symbol.market_session,
        available=True,
        symbols=(symbol,),
        limitations=("Baseline fixture limitation.",),
    )


def _symbol(
    symbol: str = "RGTI",
    *,
    attention_lane: AttentionLane = AttentionLane.NEAR_CONFIRMATION,
    setup_kind: SetupKind = SetupKind.BREAKOUT,
    setup_status: SetupStatus = SetupStatus.PENDING_CONFIRMATION,
    confidence_score: int | None = 64,
    confidence_band: str = "Medium confidence",
    confidence_caps: tuple[str, ...] = ("fallback_candles:75",),
) -> daily_state.DailyStateSymbolSnapshot:
    return daily_state.DailyStateSymbolSnapshot(
        symbol=symbol,
        sources=("portfolio", "watchlist:focus"),
        attention_lane=attention_lane,
        setup_kind=setup_kind,
        setup_status=setup_status,
        confidence_score=confidence_score,
        confidence_band=confidence_band,
        confidence_caps=confidence_caps,
        support_anchor_price=10.25,
        support_anchor_quality="usable",
        resistance_anchor_price=12.0,
        resistance_anchor_quality="strong",
        invalidation_available=True,
        volume_state=VolumeState.ALIGNED,
        catalyst_kind=CatalystKind.COMPANY_SPECIFIC,
        session_state="regular",
        limitations=("Candles are from a fallback provider.",),
        provider_provenance=("candles:yahoo:historical_only",),
        captured_at_utc="2026-06-24T13:30:00Z",
        captured_at_israel="2026-06-24T16:30:00+03:00",
        market_date_et="2026-06-24",
        market_session="regular",
    )


if __name__ == "__main__":
    unittest.main()
