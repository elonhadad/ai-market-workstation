"""Read-only adapters from routing destinations to existing PI-2/PI-3 engines."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ai_market_workstation.models import (
    PortfolioComparisonBaseline,
    PortfolioComparisonRequest,
    PortfolioPI3Request,
    PortfolioReviewWorkflow,
    PortfolioSnapshot,
    PortfolioTrendWindowPolicy,
    PortfolioTrendWindowRequest,
)
from ai_market_workstation.portfolio_history import (
    DEFAULT_PORTFOLIO_SCOPE_ID,
    compare_portfolio_history,
)
from ai_market_workstation.portfolio_pi3 import (
    build_review_assistant,
    build_weekly_portfolio_summary,
    compute_portfolio_trends,
    compute_recurring_risks,
    score_portfolio_health,
    select_trend_window,
)
from ai_market_workstation.portfolio_pi3_formatters import (
    format_pi3_health_report,
    format_pi3_recurring_risk_report,
    format_pi3_review_assistant_report,
    format_pi3_trend_report,
    format_pi3_weekly_summary_report,
)
from ai_market_workstation.response import format_portfolio_comparison
from ai_market_workstation.routing_contracts import RoutingDestination
from ai_market_workstation.safety import assert_safe_response
from ai_market_workstation.storage.portfolio_history import (
    DEFAULT_PORTFOLIO_HISTORY_DB,
    PortfolioHistoryStorageError,
    PortfolioHistoryStore,
)


@dataclass(frozen=True)
class PortfolioTemporalResult:
    destination: RoutingDestination
    output: str
    engine_result: object | None
    snapshot_ids: tuple[int, ...] = ()
    history_available: bool = True


_SUPPORTED_DESTINATIONS = {
    RoutingDestination.PI2_CHANGE_HISTORY,
    RoutingDestination.PI3_TREND,
    RoutingDestination.PI3_WEEKLY_SUMMARY,
    RoutingDestination.PI3_REVIEW,
    RoutingDestination.PI3_HEALTH,
    RoutingDestination.PI3_RECURRING_RISK,
}


def run_portfolio_temporal(
    destination: RoutingDestination,
    *,
    db_path: str | Path = DEFAULT_PORTFOLIO_HISTORY_DB,
    scope_id: str = DEFAULT_PORTFOLIO_SCOPE_ID,
    baseline: PortfolioComparisonBaseline = PortfolioComparisonBaseline.PREVIOUS,
    lookback_days: int = 7,
    weekly_policy: PortfolioTrendWindowPolicy = PortfolioTrendWindowPolicy.WEEK_TO_DATE,
) -> PortfolioTemporalResult:
    """Run one existing stored-history workflow without providers or capture."""

    if destination not in _SUPPORTED_DESTINATIONS:
        raise ValueError(f"Unsupported temporal routing destination: {destination.value}")
    if lookback_days < 1:
        raise ValueError("lookback_days must be at least 1")
    if weekly_policy not in {
        PortfolioTrendWindowPolicy.WEEK_TO_DATE,
        PortfolioTrendWindowPolicy.LAST_COMPLETED_WEEK,
    }:
        raise ValueError("weekly_policy must select a weekly window")

    path = Path(db_path)
    if not path.exists():
        return _unavailable(
            destination,
            f"history-unavailable: No portfolio history found at {path}.",
        )

    store = PortfolioHistoryStore(path)
    try:
        snapshots = _load_snapshots(store, scope_id)
        if not snapshots:
            return _unavailable(
                destination,
                f"history-unavailable: No snapshots found for scope {scope_id} in {path}.",
            )
        if destination is RoutingDestination.PI2_CHANGE_HISTORY:
            engine_result = compare_portfolio_history(
                store,
                PortfolioComparisonRequest(
                    portfolio_scope_id=scope_id,
                    baseline=baseline,
                ),
            )
            output = format_portfolio_comparison(engine_result)
        elif destination is RoutingDestination.PI3_TREND:
            request = _pi3_request(
                scope_id,
                PortfolioTrendWindowPolicy.LOOKBACK_DAYS,
                lookback_days=lookback_days,
            )
            engine_result = compute_portfolio_trends(
                select_trend_window(snapshots, request)
            )
            output = format_pi3_trend_report(engine_result)
        elif destination is RoutingDestination.PI3_WEEKLY_SUMMARY:
            request = _pi3_request(scope_id, weekly_policy)
            engine_result = build_weekly_portfolio_summary(snapshots, request)
            output = format_pi3_weekly_summary_report(engine_result)
        elif destination is RoutingDestination.PI3_RECURRING_RISK:
            request = _pi3_request(
                scope_id,
                PortfolioTrendWindowPolicy.LOOKBACK_DAYS,
                lookback_days=lookback_days,
            )
            engine_result = compute_recurring_risks(
                select_trend_window(snapshots, request)
            )
            output = format_pi3_recurring_risk_report(engine_result)
        elif destination is RoutingDestination.PI3_HEALTH:
            latest = _latest_snapshot(snapshots)
            engine_result = score_portfolio_health(latest)
            output = format_pi3_health_report(engine_result, snapshot=latest)
        else:
            request = _pi3_request(
                scope_id,
                PortfolioTrendWindowPolicy.ALL_AVAILABLE,
            )
            engine_result = build_review_assistant(
                snapshots,
                request,
                workflow=PortfolioReviewWorkflow.LAST_REVIEW,
            )
            output = format_pi3_review_assistant_report(engine_result)
    except PortfolioHistoryStorageError as exc:
        return _unavailable(
            destination,
            f"history-unavailable: Portfolio history read failed: {exc}",
        )

    assert_safe_response({"Portfolio temporal": output})
    return PortfolioTemporalResult(
        destination=destination,
        output=output,
        engine_result=engine_result,
        snapshot_ids=tuple(
            snapshot.snapshot_id
            for snapshot in snapshots
            if snapshot.snapshot_id is not None
        ),
    )


def _load_snapshots(
    store: PortfolioHistoryStore,
    scope_id: str,
) -> tuple[PortfolioSnapshot, ...]:
    metadata = store.list_snapshots_metadata(scope_id)
    return tuple(
        snapshot
        for snapshot in (
            store.get_snapshot_by_id(item.snapshot_id) for item in metadata
        )
        if snapshot is not None
    )


def _pi3_request(
    scope_id: str,
    policy: PortfolioTrendWindowPolicy,
    *,
    lookback_days: int = 7,
) -> PortfolioPI3Request:
    return PortfolioPI3Request(
        portfolio_scope_id=scope_id,
        window=PortfolioTrendWindowRequest(
            policy=policy,
            lookback_days=lookback_days,
        ),
    )


def _latest_snapshot(
    snapshots: tuple[PortfolioSnapshot, ...],
) -> PortfolioSnapshot:
    return max(
        snapshots,
        key=lambda snapshot: (
            snapshot.captured_at_utc,
            snapshot.snapshot_id if snapshot.snapshot_id is not None else -1,
        ),
    )


def _unavailable(
    destination: RoutingDestination,
    output: str,
) -> PortfolioTemporalResult:
    assert_safe_response({"Portfolio temporal": output})
    return PortfolioTemporalResult(
        destination=destination,
        output=output,
        engine_result=None,
        history_available=False,
    )
