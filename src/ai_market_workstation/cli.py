"""CLI for mock analysis and local read-only IBKR checks."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from dataclasses import replace

from ai_market_workstation.analysis import (
    analyze_with_configured_providers,
    analyze_with_mocks,
    build_configured_router,
    build_mock_router,
    format_watchlist_summary,
    watchlist_summary_with_configured_providers,
    watchlist_summary_with_mocks,
)
from ai_market_workstation.config import load_ibkr_config
from ai_market_workstation.interaction import run_interaction
from ai_market_workstation.market_session import format_israel_time
from ai_market_workstation.models import (
    AccountSummary,
    AnalysisMode,
    AnalysisRequest,
    Candle,
    Position,
    PortfolioComparisonBaseline,
    PortfolioComparisonRequest,
    PortfolioAnalysisRequest,
    PortfolioPI3Request,
    PortfolioReviewWorkflow,
    PortfolioTrendWindowPolicy,
    PortfolioTrendWindowRequest,
    ProviderHealth,
    ProviderResult,
    Quote,
    SnapshotKind,
)
from ai_market_workstation.portfolio import analyze_portfolio_with_router
from ai_market_workstation.portfolio_history import (
    DEFAULT_PORTFOLIO_SCOPE_ID,
    PortfolioSnapshotCaptureError,
    build_portfolio_snapshot,
    compare_portfolio_history,
    default_portfolio_scope,
    previous_us_market_date,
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
from ai_market_workstation.providers.ibkr import IbkrProvider
from ai_market_workstation.response import format_analysis, format_portfolio_comparison
from ai_market_workstation.router import DataRouter
from ai_market_workstation.storage.portfolio_history import (
    DEFAULT_PORTFOLIO_HISTORY_DB,
    PortfolioHistoryStorageError,
    PortfolioHistoryStore,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ai-market", description="AI Market Intelligence Workstation")
    subparsers = parser.add_subparsers(dest="command", required=True)

    analyze = subparsers.add_parser("analyze", help="Analyze a symbol using mock Phase 1 data")
    analyze.add_argument("symbol", help="Ticker symbol")
    analyze.add_argument("--mode", choices=[mode.value for mode in AnalysisMode], default=AnalysisMode.FAST.value)
    analyze.add_argument("--providers", choices=["mock", "configured"], default="mock")
    analyze.add_argument("--config", default="config/providers.yaml", help="Provider config path")
    analyze.add_argument("--degraded", action="store_true", help="Simulate primary provider outage")

    watchlist = subparsers.add_parser("watchlist", help="Summarize watchlist risk with router-managed data")
    watchlist.add_argument("symbols", nargs="*", default=["INTC", "MU", "PYPL"], help="Symbols to scan")
    watchlist.add_argument("--providers", choices=["mock", "configured"], default="mock")
    watchlist.add_argument("--config", default="config/providers.yaml", help="Provider config path")
    watchlist.add_argument("--degraded", action="store_true", help="Simulate primary provider outage")

    ask = subparsers.add_parser("ask", help="Ask a short natural-language market question")
    ask.add_argument("query", nargs="+", help="Question, for example: 'Analyze DRAM'")
    ask.add_argument("--providers", choices=["mock", "configured"], default="mock")
    ask.add_argument("--config", default="config/providers.yaml", help="Provider config path")
    ask.add_argument("--degraded", action="store_true", help="Simulate primary provider outage")
    ask.add_argument(
        "--context-symbol",
        action="append",
        default=[],
        help="Optional symbol context for follow-up prompts such as 'is this breakdown dangerous?'",
    )
    ask.add_argument("--show-engine-path", action="store_true", help="Print the internal engine path used")
    ask.add_argument("--force-portfolio", action="store_true", help=argparse.SUPPRESS)

    portfolio = subparsers.add_parser("portfolio", help="Explicit local portfolio history commands")
    portfolio_subparsers = portfolio.add_subparsers(dest="portfolio_command", required=True)

    capture = portfolio_subparsers.add_parser("capture", help="Capture a local portfolio snapshot")
    capture.add_argument("--providers", choices=["mock", "configured"], default="mock")
    capture.add_argument("--config", default="config/providers.yaml", help="Provider config path")
    capture.add_argument(
        "--snapshot-kind",
        choices=[kind.value for kind in SnapshotKind],
        default=SnapshotKind.CAPTURE.value,
    )
    capture.add_argument("--review-note", help="Required note for review snapshots")
    capture.add_argument("--db-path", default=str(DEFAULT_PORTFOLIO_HISTORY_DB), help="Local SQLite history path")

    history = portfolio_subparsers.add_parser("history", help="List local portfolio snapshot metadata")
    history.add_argument("--db-path", default=str(DEFAULT_PORTFOLIO_HISTORY_DB), help="Local SQLite history path")
    history.add_argument("--limit", type=int, default=10, help="Maximum snapshots to list")
    history.add_argument("--verbose", action="store_true", help="Show version and ranking metadata")

    compare = portfolio_subparsers.add_parser("compare", help="Compare stored local portfolio snapshots")
    compare.add_argument("--db-path", default=str(DEFAULT_PORTFOLIO_HISTORY_DB), help="Local SQLite history path")
    compare.add_argument("--baseline", choices=["previous", "yesterday", "last-review"], default="previous")
    compare.add_argument("--current", choices=["latest"], default="latest")
    compare.add_argument("--scope", help="Local portfolio scope id")
    compare.add_argument("--verbose", action="store_true", help="Show compatibility details")

    trend = portfolio_subparsers.add_parser("trend", help="Format a PI-3 stored-history trend report")
    _add_pi3_history_options(trend)
    trend.add_argument("--days", type=_positive_int, default=7, help="Lookback days for stored snapshots")

    weekly = portfolio_subparsers.add_parser("weekly-summary", help="Format a PI-3 weekly summary report")
    _add_pi3_history_options(weekly)

    recurring = portfolio_subparsers.add_parser("recurring-risks", help="Format a PI-3 recurring-risk report")
    _add_pi3_history_options(recurring)
    recurring.add_argument("--days", type=_positive_int, default=30, help="Lookback days for stored snapshots")

    health_report = portfolio_subparsers.add_parser("health", help="Format a PI-3 latest stored health report")
    _add_pi3_history_options(health_report)

    review = portfolio_subparsers.add_parser("review", help="Format a PI-3 portfolio review report")
    _add_pi3_history_options(review)
    review.add_argument(
        "--baseline",
        choices=["previous", "yesterday", "last-review"],
        default="last-review",
    )

    ibkr = subparsers.add_parser("ibkr", help="Read-only local IBKR checks")
    ibkr_subparsers = ibkr.add_subparsers(dest="ibkr_command", required=True)

    health = ibkr_subparsers.add_parser("health", help="Check local IB Gateway connection health")
    _add_ibkr_options(health)

    account = ibkr_subparsers.add_parser("account-summary", help="Fetch read-only account summary")
    _add_ibkr_options(account)

    positions = ibkr_subparsers.add_parser("positions", help="Fetch read-only positions")
    _add_ibkr_options(positions)

    snapshot = ibkr_subparsers.add_parser("snapshot", help="Fetch read-only delayed symbol snapshot")
    snapshot.add_argument("symbol", help="Ticker symbol")
    _add_ibkr_options(snapshot)

    candles = ibkr_subparsers.add_parser("candles", help="Fetch read-only historical candles")
    candles.add_argument("symbol", help="Ticker symbol")
    candles.add_argument("--timeframe", default="5 mins", help="IBKR bar size, for example '5 mins'")
    candles.add_argument("--duration", default="1 D", help="IBKR duration, for example '1 D'")
    candles.add_argument("--regular-hours-only", action="store_true", help="Exclude extended-hours bars")
    candles.add_argument("--limit", type=int, default=5, help="Maximum candles to print")
    _add_ibkr_options(candles)
    return parser


def _add_pi3_history_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--db-path", default=str(DEFAULT_PORTFOLIO_HISTORY_DB), help="Local SQLite history path")
    parser.add_argument("--scope", default=DEFAULT_PORTFOLIO_SCOPE_ID, help="Local portfolio scope id")
    parser.add_argument("--verbose", action="store_true", help="Reserved for compatibility details")


def _positive_int(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("value must be at least 1")
    return parsed


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "analyze":
        request = AnalysisRequest(
            symbol=args.symbol,
            mode=AnalysisMode(args.mode),
            degraded=args.degraded,
        )
        result = (
            analyze_with_mocks(request)
            if args.providers == "mock"
            else analyze_with_configured_providers(
                request,
                config_path=args.config,
            )
        )
        print(format_analysis(result))
        return 0
    if args.command == "watchlist":
        symbols = tuple(symbol.upper() for symbol in args.symbols)
        summary = (
            watchlist_summary_with_mocks(symbols, degraded=args.degraded)
            if args.providers == "mock"
            else watchlist_summary_with_configured_providers(
                symbols,
                config_path=args.config,
                degraded=args.degraded,
            )
        )
        print(format_watchlist_summary(summary))
        return 0
    if args.command == "ask":
        result = run_interaction(
            " ".join(args.query),
            providers=args.providers,
            config_path=args.config,
            degraded=args.degraded,
            context_symbols=tuple(args.context_symbol),
            force_portfolio=args.force_portfolio,
        )
        print(result.output)
        if args.show_engine_path:
            print("")
            print("Engine path")
            for path in result.plan.engine_paths:
                print(path)
            print(f"Routing reason: {result.plan.reason}")
        return 0
    if args.command == "portfolio":
        return _handle_portfolio(args)
    if args.command == "ibkr":
        return _handle_ibkr(args)
    return 2


def _handle_portfolio(args: argparse.Namespace) -> int:
    if args.portfolio_command == "capture":
        return _handle_portfolio_capture(args)
    if args.portfolio_command == "history":
        return _handle_portfolio_history(args)
    if args.portfolio_command == "compare":
        return _handle_portfolio_compare(args)
    if args.portfolio_command == "trend":
        return _handle_portfolio_pi3_trend(args)
    if args.portfolio_command == "weekly-summary":
        return _handle_portfolio_pi3_weekly_summary(args)
    if args.portfolio_command == "recurring-risks":
        return _handle_portfolio_pi3_recurring_risks(args)
    if args.portfolio_command == "health":
        return _handle_portfolio_pi3_health(args)
    if args.portfolio_command == "review":
        return _handle_portfolio_pi3_review(args)
    return 2


def _handle_portfolio_capture(args: argparse.Namespace) -> int:
    router = (
        build_mock_router()
        if args.providers == "mock"
        else build_configured_router(config_path=args.config)
    )
    result = analyze_portfolio_with_router(PortfolioAnalysisRequest(), router)
    store = PortfolioHistoryStore(args.db_path)
    try:
        snapshot = build_portfolio_snapshot(
            result,
            snapshot_kind=SnapshotKind(args.snapshot_kind),
            review_note=args.review_note,
        )
        store.initialize_database()
        snapshot_id = store.insert_snapshot(snapshot)
    except PortfolioSnapshotCaptureError as exc:
        print(f"Portfolio snapshot capture failed: {exc}", file=sys.stderr)
        return 1
    except PortfolioHistoryStorageError as exc:
        print(f"Portfolio snapshot storage failed: {exc}", file=sys.stderr)
        return 1

    _print_portfolio_snapshot_capture(
        snapshot_id=snapshot_id,
        snapshot=snapshot,
        db_path=Path(args.db_path),
    )
    return 0


def _print_portfolio_snapshot_capture(*, snapshot_id: int, snapshot, db_path: Path) -> None:
    print("Portfolio snapshot captured")
    print(f"Snapshot id: {snapshot_id}")
    print(f"Snapshot kind: {snapshot.snapshot_kind.value}")
    print(f"Captured at UTC: {snapshot.captured_at_utc}")
    print(f"Captured at Israel: {snapshot.captured_at_israel}")
    print(f"Market date ET: {snapshot.market_date_et}")
    print(f"Market session: {snapshot.market_session}")
    print(f"Position count: {snapshot.position_count}")
    print(f"Ranking count: {len(snapshot.rankings)}")
    print(f"Database path: {db_path}")
    print("Local SQLite snapshot saved only.")


def _handle_portfolio_history(args: argparse.Namespace) -> int:
    db_path = Path(args.db_path)
    if not db_path.exists():
        print(f"No portfolio history found at {db_path}.")
        return 0

    store = PortfolioHistoryStore(db_path)
    try:
        metadata = store.list_snapshots_metadata()
        selected_metadata = metadata[: max(0, args.limit)]
        snapshots = [
            store.get_snapshot_by_id(item.snapshot_id)
            for item in selected_metadata
        ]
    except PortfolioHistoryStorageError as exc:
        print(f"Portfolio history read failed: {exc}", file=sys.stderr)
        return 1

    if not metadata:
        print(f"No snapshots captured yet in {db_path}.")
        return 0

    snapshots = [snapshot for snapshot in snapshots if snapshot is not None]
    _print_portfolio_history(
        snapshots=snapshots,
        db_path=db_path,
        limit=max(0, args.limit),
        verbose=args.verbose,
    )
    return 0


def _print_portfolio_history(*, snapshots, db_path: Path, limit: int, verbose: bool) -> None:
    print("Portfolio history")
    print(f"Database path: {db_path}")
    print(f"Snapshots shown: {len(snapshots)}")
    print(f"Limit: {limit}")
    print("ID | Kind | Captured Israel | Market date ET | Session | Scope | Positions | Rankings | Versions")
    for snapshot in snapshots:
        version = snapshot.version
        version_text = (
            f"schema={version.snapshot_schema_version}, "
            f"engine={version.engine_version}, "
            f"confidence={version.confidence_model_version}, "
            f"pi={version.pi_version}"
        )
        print(
            f"{snapshot.snapshot_id} | {snapshot.snapshot_kind.value} | "
            f"{snapshot.captured_at_israel} | {snapshot.market_date_et} | "
            f"{snapshot.market_session} | {snapshot.scope.portfolio_scope_id} | "
            f"{snapshot.position_count} | {len(snapshot.rankings)} | {version_text}"
        )
        if verbose:
            print(f"  Snapshot schema version: {version.snapshot_schema_version}")
            print(f"  Engine version: {version.engine_version}")
            print(f"  Confidence model version: {version.confidence_model_version}")
            print(f"  PI version: {version.pi_version}")
            if snapshot.review_note:
                print(f"  Review note: {snapshot.review_note}")
            print(f"  Ranking method/version: {_ranking_method_summary(snapshot.rankings)}")


def _ranking_method_summary(rankings) -> str:
    pairs = sorted({f"{ranking.ranking_method}@{ranking.ranking_version}" for ranking in rankings})
    return ", ".join(pairs) if pairs else "unavailable"


def _handle_portfolio_compare(args: argparse.Namespace) -> int:
    db_path = Path(args.db_path)
    if not db_path.exists():
        print(f"No portfolio history found at {db_path}.")
        return 0

    scope_id = args.scope or default_portfolio_scope().portfolio_scope_id
    request = PortfolioComparisonRequest(
        portfolio_scope_id=scope_id,
        baseline=_comparison_baseline_from_cli(args.baseline),
        current_snapshot_id=None,
    )
    store = PortfolioHistoryStore(db_path)
    try:
        result = compare_portfolio_history(store, request)
    except PortfolioHistoryStorageError as exc:
        print(f"Portfolio history comparison failed: {exc}", file=sys.stderr)
        return 1

    print(format_portfolio_comparison(result, verbose=args.verbose))
    return 0


def _handle_portfolio_pi3_trend(args: argparse.Namespace) -> int:
    code, snapshots = _load_pi3_snapshots(args)
    if code != 0 or not snapshots:
        return code
    request = _pi3_request(
        args.scope,
        PortfolioTrendWindowPolicy.LOOKBACK_DAYS,
        lookback_days=args.days,
    )
    window = select_trend_window(snapshots, request)
    result = compute_portfolio_trends(window)
    if not result.trend_available:
        print("trend-unavailable")
    print(format_pi3_trend_report(result))
    return 0


def _handle_portfolio_pi3_weekly_summary(args: argparse.Namespace) -> int:
    code, snapshots = _load_pi3_snapshots(args)
    if code != 0 or not snapshots:
        return code
    request = _pi3_request(args.scope, PortfolioTrendWindowPolicy.WEEK_TO_DATE)
    print(format_pi3_weekly_summary_report(build_weekly_portfolio_summary(snapshots, request)))
    return 0


def _handle_portfolio_pi3_recurring_risks(args: argparse.Namespace) -> int:
    code, snapshots = _load_pi3_snapshots(args)
    if code != 0 or not snapshots:
        return code
    request = _pi3_request(
        args.scope,
        PortfolioTrendWindowPolicy.LOOKBACK_DAYS,
        lookback_days=args.days,
    )
    window = select_trend_window(snapshots, request)
    result = compute_recurring_risks(window)
    if not result.recurrence_available:
        print("recurrence-unavailable")
    print(format_pi3_recurring_risk_report(result))
    return 0


def _handle_portfolio_pi3_health(args: argparse.Namespace) -> int:
    code, snapshots = _load_pi3_snapshots(args)
    if code != 0 or not snapshots:
        return code
    latest = _latest_snapshot(snapshots)
    print(format_pi3_health_report(score_portfolio_health(latest), snapshot=latest))
    return 0


def _handle_portfolio_pi3_review(args: argparse.Namespace) -> int:
    code, snapshots = _load_pi3_snapshots(args)
    if code != 0 or not snapshots:
        return code
    request = _pi3_request(args.scope, PortfolioTrendWindowPolicy.ALL_AVAILABLE)
    if args.baseline == "last-review":
        result = build_review_assistant(
            snapshots,
            request,
            workflow=PortfolioReviewWorkflow.LAST_REVIEW,
        )
    else:
        result = _build_relative_pi3_review(snapshots, request, args.baseline)
    print(format_pi3_review_assistant_report(result))
    return 0


def _build_relative_pi3_review(snapshots, request: PortfolioPI3Request, baseline: str):
    ordered = sorted(
        snapshots,
        key=lambda snapshot: (
            snapshot.captured_at_utc,
            snapshot.snapshot_id if snapshot.snapshot_id is not None else -1,
        ),
    )
    current = ordered[-1]
    baseline_snapshot = None
    if baseline == "previous" and len(ordered) >= 2:
        baseline_snapshot = ordered[-2]
    elif baseline == "yesterday":
        target_date = previous_us_market_date(current.market_date_et)
        candidates = [snapshot for snapshot in ordered[:-1] if snapshot.market_date_et == target_date]
        baseline_snapshot = candidates[-1] if candidates else None

    workflow = (
        PortfolioReviewWorkflow.PREVIOUS
        if baseline == "previous"
        else PortfolioReviewWorkflow.YESTERDAY
    )
    if baseline_snapshot is None:
        current_copy = replace(current, snapshot_kind=SnapshotKind.CAPTURE, review_note=None)
        unavailable = build_review_assistant(
            (current_copy,),
            replace(request, current_snapshot_id=current.snapshot_id),
            workflow=PortfolioReviewWorkflow.LAST_REVIEW,
        )
        return replace(
            unavailable,
            workflow=workflow,
            review_scope=baseline,
            requires_review_snapshot=False,
            limitations=(
                *unavailable.limitations,
                f"No stored {baseline} baseline snapshot is available.",
            ),
        )

    baseline_copy = replace(
        baseline_snapshot,
        snapshot_kind=SnapshotKind.REVIEW,
        review_note=f"in-memory {baseline} baseline",
    )
    current_copy = replace(current, snapshot_kind=SnapshotKind.CAPTURE, review_note=None)
    result = build_review_assistant(
        (baseline_copy, current_copy),
        replace(request, current_snapshot_id=current.snapshot_id),
        workflow=PortfolioReviewWorkflow.LAST_REVIEW,
    )
    return replace(
        result,
        workflow=workflow,
        review_scope=baseline,
        baseline_review_snapshot_id=baseline_snapshot.snapshot_id,
        limitations=(
            *result.limitations,
            f"Review baseline selected from the stored {baseline} snapshot.",
        ),
    )


def _load_pi3_snapshots(args: argparse.Namespace):
    db_path = Path(args.db_path)
    if not db_path.exists():
        print(f"history-unavailable: No portfolio history found at {db_path}.")
        return 0, ()

    store = PortfolioHistoryStore(db_path)
    try:
        metadata = store.list_snapshots_metadata(args.scope)
        snapshots = tuple(
            snapshot
            for snapshot in (store.get_snapshot_by_id(item.snapshot_id) for item in metadata)
            if snapshot is not None
        )
    except PortfolioHistoryStorageError as exc:
        print(f"Portfolio history read failed: {exc}", file=sys.stderr)
        return 1, ()

    if not snapshots:
        print(f"history-unavailable: No snapshots found for scope {args.scope} in {db_path}.")
    return 0, snapshots


def _pi3_request(
    scope_id: str,
    policy: PortfolioTrendWindowPolicy,
    *,
    lookback_days: int = 7,
) -> PortfolioPI3Request:
    return PortfolioPI3Request(
        portfolio_scope_id=scope_id,
        window=PortfolioTrendWindowRequest(policy=policy, lookback_days=lookback_days),
    )


def _latest_snapshot(snapshots):
    return sorted(
        snapshots,
        key=lambda snapshot: (
            snapshot.captured_at_utc,
            snapshot.snapshot_id if snapshot.snapshot_id is not None else -1,
        ),
    )[-1]


def _comparison_baseline_from_cli(value: str) -> PortfolioComparisonBaseline:
    if value == "last-review":
        return PortfolioComparisonBaseline.LAST_REVIEW
    return PortfolioComparisonBaseline(value)


def _add_ibkr_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config", default="config/providers.yaml", help="Provider config path")
    parser.add_argument("--host", help="Override IBKR host; localhost only")
    parser.add_argument("--port", type=int, help="Override IBKR port")
    parser.add_argument("--client-id", type=int, help="Override IBKR client id")
    parser.add_argument("--timeout", type=float, help="Override timeout in seconds")
    parser.add_argument(
        "--market-data-type",
        choices=["realtime", "delayed", "frozen", "delayed_frozen"],
        help="Override IBKR market data mode for quote requests",
    )


def _handle_ibkr(args: argparse.Namespace) -> int:
    provider = IbkrProvider(_ibkr_config_from_args(args))
    router = DataRouter(
        quote_providers=[provider],
        news_providers=[],
        portfolio_provider=provider,
        candle_providers=[provider],
        account_provider=provider,
        health_provider=provider,
    )
    if args.ibkr_command == "health":
        _print_health(router.check_health())
        return 0
    if args.ibkr_command == "account-summary":
        _print_account_summary(router.get_account_summary())
        return 0
    if args.ibkr_command == "positions":
        _print_positions(router.get_positions())
        return 0
    if args.ibkr_command == "snapshot":
        _print_quote(router.get_quote(args.symbol))
        return 0
    if args.ibkr_command == "candles":
        _print_candles(
            router.get_candles(
                args.symbol,
                timeframe=args.timeframe,
                duration=args.duration,
                extended_hours=not args.regular_hours_only,
            ),
            limit=args.limit,
        )
        return 0
    return 2


def _ibkr_config_from_args(args: argparse.Namespace):
    config = load_ibkr_config(args.config)
    updates = {}
    if args.host:
        updates["host"] = args.host
    if args.port:
        updates["port"] = args.port
    if args.client_id:
        updates["client_id"] = args.client_id
    if args.timeout:
        updates["timeout_seconds"] = args.timeout
    if args.market_data_type:
        updates["market_data_type"] = args.market_data_type
    return replace(config, **updates)


def _print_common(result: ProviderResult[object]) -> None:
    status = "available" if result.available else "unavailable"
    print(f"Provider: {result.provider}")
    print(f"Status: {status}")
    print(f"Freshness: {result.freshness.value}")
    print(f"Timestamp Israel: {format_israel_time(result.timestamp)}")
    print(f"Latency ms: {result.latency_ms}")
    print(f"Cached: {str(result.cached).lower()}")
    print(f"Confidence impact: {result.confidence_impact}")
    if result.errors:
        print(f"Errors: {'; '.join(result.errors)}")


def _print_health(result: ProviderResult[ProviderHealth]) -> None:
    print("IBKR health")
    _print_common(result)
    if result.data:
        print(f"OK: {str(result.data.ok).lower()}")
        print(f"Message: {result.data.message}")


def _print_account_summary(result: ProviderResult[AccountSummary]) -> None:
    print("IBKR account summary")
    _print_common(result)
    if result.data:
        print(f"Account: {result.data.account or 'unknown'}")
        for key, value in sorted(result.data.values.items()):
            print(f"{key}: {value}")


def _print_positions(result: ProviderResult[list[Position]]) -> None:
    print("IBKR positions")
    _print_common(result)
    if result.data is not None:
        if not result.data:
            print("Positions: none")
        for position in result.data:
            print(
                f"{position.symbol}: quantity={position.quantity:g}, "
                f"average_cost={position.average_cost:.2f}, "
                f"market_value={position.market_value:.2f}, "
                f"unrealized_pnl={position.unrealized_pnl:.2f}"
            )


def _print_quote(result: ProviderResult[Quote]) -> None:
    print("IBKR quote")
    _print_common(result)
    if result.data:
        print(f"Symbol: {result.data.symbol}")
        print(f"Last: {result.data.last:.4f}")
        print(f"Volume: {result.data.volume if result.data.volume is not None else 'unavailable'}")
        print(f"Extended hours available: {str(result.data.extended_hours_available).lower()}")


def _print_candles(result: ProviderResult[list[Candle]], *, limit: int) -> None:
    print("IBKR historical candles")
    _print_common(result)
    if result.data is not None:
        print(f"Candle count: {len(result.data)}")
        for candle in result.data[: max(0, limit)]:
            print(
                f"{format_israel_time(candle.timestamp)}: open={candle.open:.4f}, high={candle.high:.4f}, "
                f"low={candle.low:.4f}, close={candle.close:.4f}, volume={candle.volume}"
            )


if __name__ == "__main__":
    raise SystemExit(main())
