"""Minimal stdio MCP server for the market workstation ask flow."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO

JSON = dict[str, Any]
Runner = Callable[..., subprocess.CompletedProcess[str]]

PROTOCOL_VERSION = "2025-06-18"
SERVER_NAME = "ai-market-workstation"
SERVER_VERSION = "0.1.0"
REPO_ROOT = Path(os.environ.get("AI_MARKET_WORKSTATION_ROOT", Path(__file__).resolve().parents[2]))
PYTHON = Path(os.environ.get("AI_MARKET_WORKSTATION_PYTHON", REPO_ROOT / ".venv" / "bin" / "python"))
DEFAULT_CONFIG = REPO_ROOT / "config" / "providers.yaml"
DEFAULT_PROVIDERS = "configured"
DEFAULT_PORTFOLIO_QUESTION = "What is my biggest risk right now?"
TOOL_NAMES_IN_ORDER = (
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
TOOL_NAMES = frozenset(TOOL_NAMES_IN_ORDER)
TOOL_TIMEOUT_SECONDS = int(os.environ.get("AI_MARKET_MCP_TIMEOUT", "120"))
MAX_QUESTION_LENGTH = 1200
MAX_REVIEW_NOTE_LENGTH = 500
MAX_HISTORY_LIMIT = 100
MAX_PI3_DAYS = 3650
SNAPSHOT_KINDS = frozenset({"capture", "review", "manual_validation"})
COMPARISON_BASELINES = frozenset({"previous", "yesterday", "last-review"})
PI3_REVIEW_BASELINES = frozenset({"previous", "yesterday", "last-review"})
CONTEXT_SYMBOL_RE = re.compile(r"^[A-Za-z][A-Za-z0-9.\-]{0,14}$")


@dataclass(frozen=True)
class ToolResponse:
    text: str
    is_error: bool = False

    def to_mcp_result(self) -> JSON:
        return {
            "content": [{"type": "text", "text": self.text}],
            "isError": self.is_error,
        }


def main() -> int:
    serve_stdio(sys.stdin, sys.stdout)
    return 0


def serve_stdio(stdin: TextIO, stdout: TextIO) -> None:
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        response = handle_json_line(line)
        if response is None:
            continue
        stdout.write(json.dumps(response, separators=(",", ":")) + "\n")
        stdout.flush()


def handle_json_line(line: str, *, runner: Runner = subprocess.run) -> JSON | None:
    try:
        message = json.loads(line)
    except json.JSONDecodeError:
        return _error_response(None, -32700, "Parse error")
    return handle_message(message, runner=runner)


def handle_message(message: JSON, *, runner: Runner = subprocess.run) -> JSON | None:
    request_id = message.get("id")
    method = message.get("method")

    if not method:
        return _error_response(request_id, -32600, "Invalid request")

    if method == "notifications/initialized":
        return None

    if "id" not in message:
        return None

    if method == "initialize":
        return _success_response(request_id, initialize_result(message.get("params", {})))
    if method == "ping":
        return _success_response(request_id, {})
    if method == "tools/list":
        return _success_response(request_id, {"tools": tool_definitions()})
    if method == "tools/call":
        return _handle_tools_call(request_id, message.get("params", {}), runner=runner)

    return _error_response(request_id, -32601, f"Method not found: {method}")


def initialize_result(params: Any) -> JSON:
    protocol_version = PROTOCOL_VERSION
    if isinstance(params, Mapping):
        requested = params.get("protocolVersion")
        if isinstance(requested, str) and requested:
            protocol_version = requested

    return {
        "protocolVersion": protocol_version,
        "capabilities": {"tools": {"listChanged": False}},
        "serverInfo": {
            "name": SERVER_NAME,
            "title": "AI Market Workstation",
            "version": SERVER_VERSION,
        },
        "instructions": (
            "Use these read-only tools for stock, ticker, portfolio, position, PnL, "
            "premarket, after-hours, quote, candle, and IBKR workstation questions. "
            "The tools call the existing ask/interaction flow; preserve the returned "
            "Israel time, freshness, confidence, limitations, and advisory-only language. "
            "Do not invent conclusions outside tool output."
        ),
    }


def tool_definitions() -> list[JSON]:
    return [
        {
            "name": "ask_market",
            "title": "Ask Market Workstation",
            "description": (
                "Ask the local AI Market Workstation a read-only market question. "
                "Uses the completed question-aware ask flow for symbol analysis, "
                "setup reads, multi-symbol comparison, portfolio current state, "
                "stored change, review, health, recurring-risk, and session questions. "
                "The result is the workstation output and must remain the source of truth."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "question": {
                        "type": "string",
                        "description": "The user's market question.",
                        "minLength": 1,
                        "maxLength": MAX_QUESTION_LENGTH,
                    },
                    "context_symbol": {
                        "type": "string",
                        "description": "Optional ticker context for follow-up prompts such as 'this' or 'it'.",
                    },
                },
                "required": ["question"],
                "additionalProperties": False,
            },
        },
        {
            "name": "portfolio_briefing",
            "title": "Portfolio Briefing",
            "description": (
                "Run a read-only portfolio question through the same completed question-aware "
                "workstation ask flow as ask_market. It handles current portfolio reads, "
                "Today change questions, stored portfolio history, review, health, recurrence, "
                "weekly summaries, premarket, after-hours, and extended-hours questions."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "question": {
                        "type": "string",
                        "description": (
                            "Optional portfolio-level question. Defaults to "
                            "'What is my biggest risk right now?' when omitted."
                        ),
                        "minLength": 1,
                        "maxLength": MAX_QUESTION_LENGTH,
                    },
                },
                "additionalProperties": False,
            },
        },
        {
            "name": "capture_portfolio_snapshot",
            "title": "Capture Portfolio Snapshot",
            "description": (
                "Capture a local portfolio history snapshot through the existing portfolio capture CLI. "
                "Uses configured providers and writes only to the local SQLite history DB. "
                "Returns snapshot id, timestamps, market date ET, position count, ranking count, and DB path."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "snapshot_kind": {
                        "type": "string",
                        "enum": sorted(SNAPSHOT_KINDS),
                        "description": "Optional snapshot kind. Defaults to capture.",
                    },
                    "review_note": {
                        "type": "string",
                        "description": "Optional local review note for review snapshots.",
                        "maxLength": MAX_REVIEW_NOTE_LENGTH,
                    },
                },
                "additionalProperties": False,
            },
        },
        {
            "name": "portfolio_history_status",
            "title": "Portfolio History Status",
            "description": (
                "Show local portfolio history metadata through the existing portfolio history CLI. "
                "Read-only local SQLite DB access; does not capture a new snapshot."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "limit": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": MAX_HISTORY_LIMIT,
                        "description": "Optional maximum number of snapshot metadata rows to show.",
                    },
                    "verbose": {
                        "type": "boolean",
                        "description": "Include version and review-note metadata when true.",
                    },
                },
                "additionalProperties": False,
            },
        },
        {
            "name": "portfolio_change_briefing",
            "title": "Portfolio Change Briefing",
            "description": (
                "Compare stored local portfolio snapshots through the existing portfolio compare CLI. "
                "Use for yesterday, previous snapshot, and last-review portfolio change questions. "
                "Read-only local SQLite DB access and fail-closed when no baseline exists."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "baseline": {
                        "type": "string",
                        "enum": sorted(COMPARISON_BASELINES),
                        "description": "Optional comparison baseline. Defaults to previous.",
                    },
                },
                "additionalProperties": False,
            },
        },
        {
            "name": "portfolio_trend_briefing",
            "title": "Portfolio Trend Briefing",
            "description": (
                "Run the existing portfolio trend CLI using stored snapshots only. "
                "Read-only local SQLite access. No implicit snapshot capture. "
                "No broker/provider calls. No trading, order, or action-plan output."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "days": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": MAX_PI3_DAYS,
                        "description": "Optional stored-history lookback in days. Defaults to 7.",
                    },
                },
                "additionalProperties": False,
            },
        },
        {
            "name": "portfolio_weekly_summary",
            "title": "Portfolio Weekly Summary",
            "description": (
                "Run the existing weekly portfolio summary CLI using stored snapshots only. "
                "Read-only local SQLite access. No implicit snapshot capture. "
                "No broker/provider calls. No trading, order, or action-plan output."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        },
        {
            "name": "portfolio_recurring_risks",
            "title": "Portfolio Recurring Risks",
            "description": (
                "Run the existing recurring-risk CLI using stored snapshots only. "
                "Read-only local SQLite access. No implicit snapshot capture. "
                "No broker/provider calls. No trading, order, or action-plan output."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "days": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": MAX_PI3_DAYS,
                        "description": "Optional stored-history lookback in days. Defaults to 30.",
                    },
                },
                "additionalProperties": False,
            },
        },
        {
            "name": "portfolio_health_briefing",
            "title": "Portfolio Health Briefing",
            "description": (
                "Run the existing portfolio health CLI using stored snapshots only. "
                "Read-only local SQLite access. No implicit snapshot capture. "
                "No broker/provider calls. No trading, order, or action-plan output."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        },
        {
            "name": "portfolio_review_briefing",
            "title": "Portfolio Review Briefing",
            "description": (
                "Run the existing portfolio review CLI using stored snapshots only. "
                "Read-only local SQLite access. No implicit snapshot capture. "
                "No broker/provider calls. No trading, order, or action-plan output."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "baseline": {
                        "type": "string",
                        "enum": sorted(PI3_REVIEW_BASELINES),
                        "description": "Optional review baseline. Defaults to last-review.",
                    },
                },
                "additionalProperties": False,
            },
        },
        {
            "name": "check_positions",
            "title": "Check Portfolio Positions",
            "description": (
                "Check the raw current broker position list through the existing workstation ask flow. "
                "Use for holdings, positions, market value, average cost, and PnL inventory questions."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        },
        {
            "name": "market_health",
            "title": "Market Workstation Health",
            "description": (
                "Run a read-only smoke check through the existing ask flow and return whether "
                "the workstation tool path is reachable. This does not call provider APIs directly."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        },
    ]


def call_tool(name: str, arguments: Mapping[str, Any] | None, *, runner: Runner = subprocess.run) -> ToolResponse:
    args = arguments or {}
    if name == "ask_market":
        question = args.get("question")
        context_symbol = args.get("context_symbol")
        return ask_market(question, context_symbol=context_symbol, runner=runner)
    if name == "portfolio_briefing":
        return portfolio_briefing(args.get("question"), runner=runner)
    if name == "capture_portfolio_snapshot":
        return capture_portfolio_snapshot(
            snapshot_kind=args.get("snapshot_kind"),
            review_note=args.get("review_note"),
            runner=runner,
        )
    if name == "portfolio_history_status":
        return portfolio_history_status(
            limit=args.get("limit"),
            verbose=args.get("verbose"),
            runner=runner,
        )
    if name == "portfolio_change_briefing":
        return portfolio_change_briefing(args.get("baseline"), runner=runner)
    if name == "portfolio_trend_briefing":
        return portfolio_trend_briefing(args.get("days"), runner=runner)
    if name == "portfolio_weekly_summary":
        return portfolio_weekly_summary(runner=runner)
    if name == "portfolio_recurring_risks":
        return portfolio_recurring_risks(args.get("days"), runner=runner)
    if name == "portfolio_health_briefing":
        return portfolio_health_briefing(runner=runner)
    if name == "portfolio_review_briefing":
        return portfolio_review_briefing(args.get("baseline"), runner=runner)
    if name == "check_positions":
        return check_positions(runner=runner)
    if name == "market_health":
        return market_health(runner=runner)
    return ToolResponse(f"Unknown tool: {name}", is_error=True)


def ask_market(question: Any, *, context_symbol: Any = None, runner: Runner = subprocess.run) -> ToolResponse:
    clean_question = _validate_question(question)
    if isinstance(clean_question, ToolResponse):
        return clean_question

    clean_context = _validate_context_symbol(context_symbol)
    if isinstance(clean_context, ToolResponse):
        return clean_context

    if runner is subprocess.run:
        return _run_in_process_ask(clean_question, context_symbol=clean_context)

    command = build_ask_command(clean_question, context_symbol=clean_context)
    return _run_existing_ask(command, runner=runner)


def check_positions(*, runner: Runner = subprocess.run) -> ToolResponse:
    command = build_ask_command("Check my positions")
    return _run_existing_ask(command, runner=runner)


def portfolio_briefing(question: Any = None, *, runner: Runner = subprocess.run) -> ToolResponse:
    if question is None:
        clean_question = DEFAULT_PORTFOLIO_QUESTION
    else:
        clean_question = _validate_question(question, tool_name="portfolio_briefing")
        if isinstance(clean_question, ToolResponse):
            return clean_question

    if runner is subprocess.run:
        return _run_in_process_ask(clean_question)

    command = build_ask_command(clean_question)
    return _run_existing_ask(command, runner=runner)


def capture_portfolio_snapshot(
    snapshot_kind: Any = None,
    review_note: Any = None,
    *,
    runner: Runner = subprocess.run,
) -> ToolResponse:
    clean_kind = _validate_snapshot_kind(snapshot_kind)
    if isinstance(clean_kind, ToolResponse):
        return clean_kind

    clean_note = _validate_review_note(review_note)
    if isinstance(clean_note, ToolResponse):
        return clean_note

    command = build_portfolio_capture_command(clean_kind, review_note=clean_note)
    return _run_existing_portfolio_cli(command, runner=runner)


def portfolio_history_status(
    limit: Any = None,
    verbose: Any = None,
    *,
    runner: Runner = subprocess.run,
) -> ToolResponse:
    clean_limit = _validate_history_limit(limit)
    if isinstance(clean_limit, ToolResponse):
        return clean_limit

    clean_verbose = _validate_bool(verbose, field_name="verbose")
    if isinstance(clean_verbose, ToolResponse):
        return clean_verbose

    command = build_portfolio_history_command(limit=clean_limit, verbose=clean_verbose)
    return _run_existing_portfolio_cli(command, runner=runner)


def portfolio_change_briefing(baseline: Any = None, *, runner: Runner = subprocess.run) -> ToolResponse:
    clean_baseline = _validate_comparison_baseline(baseline)
    if isinstance(clean_baseline, ToolResponse):
        return clean_baseline

    command = build_portfolio_compare_command(clean_baseline)
    return _run_existing_portfolio_cli(command, runner=runner)


def portfolio_trend_briefing(days: Any = None, *, runner: Runner = subprocess.run) -> ToolResponse:
    clean_days = _validate_pi3_days(days, default=7)
    if isinstance(clean_days, ToolResponse):
        return clean_days
    return _run_existing_portfolio_cli(
        build_pi3_portfolio_command("trend", days=clean_days),
        runner=runner,
    )


def portfolio_weekly_summary(*, runner: Runner = subprocess.run) -> ToolResponse:
    return _run_existing_portfolio_cli(
        build_pi3_portfolio_command("weekly-summary"),
        runner=runner,
    )


def portfolio_recurring_risks(days: Any = None, *, runner: Runner = subprocess.run) -> ToolResponse:
    clean_days = _validate_pi3_days(days, default=30)
    if isinstance(clean_days, ToolResponse):
        return clean_days
    return _run_existing_portfolio_cli(
        build_pi3_portfolio_command("recurring-risks", days=clean_days),
        runner=runner,
    )


def portfolio_health_briefing(*, runner: Runner = subprocess.run) -> ToolResponse:
    return _run_existing_portfolio_cli(
        build_pi3_portfolio_command("health"),
        runner=runner,
    )


def portfolio_review_briefing(
    baseline: Any = None,
    *,
    runner: Runner = subprocess.run,
) -> ToolResponse:
    clean_baseline = _validate_pi3_review_baseline(baseline)
    if isinstance(clean_baseline, ToolResponse):
        return clean_baseline
    return _run_existing_portfolio_cli(
        build_pi3_portfolio_command("review", baseline=clean_baseline),
        runner=runner,
    )


def market_health(*, runner: Runner = subprocess.run) -> ToolResponse:
    command = build_ask_command("Check my positions", show_engine_path=True)
    result = _run_existing_ask(command, runner=runner)
    prefix = (
        "Market workstation MCP path checked through the existing ask/interaction flow.\n"
        "No direct provider calls were made by the MCP server.\n\n"
    )
    return ToolResponse(prefix + result.text, is_error=result.is_error)


def build_ask_command(
    question: str,
    *,
    context_symbol: str | None = None,
    show_engine_path: bool = False,
    force_portfolio: bool = False,
) -> list[str]:
    providers = os.environ.get("MARKET_PROVIDERS", DEFAULT_PROVIDERS)
    if providers not in {"configured", "mock"}:
        providers = DEFAULT_PROVIDERS

    config_path = os.environ.get("MARKET_CONFIG", str(DEFAULT_CONFIG))
    command = [
        str(PYTHON),
        "-m",
        "ai_market_workstation.cli",
        "ask",
        question,
        "--providers",
        providers,
        "--config",
        config_path,
    ]
    if force_portfolio:
        command.append("--force-portfolio")
    if context_symbol:
        command.extend(["--context-symbol", context_symbol])
    if show_engine_path:
        command.append("--show-engine-path")
    return command


def build_portfolio_capture_command(snapshot_kind: str, *, review_note: str | None = None) -> list[str]:
    config_path = os.environ.get("MARKET_CONFIG", str(DEFAULT_CONFIG))
    command = [
        str(PYTHON),
        "-m",
        "ai_market_workstation.cli",
        "portfolio",
        "capture",
        "--providers",
        "configured",
        "--config",
        config_path,
        "--snapshot-kind",
        snapshot_kind,
    ]
    if review_note:
        command.extend(["--review-note", review_note])
    return command


def build_portfolio_history_command(*, limit: int | None = None, verbose: bool = False) -> list[str]:
    command = [
        str(PYTHON),
        "-m",
        "ai_market_workstation.cli",
        "portfolio",
        "history",
    ]
    if limit is not None:
        command.extend(["--limit", str(limit)])
    if verbose:
        command.append("--verbose")
    return command


def build_portfolio_compare_command(baseline: str) -> list[str]:
    return [
        str(PYTHON),
        "-m",
        "ai_market_workstation.cli",
        "portfolio",
        "compare",
        "--baseline",
        baseline,
    ]


def build_pi3_portfolio_command(
    command_name: str,
    *,
    days: int | None = None,
    baseline: str | None = None,
) -> list[str]:
    command = [
        str(PYTHON),
        "-m",
        "ai_market_workstation.cli",
        "portfolio",
        command_name,
    ]
    if days is not None:
        command.extend(["--days", str(days)])
    if baseline is not None:
        command.extend(["--baseline", baseline])
    return command


def _run_existing_ask(command: Sequence[str], *, runner: Runner = subprocess.run) -> ToolResponse:
    return _run_existing_cli(command, flow_name="Market workstation ask flow", runner=runner)


def _run_in_process_ask(
    question: str,
    *,
    context_symbol: str | None = None,
) -> ToolResponse:
    """Run the same ask flow in-process so warm Today/Event context survives MCP calls."""

    providers = os.environ.get("MARKET_PROVIDERS", DEFAULT_PROVIDERS)
    if providers not in {"configured", "mock"}:
        providers = DEFAULT_PROVIDERS
    config_path = os.environ.get("MARKET_CONFIG", str(DEFAULT_CONFIG))

    try:
        from ai_market_workstation.interaction import run_interaction

        result = run_interaction(
            question,
            providers=providers,
            config_path=config_path,
            context_symbols=(context_symbol,) if context_symbol else (),
        )
    except Exception as exc:  # pragma: no cover - exact provider failures vary.
        return ToolResponse(
            f"Market workstation ask flow could not complete: {exc}",
            is_error=True,
        )
    return ToolResponse(result.output)


def _run_existing_portfolio_cli(command: Sequence[str], *, runner: Runner = subprocess.run) -> ToolResponse:
    return _run_existing_cli(command, flow_name="Market workstation portfolio CLI", runner=runner)


def _run_existing_cli(
    command: Sequence[str],
    *,
    flow_name: str,
    runner: Runner = subprocess.run,
) -> ToolResponse:
    if not REPO_ROOT.is_dir():
        return ToolResponse(f"Repository not found at {REPO_ROOT}.", is_error=True)
    if not PYTHON.is_file():
        return ToolResponse(f"Project venv Python not found at {PYTHON}.", is_error=True)

    try:
        completed = runner(
            list(command),
            cwd=str(REPO_ROOT),
            text=True,
            capture_output=True,
            timeout=TOOL_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return ToolResponse(
            f"{flow_name} timed out after {TOOL_TIMEOUT_SECONDS} seconds.",
            is_error=True,
        )
    except OSError as exc:
        return ToolResponse(f"{flow_name} could not start: {exc}", is_error=True)

    output = _combine_process_output(completed.stdout, completed.stderr)
    if completed.returncode != 0:
        if not output:
            output = f"{flow_name} exited with code {completed.returncode}."
        return ToolResponse(output, is_error=True)
    return ToolResponse(output or f"{flow_name} completed with no output.")


def _validate_question(question: Any, *, tool_name: str = "ask_market") -> str | ToolResponse:
    if not isinstance(question, str):
        return ToolResponse(f"{tool_name} requires a string question.", is_error=True)
    clean_question = question.strip()
    if not clean_question:
        return ToolResponse(f"{tool_name} requires a non-empty question.", is_error=True)
    if len(clean_question) > MAX_QUESTION_LENGTH:
        return ToolResponse(
            f"{tool_name} question is too long; maximum length is {MAX_QUESTION_LENGTH} characters.",
            is_error=True,
        )
    return clean_question


def _validate_context_symbol(context_symbol: Any) -> str | None | ToolResponse:
    if context_symbol in (None, ""):
        return None
    if not isinstance(context_symbol, str):
        return ToolResponse("context_symbol must be a string when provided.", is_error=True)
    symbol = context_symbol.strip().upper()
    if not CONTEXT_SYMBOL_RE.match(symbol):
        return ToolResponse("context_symbol must look like a ticker symbol.", is_error=True)
    return symbol


def _validate_snapshot_kind(snapshot_kind: Any) -> str | ToolResponse:
    if snapshot_kind in (None, ""):
        return "capture"
    if not isinstance(snapshot_kind, str):
        return ToolResponse("snapshot_kind must be a string when provided.", is_error=True)
    clean_kind = snapshot_kind.strip()
    if clean_kind not in SNAPSHOT_KINDS:
        return ToolResponse(
            "snapshot_kind must be one of: capture, manual_validation, review.",
            is_error=True,
        )
    return clean_kind


def _validate_review_note(review_note: Any) -> str | None | ToolResponse:
    if review_note in (None, ""):
        return None
    if not isinstance(review_note, str):
        return ToolResponse("review_note must be a string when provided.", is_error=True)
    clean_note = review_note.strip()
    if len(clean_note) > MAX_REVIEW_NOTE_LENGTH:
        return ToolResponse(
            f"review_note is too long; maximum length is {MAX_REVIEW_NOTE_LENGTH} characters.",
            is_error=True,
        )
    return clean_note or None


def _validate_history_limit(limit: Any) -> int | None | ToolResponse:
    if limit in (None, ""):
        return None
    if isinstance(limit, bool) or not isinstance(limit, int):
        return ToolResponse("limit must be an integer when provided.", is_error=True)
    if limit < 1 or limit > MAX_HISTORY_LIMIT:
        return ToolResponse(f"limit must be between 1 and {MAX_HISTORY_LIMIT}.", is_error=True)
    return limit


def _validate_bool(value: Any, *, field_name: str) -> bool | ToolResponse:
    if value in (None, ""):
        return False
    if not isinstance(value, bool):
        return ToolResponse(f"{field_name} must be a boolean when provided.", is_error=True)
    return value


def _validate_comparison_baseline(baseline: Any) -> str | ToolResponse:
    if baseline in (None, ""):
        return "previous"
    if not isinstance(baseline, str):
        return ToolResponse("baseline must be a string when provided.", is_error=True)
    clean_baseline = baseline.strip()
    if clean_baseline not in COMPARISON_BASELINES:
        return ToolResponse(
            "baseline must be one of: last-review, previous, yesterday.",
            is_error=True,
        )
    return clean_baseline


def _validate_pi3_days(days: Any, *, default: int) -> int | ToolResponse:
    if days in (None, ""):
        return default
    if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= MAX_PI3_DAYS:
        return ToolResponse(
            f"days must be an integer between 1 and {MAX_PI3_DAYS}.",
            is_error=True,
        )
    return days


def _validate_pi3_review_baseline(baseline: Any) -> str | ToolResponse:
    if baseline in (None, ""):
        return "last-review"
    if not isinstance(baseline, str):
        return ToolResponse("baseline must be a string when provided.", is_error=True)
    clean_baseline = baseline.strip()
    if clean_baseline not in PI3_REVIEW_BASELINES:
        return ToolResponse(
            "baseline must be one of: last-review, previous, yesterday.",
            is_error=True,
        )
    return clean_baseline


def _combine_process_output(stdout: str | None, stderr: str | None) -> str:
    parts = [part.strip() for part in (stdout, stderr) if part and part.strip()]
    return "\n\n".join(parts)


def _handle_tools_call(request_id: Any, params: Any, *, runner: Runner = subprocess.run) -> JSON:
    if not isinstance(params, Mapping):
        return _error_response(request_id, -32602, "tools/call params must be an object")

    name = params.get("name")
    if not isinstance(name, str) or not name:
        return _error_response(request_id, -32602, "tools/call requires a tool name")
    if name not in TOOL_NAMES:
        return _error_response(request_id, -32602, f"Unknown tool: {name}")

    arguments = params.get("arguments", {})
    if not isinstance(arguments, Mapping):
        return _error_response(request_id, -32602, "tools/call arguments must be an object")

    result = call_tool(name, arguments, runner=runner)
    return _success_response(request_id, result.to_mcp_result())


def _success_response(request_id: Any, result: JSON) -> JSON:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _error_response(request_id: Any, code: int, message: str) -> JSON:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


if __name__ == "__main__":
    raise SystemExit(main())
