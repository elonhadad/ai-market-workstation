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
TOOL_NAMES = frozenset({"ask_market", "portfolio_briefing", "check_positions", "market_health"})
TOOL_TIMEOUT_SECONDS = int(os.environ.get("AI_MARKET_MCP_TIMEOUT", "120"))
MAX_QUESTION_LENGTH = 1200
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
                "Use for stock/ticker analysis, current market, premarket, after-hours, "
                "quote, candle, symbol risk, and catalyst questions. The result is the engine "
                "output and must remain the source of truth."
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
                "Run a read-only PI-1 portfolio briefing through the existing workstation ask flow. "
                "Use for portfolio-level risk, ranking, strength, weakness, support proximity, "
                "attention-first, and what-changed questions. This returns engine output and "
                "does not call providers directly."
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

    command = build_ask_command(clean_question, force_portfolio=True)
    return _run_existing_ask(command, runner=runner)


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


def _run_existing_ask(command: Sequence[str], *, runner: Runner = subprocess.run) -> ToolResponse:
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
            f"Market workstation ask flow timed out after {TOOL_TIMEOUT_SECONDS} seconds.",
            is_error=True,
        )
    except OSError as exc:
        return ToolResponse(f"Market workstation ask flow could not start: {exc}", is_error=True)

    output = _combine_process_output(completed.stdout, completed.stderr)
    if completed.returncode != 0:
        if not output:
            output = f"Market workstation ask flow exited with code {completed.returncode}."
        return ToolResponse(output, is_error=True)
    return ToolResponse(output or "Market workstation ask flow completed with no output.")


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
