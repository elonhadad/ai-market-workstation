"""Read-only IBKR provider.

The provider only retrieves account, position, delayed quote, and historical
candle data. It connects only to localhost by configuration and returns
unavailable results instead of crashing when IBKR or the optional dependency is
unavailable.
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import logging
import math
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from ai_market_workstation.config import IbkrConfig
from ai_market_workstation.models import (
    AccountSummary,
    Candle,
    CostTier,
    Freshness,
    Position,
    PriorSessionComparisonCloseSource,
    ProviderCapability,
    ProviderHealth,
    ProviderResult,
    Quote,
)


class IbkrUnavailableError(RuntimeError):
    """Raised inside the provider boundary when IBKR cannot return data."""


class IbkrProvider:
    name = "ibkr"

    def __init__(
        self,
        config: IbkrConfig,
        app_factory: Callable[[], "_IbkrAppProtocol"] | None = None,
    ) -> None:
        self.config = config
        self._app_factory = app_factory or IbkrInsyncApp

    def check_health(self) -> ProviderResult[ProviderHealth]:
        started = time.monotonic()
        config_error = self.config.validation_error
        if config_error:
            return self._unavailable(ProviderCapability.HEALTH, config_error, started)

        app: _IbkrAppProtocol | None = None
        try:
            with _suppress_provider_noise():
                app = self._app_factory()
                app.connect(
                    self.config.host,
                    self.config.port,
                    self.config.client_id,
                    self.config.readonly,
                    self.config.timeout_seconds,
                )
                ready_error = app.wait_ready(self.config.timeout_seconds)
                if ready_error:
                    return self._unavailable(ProviderCapability.HEALTH, ready_error, started)
                health = ProviderHealth(
                    provider=self.name,
                    ok=True,
                    message="Connected to local IB Gateway.",
                    timestamp=_now(),
                )
                return self._result(ProviderCapability.HEALTH, health, started, Freshness.REALTIME)
        except Exception as exc:
            return self._unavailable(ProviderCapability.HEALTH, str(exc), started)
        finally:
            if app is not None:
                with _suppress_provider_noise():
                    app.disconnect()

    def get_account_summary(self) -> ProviderResult[AccountSummary]:
        return self._with_app(
            ProviderCapability.ACCOUNT_SUMMARY,
            lambda app: app.request_account_summary(self.config.timeout_seconds),
            Freshness.DELAYED,
        )

    def get_positions(self) -> ProviderResult[list[Position]]:
        return self._with_app(
            ProviderCapability.PORTFOLIO,
            lambda app: app.request_positions(self.config.timeout_seconds),
            Freshness.DELAYED,
        )

    def get_position(self, symbol: str) -> ProviderResult[Position]:
        result = self.get_positions()
        if not result.available or result.data is None:
            return ProviderResult(
                provider=result.provider,
                capability=ProviderCapability.POSITION,
                data=None,
                timestamp=result.timestamp,
                freshness=result.freshness,
                latency_ms=result.latency_ms,
                cost_tier=result.cost_tier,
                cached=result.cached,
                fallback_chain=result.fallback_chain,
                confidence_impact=result.confidence_impact,
                reliability_score=result.reliability_score,
                errors=result.errors,
                is_fallback=result.is_fallback,
            )

        upper = symbol.upper()
        position = next((item for item in result.data if item.symbol.upper() == upper), None)
        return ProviderResult(
            provider=self.name,
            capability=ProviderCapability.POSITION,
            data=position,
            timestamp=result.timestamp,
            freshness=result.freshness,
            latency_ms=result.latency_ms,
            cost_tier=result.cost_tier,
            cached=False,
            confidence_impact=result.confidence_impact,
            reliability_score=result.reliability_score,
        )

    def get_quote(self, symbol: str) -> ProviderResult[Quote]:
        return self._with_quote_app(symbol.upper())

    def get_candles(
        self,
        symbol: str,
        timeframe: str,
        extended_hours: bool = True,
        duration: str = "1 D",
    ) -> ProviderResult[list[Candle]]:
        upper = symbol.upper()
        return self._with_app(
            ProviderCapability.CANDLES,
            lambda app: _require_candles(
                app.request_candles(
                    upper,
                    timeframe,
                    duration,
                    extended_hours,
                    self.config.timeout_seconds,
                ),
                upper,
            ),
            Freshness.HISTORICAL_ONLY,
        )

    def _with_app(
        self,
        capability: ProviderCapability,
        operation: Callable[["_IbkrAppProtocol"], Any],
        freshness: Freshness,
    ) -> ProviderResult:
        started = time.monotonic()
        config_error = self.config.validation_error
        if config_error:
            return self._unavailable(capability, config_error, started)

        app: _IbkrAppProtocol | None = None
        try:
            with _suppress_provider_noise():
                app = self._app_factory()
                app.connect(
                    self.config.host,
                    self.config.port,
                    self.config.client_id,
                    self.config.readonly,
                    self.config.timeout_seconds,
                )
                ready_error = app.wait_ready(self.config.timeout_seconds)
                if ready_error:
                    return self._unavailable(capability, ready_error, started)
                return self._result(capability, operation(app), started, freshness)
        except Exception as exc:
            return self._unavailable(capability, str(exc), started)
        finally:
            if app is not None:
                with _suppress_provider_noise():
                    app.disconnect()

    def _with_quote_app(self, symbol: str) -> ProviderResult[Quote]:
        started = time.monotonic()
        config_error = self.config.validation_error
        if config_error:
            return self._unavailable(ProviderCapability.QUOTE, config_error, started)

        app: _IbkrAppProtocol | None = None
        try:
            with _suppress_provider_noise():
                app = self._app_factory()
                app.connect(
                    self.config.host,
                    self.config.port,
                    self.config.client_id,
                    self.config.readonly,
                    self.config.timeout_seconds,
                )
                ready_error = app.wait_ready(self.config.timeout_seconds)
                if ready_error:
                    return self._unavailable(ProviderCapability.QUOTE, ready_error, started)
                quote = app.request_quote(symbol, self.config.market_data_type, self.config.timeout_seconds)
                market_data_type = getattr(app, "last_market_data_type", None)
                freshness = _market_data_freshness(market_data_type, self.config.market_data_type)
                return self._result(ProviderCapability.QUOTE, quote, started, freshness)
        except Exception as exc:
            return self._unavailable(ProviderCapability.QUOTE, str(exc), started)
        finally:
            if app is not None:
                with _suppress_provider_noise():
                    app.disconnect()

    def _result(
        self,
        capability: ProviderCapability,
        data: Any,
        started: float,
        freshness: Freshness,
    ) -> ProviderResult:
        return ProviderResult(
            provider=self.name,
            capability=capability,
            data=data,
            timestamp=_now(),
            freshness=freshness,
            latency_ms=_latency_ms(started),
            cost_tier=CostTier.PREMIUM_LOCAL,
            cached=False,
            confidence_impact=0,
            reliability_score=90,
        )

    def _unavailable(
        self,
        capability: ProviderCapability,
        message: str,
        started: float,
    ) -> ProviderResult:
        return ProviderResult(
            provider=self.name,
            capability=capability,
            data=None,
            timestamp=_now(),
            freshness=Freshness.UNAVAILABLE,
            latency_ms=_latency_ms(started),
            cost_tier=CostTier.PREMIUM_LOCAL,
            cached=False,
            confidence_impact=-20,
            reliability_score=0,
            errors=(_friendly_error(message, self.config.host, self.config.port),),
        )


class _IbkrAppProtocol:
    def connect(
        self,
        host: str,
        port: int,
        client_id: int,
        readonly: bool,
        timeout_seconds: float,
    ) -> None:
        raise NotImplementedError

    def wait_ready(self, timeout_seconds: float) -> str | None:
        raise NotImplementedError

    def disconnect(self) -> None:
        raise NotImplementedError

    def request_account_summary(self, timeout_seconds: float) -> AccountSummary:
        raise NotImplementedError

    def request_positions(self, timeout_seconds: float) -> list[Position]:
        raise NotImplementedError

    def request_quote(self, symbol: str, market_data_type: str, timeout_seconds: float) -> Quote:
        raise NotImplementedError

    def request_candles(
        self,
        symbol: str,
        timeframe: str,
        duration: str,
        extended_hours: bool,
        timeout_seconds: float,
    ) -> list[Candle]:
        raise NotImplementedError


class IbkrInsyncApp(_IbkrAppProtocol):
    """Thin adapter around optional ib_insync."""

    def __init__(self) -> None:
        _ensure_event_loop()
        _silence_ib_insync_logging()
        try:
            from ib_insync import IB, Stock
        except ModuleNotFoundError as exc:
            raise IbkrUnavailableError(
                "ib_insync is not installed. Install it with: python3 -m pip install '.[ibkr]'"
            ) from exc

        self._ib = IB()
        self._stock_type = Stock
        self._ib_errors: list[str] = []
        self.last_market_data_type: int | None = None
        try:
            self._ib.errorEvent += self._record_error
        except AttributeError:
            pass

    def connect(
        self,
        host: str,
        port: int,
        client_id: int,
        readonly: bool,
        timeout_seconds: float,
    ) -> None:
        self._ib.connect(
            host,
            port,
            clientId=client_id,
            readonly=readonly,
            timeout=timeout_seconds,
        )

    def wait_ready(self, timeout_seconds: float) -> str | None:
        if self._ib.isConnected():
            return None
        return "Timed out waiting for local IB Gateway connection."

    def disconnect(self) -> None:
        if self._ib.isConnected():
            self._ib.disconnect()

    def request_account_summary(self, timeout_seconds: float) -> AccountSummary:
        rows = self._ib.accountSummary()
        values: dict[str, str] = {}
        account: str | None = None
        for row in rows:
            account = account or getattr(row, "account", None)
            tag = getattr(row, "tag", "")
            value = getattr(row, "value", "")
            currency = getattr(row, "currency", "")
            if tag:
                values[tag] = f"{value} {currency}".strip()
        return AccountSummary(account=account, values=values, timestamp=_now())

    def request_positions(self, timeout_seconds: float) -> list[Position]:
        portfolio_positions = self._portfolio_positions()
        if portfolio_positions:
            return portfolio_positions

        return self._basic_positions()

    def _portfolio_positions(self) -> list[Position]:
        positions: list[Position] = []
        snapshot_time = _now()
        for row in self._ib.portfolio():
            contract = getattr(row, "contract", None)
            symbol = getattr(contract, "symbol", "")
            if not symbol:
                continue

            quantity = _safe_float(getattr(row, "position", 0.0))
            average_cost = _safe_float(getattr(row, "averageCost", 0.0))
            market_value = _safe_float(getattr(row, "marketValue", 0.0))
            unrealized_pnl = _safe_float(getattr(row, "unrealizedPNL", 0.0))
            positions.append(
                Position(
                    symbol=symbol,
                    quantity=quantity,
                    average_cost=average_cost,
                    market_value=market_value,
                    unrealized_pnl=unrealized_pnl,
                    unrealized_pnl_pct=_pnl_pct(quantity, average_cost, unrealized_pnl),
                    snapshot_time=snapshot_time,
                    concentration_pct=0.0,
                    correlation_cluster=None,
                )
            )
        return positions

    def _basic_positions(self) -> list[Position]:
        positions: list[Position] = []
        snapshot_time = _now()
        for row in self._ib.positions():
            contract = getattr(row, "contract", None)
            symbol = getattr(contract, "symbol", "")
            if not symbol:
                continue
            quantity = _safe_float(getattr(row, "position", 0.0))
            average_cost = _safe_float(getattr(row, "avgCost", 0.0))
            positions.append(
                Position(
                    symbol=symbol,
                    quantity=quantity,
                    average_cost=average_cost,
                    market_value=0.0,
                    unrealized_pnl=0.0,
                    unrealized_pnl_pct=0.0,
                    snapshot_time=snapshot_time,
                    concentration_pct=0.0,
                    correlation_cluster=None,
                )
            )
        return positions

    def request_quote(self, symbol: str, market_data_type: str, timeout_seconds: float) -> Quote:
        requested_type = _market_data_type_id(market_data_type)
        self._ib.reqMarketDataType(requested_type)
        contract = self._stock(symbol)
        ticker = self._ib.reqMktData(contract, "233", False, False)
        ticker.marketDataType = 0
        self.last_market_data_type = None
        self._ib.sleep(min(timeout_seconds, 3.0))
        reported_market_data_type = getattr(ticker, "marketDataType", 0)
        if reported_market_data_type in {1, 2, 3, 4}:
            self.last_market_data_type = int(reported_market_data_type)
        market_price = ticker.marketPrice()
        last = _first_number(
            getattr(ticker, "last", None),
            market_price,
            getattr(ticker, "close", None),
            getattr(ticker, "bid", None),
            getattr(ticker, "ask", None),
        )
        with contextlib.suppress(Exception):
            self._ib.cancelMktData(contract)
        if last is None:
            raise IbkrUnavailableError(f"No quote returned for {symbol}.")
        volume = _optional_int(getattr(ticker, "volume", None))
        comparison_close = _first_number(getattr(ticker, "close", None))
        comparison_source = (
            PriorSessionComparisonCloseSource(
                source="ibkr_tick_close",
                actual_market_data_type=self.last_market_data_type,
            )
            if comparison_close is not None
            else None
        )
        return Quote(
            symbol=symbol,
            last=last,
            timestamp=_now(),
            volume=volume,
            extended_hours_available=False,
            prior_session_comparison_close=comparison_close,
            prior_session_comparison_close_source=comparison_source,
            prior_session_comparison_close_semantics=(
                _ibkr_close_semantics(self.last_market_data_type) if comparison_close is not None else None
            ),
        )

    def _record_error(self, *args: Any) -> None:
        code = args[1] if len(args) > 1 else None
        message = args[2] if len(args) > 2 else "IBKR returned an error."
        if code in {2104, 2106, 2158}:
            return
        self._ib_errors.append(_clean_ibkr_error(code, message))

    def request_candles(
        self,
        symbol: str,
        timeframe: str,
        duration: str,
        extended_hours: bool,
        timeout_seconds: float,
    ) -> list[Candle]:
        bars = self._ib.reqHistoricalData(
            self._stock(symbol),
            endDateTime="",
            durationStr=duration,
            barSizeSetting=timeframe,
            whatToShow="TRADES",
            useRTH=not extended_hours,
            formatDate=1,
            timeout=timeout_seconds,
        )
        return [
            Candle(
                symbol=symbol,
                timeframe=timeframe,
                timestamp=str(getattr(bar, "date", "")),
                open=float(getattr(bar, "open", 0.0)),
                high=float(getattr(bar, "high", 0.0)),
                low=float(getattr(bar, "low", 0.0)),
                close=float(getattr(bar, "close", 0.0)),
                volume=int(float(getattr(bar, "volume", 0))),
                extended_hours=extended_hours,
            )
            for bar in bars
        ]

    def _stock(self, symbol: str) -> Any:
        return self._stock_type(symbol, "SMART", "USD")


def _require_candles(candles: list[Candle], symbol: str) -> list[Candle]:
    if not candles:
        raise IbkrUnavailableError(f"IBKR could not return historical candles for {symbol}.")
    return candles


def _market_data_type_id(market_data_type: str) -> int:
    normalized = market_data_type.lower().replace("-", "_")
    if normalized in {"realtime", "live"}:
        return 1
    if normalized == "frozen":
        return 2
    if normalized == "delayed_frozen":
        return 4
    return 3


def _market_data_freshness(actual_market_data_type: Any, requested_market_data_type: str) -> Freshness:
    try:
        actual = int(actual_market_data_type)
    except (TypeError, ValueError):
        actual = _market_data_type_id(requested_market_data_type)

    if actual == 1:
        return Freshness.REALTIME
    if actual in {3, 4}:
        return Freshness.DELAYED
    return Freshness.RECENT_CACHE


def _ibkr_close_semantics(actual_market_data_type: int | None) -> str:
    if actual_market_data_type in {1, 2}:
        return "adjusted_for_splits_and_dividends"
    return "delayed_close_adjustment_semantics_uncertain"


def _clean_ibkr_error(code: Any, message: Any) -> str:
    code_text = f" {code}" if code is not None else ""
    return f"IBKR error{code_text}: {str(message).strip()}"


def _friendly_error(message: str, host: str, port: int) -> str:
    lower = message.lower()
    if (
        "connect call failed" in lower
        or "connection refused" in lower
        or "connectionrefusederror" in lower
        or "errno 61" in lower
    ):
        return f"IBKR unavailable on {host}:{port}"
    return message


@contextlib.contextmanager
def _suppress_provider_noise():
    with contextlib.redirect_stderr(io.StringIO()):
        yield


def _silence_ib_insync_logging() -> None:
    for name in ("ib_insync", "ib_insync.client", "ib_insync.ib", "ib_insync.wrapper"):
        logger = logging.getLogger(name)
        logger.handlers = [logging.NullHandler()]
        logger.propagate = False
        logger.setLevel(logging.CRITICAL)


def _first_number(*values: Any) -> float | None:
    for value in values:
        if value is None:
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(number) and number > 0:
            return number
    return None


def _safe_float(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    if number != number or abs(number) > 1e100:
        return 0.0
    return number


def _pnl_pct(quantity: float, average_cost: float, unrealized_pnl: float) -> float:
    cost_basis = abs(quantity) * average_cost
    if cost_basis <= 0:
        return 0.0
    return (unrealized_pnl / cost_basis) * 100


def _optional_int(value: Any) -> int | None:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _ensure_event_loop() -> None:
    try:
        asyncio.get_event_loop()
    except RuntimeError:
        asyncio.set_event_loop(asyncio.new_event_loop())


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _latency_ms(started: float) -> int:
    return max(0, int((time.monotonic() - started) * 1000))
