from __future__ import annotations

import contextlib
import io
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_market_workstation.config import IbkrConfig, load_ibkr_config  # noqa: E402
from ai_market_workstation.models import (  # noqa: E402
    AccountSummary,
    Candle,
    Freshness,
    Position,
    Quote,
)
from ai_market_workstation.providers.ibkr import IbkrInsyncApp, IbkrProvider  # noqa: E402


class FakeIbkrApp:
    def __init__(self, ready_error: str | None = None) -> None:
        self.ready_error = ready_error
        self.connected_to: tuple[str, int, int, bool] | None = None
        self.disconnected = False

    def connect(
        self,
        host: str,
        port: int,
        client_id: int,
        readonly: bool,
        timeout_seconds: float,
    ) -> None:
        self.connected_to = (host, port, client_id, readonly)

    def wait_ready(self, timeout_seconds: float) -> str | None:
        return self.ready_error

    def disconnect(self) -> None:
        self.disconnected = True

    def request_account_summary(self, timeout_seconds: float) -> AccountSummary:
        return AccountSummary("DU123", {"NetLiquidation": "100000 USD"}, "2026-05-12T14:30:00Z")

    def request_positions(self, timeout_seconds: float) -> list[Position]:
        return [
            Position(
                symbol="INTC",
                quantity=10,
                average_cost=30.0,
                market_value=350.0,
                unrealized_pnl=50.0,
                unrealized_pnl_pct=16.7,
                snapshot_time="2026-05-12T14:30:00Z",
                concentration_pct=1.0,
                correlation_cluster="semiconductors_and_ai",
            )
        ]

    def request_quote(self, symbol: str, market_data_type: str, timeout_seconds: float) -> Quote:
        return Quote(symbol=symbol, last=35.25, timestamp="2026-05-12T14:30:00Z", volume=1000)

    def request_candles(
        self,
        symbol: str,
        timeframe: str,
        duration: str,
        extended_hours: bool,
        timeout_seconds: float,
    ) -> list[Candle]:
        return [
            Candle(symbol, timeframe, "2026-05-12T14:30:00Z", 35.0, 35.5, 34.9, 35.25, 1000, extended_hours)
        ]


class FakeNoisyEmptyCandleApp(FakeIbkrApp):
    def request_candles(
        self,
        symbol: str,
        timeframe: str,
        duration: str,
        extended_hours: bool,
        timeout_seconds: float,
    ) -> list[Candle]:
        print("Error 200, reqId 3: No security definition has been found for the request", file=sys.stderr)
        return []


class FakeActualDelayedQuoteApp(FakeIbkrApp):
    def request_quote(self, symbol: str, market_data_type: str, timeout_seconds: float) -> Quote:
        self.last_market_data_type = 3
        return Quote(symbol=symbol, last=35.25, timestamp="2026-05-12T14:30:00Z", volume=1000)


class FakeConnectionFailureApp(FakeIbkrApp):
    def connect(
        self,
        host: str,
        port: int,
        client_id: int,
        readonly: bool,
        timeout_seconds: float,
    ) -> None:
        raise OSError(61, "Connect call failed", (host, port))


class FakeIb:
    def __init__(
        self,
        *,
        portfolio_rows: list[SimpleNamespace] | None = None,
        position_rows: list[SimpleNamespace] | None = None,
    ) -> None:
        self._portfolio_rows = portfolio_rows or []
        self._position_rows = position_rows or []

    def portfolio(self) -> list[SimpleNamespace]:
        return self._portfolio_rows

    def positions(self) -> list[SimpleNamespace]:
        return self._position_rows


class FakeQuoteIb:
    def __init__(
        self,
        *,
        actual_market_data_type: int | None,
        close: float = 100.0,
        last: float = 101.0,
    ) -> None:
        self.actual_market_data_type = actual_market_data_type
        self.requested_market_data_type: int | None = None
        self.ticker = SimpleNamespace(
            marketDataType=1,
            last=last,
            close=close,
            bid=100.5,
            ask=101.5,
            volume=1000,
            marketPrice=lambda: last,
        )

    def reqMarketDataType(self, market_data_type: int) -> None:
        self.requested_market_data_type = market_data_type

    def reqMktData(self, contract, generic_ticks: str, snapshot: bool, regulatory_snapshot: bool):
        return self.ticker

    def sleep(self, seconds: float) -> None:
        if self.actual_market_data_type is not None:
            self.ticker.marketDataType = self.actual_market_data_type

    def cancelMktData(self, contract) -> None:
        return None


class FakeHistoricalDataIb:
    def __init__(self) -> None:
        self.request: dict[str, object] | None = None

    def reqHistoricalData(
        self,
        contract,
        *,
        endDateTime: str,
        durationStr: str,
        barSizeSetting: str,
        whatToShow: str,
        useRTH: bool,
        formatDate: int,
        timeout: float,
    ) -> list[SimpleNamespace]:
        self.request = {
            "contract": contract,
            "endDateTime": endDateTime,
            "durationStr": durationStr,
            "barSizeSetting": barSizeSetting,
            "whatToShow": whatToShow,
            "useRTH": useRTH,
            "formatDate": formatDate,
            "timeout": timeout,
        }
        return [
            SimpleNamespace(
                date="2026-05-12T14:30:00Z",
                open=35.0,
                high=35.5,
                low=34.9,
                close=35.25,
                volume=1000,
            )
        ]


def _portfolio_row(
    symbol: str,
    *,
    quantity: float,
    average_cost: float,
    market_value: float,
    unrealized_pnl: float,
) -> SimpleNamespace:
    return SimpleNamespace(
        contract=SimpleNamespace(symbol=symbol),
        position=quantity,
        averageCost=average_cost,
        marketValue=market_value,
        unrealizedPNL=unrealized_pnl,
    )


def _position_row(symbol: str, *, quantity: float, average_cost: float) -> SimpleNamespace:
    return SimpleNamespace(
        contract=SimpleNamespace(symbol=symbol),
        position=quantity,
        avgCost=average_cost,
    )


class IbkrProviderTests(unittest.TestCase):
    def test_config_loader_reads_ibkr_values(self) -> None:
        config = load_ibkr_config()
        self.assertEqual(config.host, "127.0.0.1")
        self.assertEqual(config.port, 4001)
        self.assertEqual(config.client_id, 101)
        self.assertTrue(config.readonly)

    def test_health_uses_localhost_readonly_config(self) -> None:
        fake = FakeIbkrApp()
        provider = IbkrProvider(IbkrConfig(), app_factory=lambda: fake)
        result = provider.check_health()
        self.assertTrue(result.available)
        self.assertEqual(fake.connected_to, ("127.0.0.1", 4001, 101, True))
        self.assertTrue(fake.disconnected)

    def test_rejects_non_localhost_config_without_connecting(self) -> None:
        fake = FakeIbkrApp()
        provider = IbkrProvider(IbkrConfig(host="192.168.1.10"), app_factory=lambda: fake)
        result = provider.check_health()
        self.assertFalse(result.available)
        self.assertIn("localhost", result.errors[0])
        self.assertIsNone(fake.connected_to)

    def test_rejects_readonly_false_without_connecting(self) -> None:
        fake = FakeIbkrApp()
        provider = IbkrProvider(IbkrConfig(readonly=False), app_factory=lambda: fake)
        result = provider.get_positions()
        self.assertFalse(result.available)
        self.assertIn("readonly", result.errors[0])
        self.assertIsNone(fake.connected_to)

    def test_account_summary_positions_quote_and_candles(self) -> None:
        provider = IbkrProvider(IbkrConfig(), app_factory=FakeIbkrApp)
        summary = provider.get_account_summary()
        positions = provider.get_positions()
        position = provider.get_position("INTC")
        quote = provider.get_quote("INTC")
        candles = provider.get_candles("INTC", "5 mins")

        self.assertIsNotNone(summary.data)
        self.assertEqual(summary.data.account, "DU123")
        self.assertEqual(len(positions.data or []), 1)
        self.assertIsNotNone(position.data)
        self.assertEqual(position.data.symbol, "INTC")
        self.assertIsNotNone(quote.data)
        self.assertEqual(quote.data.last, 35.25)
        self.assertIsNotNone(candles.data)
        self.assertEqual(candles.data[0].timeframe, "5 mins")
        self.assertEqual(candles.freshness, Freshness.HISTORICAL_ONLY)

    def test_quote_freshness_uses_configured_realtime_mode(self) -> None:
        provider = IbkrProvider(IbkrConfig(market_data_type="realtime"), app_factory=FakeIbkrApp)

        result = provider.get_quote("INTC")

        self.assertTrue(result.available)
        self.assertEqual(result.freshness, Freshness.REALTIME)

    def test_quote_freshness_uses_actual_ibkr_market_data_type_when_reported(self) -> None:
        provider = IbkrProvider(IbkrConfig(market_data_type="realtime"), app_factory=FakeActualDelayedQuoteApp)

        result = provider.get_quote("INTC")

        self.assertTrue(result.available)
        self.assertEqual(result.freshness, Freshness.DELAYED)

    def test_ibkr_adapter_normalizes_close_with_actual_mode_provenance(self) -> None:
        cases = (
            (1, "adjusted_for_splits_and_dividends"),
            (2, "adjusted_for_splits_and_dividends"),
            (3, "delayed_close_adjustment_semantics_uncertain"),
            (4, "delayed_close_adjustment_semantics_uncertain"),
        )
        for actual_mode, semantics in cases:
            with self.subTest(actual_mode=actual_mode):
                fake_ib = FakeQuoteIb(actual_market_data_type=actual_mode)
                app = IbkrInsyncApp.__new__(IbkrInsyncApp)
                app._ib = fake_ib
                app._stock_type = lambda symbol, exchange, currency: SimpleNamespace(symbol=symbol)
                app.last_market_data_type = None

                quote = app.request_quote("INTC", "delayed", timeout_seconds=1)

                self.assertEqual(quote.last, 101.0)
                self.assertEqual(quote.prior_session_comparison_close, 100.0)
                self.assertEqual(
                    quote.prior_session_comparison_close_source.source,
                    "ibkr_tick_close",
                )
                self.assertEqual(
                    quote.prior_session_comparison_close_source.actual_market_data_type,
                    actual_mode,
                )
                self.assertEqual(quote.prior_session_comparison_close_semantics, semantics)

    def test_ibkr_adapter_does_not_treat_default_market_data_type_as_observed(self) -> None:
        fake_ib = FakeQuoteIb(actual_market_data_type=None)
        app = IbkrInsyncApp.__new__(IbkrInsyncApp)
        app._ib = fake_ib
        app._stock_type = lambda symbol, exchange, currency: SimpleNamespace(symbol=symbol)
        app.last_market_data_type = None

        quote = app.request_quote("INTC", "live", timeout_seconds=1)

        self.assertIsNone(quote.prior_session_comparison_close_source.actual_market_data_type)
        self.assertEqual(
            quote.prior_session_comparison_close_semantics,
            "delayed_close_adjustment_semantics_uncertain",
        )

    def test_ibkr_adapter_missing_close_never_uses_current_quote_as_baseline(self) -> None:
        for invalid_close in (None, 0.0, -1.0, float("nan"), float("inf")):
            with self.subTest(invalid_close=invalid_close):
                fake_ib = FakeQuoteIb(actual_market_data_type=3, close=invalid_close, last=101.0)
                app = IbkrInsyncApp.__new__(IbkrInsyncApp)
                app._ib = fake_ib
                app._stock_type = lambda symbol, exchange, currency: SimpleNamespace(symbol=symbol)
                app.last_market_data_type = None

                quote = app.request_quote("INTC", "delayed", timeout_seconds=1)

                self.assertEqual(quote.last, 101.0)
                self.assertIsNone(quote.prior_session_comparison_close)
                self.assertIsNone(quote.prior_session_comparison_close_source)
                self.assertIsNone(quote.prior_session_comparison_close_semantics)

    def test_ibkr_adapter_forwards_historical_candle_timeout(self) -> None:
        fake_ib = FakeHistoricalDataIb()
        app = IbkrInsyncApp.__new__(IbkrInsyncApp)
        app._ib = fake_ib
        app._stock_type = lambda symbol, exchange, currency: SimpleNamespace(
            symbol=symbol,
            exchange=exchange,
            currency=currency,
        )

        candles = app.request_candles(
            "DRAM",
            "5 mins",
            "1 D",
            extended_hours=True,
            timeout_seconds=5,
        )

        self.assertEqual(len(candles), 1)
        self.assertIsNotNone(fake_ib.request)
        self.assertEqual(fake_ib.request["timeout"], 5)
        self.assertEqual(fake_ib.request["durationStr"], "1 D")
        self.assertEqual(fake_ib.request["barSizeSetting"], "5 mins")
        self.assertFalse(fake_ib.request["useRTH"])

    def test_rejects_unknown_market_data_type_without_connecting(self) -> None:
        fake = FakeIbkrApp()
        provider = IbkrProvider(IbkrConfig(market_data_type="unknown"), app_factory=lambda: fake)

        result = provider.get_quote("INTC")

        self.assertFalse(result.available)
        self.assertIn("market_data_type", result.errors[0])
        self.assertIsNone(fake.connected_to)

    def test_ibkr_adapter_uses_portfolio_market_value_and_pnl(self) -> None:
        app = IbkrInsyncApp.__new__(IbkrInsyncApp)
        app._ib = FakeIb(
            portfolio_rows=[
                _portfolio_row(
                    "DRAM",
                    quantity=45,
                    average_cost=53.14555555,
                    market_value=2885.92,
                    unrealized_pnl=494.37,
                )
            ]
        )

        positions = app.request_positions(timeout_seconds=1)

        self.assertEqual(len(positions), 1)
        self.assertEqual(positions[0].symbol, "DRAM")
        self.assertEqual(positions[0].quantity, 45)
        self.assertAlmostEqual(positions[0].average_cost, 53.14555555)
        self.assertEqual(positions[0].market_value, 2885.92)
        self.assertEqual(positions[0].unrealized_pnl, 494.37)
        self.assertAlmostEqual(positions[0].unrealized_pnl_pct, 20.67, places=2)

    def test_ibkr_adapter_falls_back_to_basic_positions_without_portfolio_rows(self) -> None:
        app = IbkrInsyncApp.__new__(IbkrInsyncApp)
        app._ib = FakeIb(position_rows=[_position_row("INTC", quantity=10, average_cost=30)])

        positions = app.request_positions(timeout_seconds=1)

        self.assertEqual(len(positions), 1)
        self.assertEqual(positions[0].symbol, "INTC")
        self.assertEqual(positions[0].quantity, 10)
        self.assertEqual(positions[0].average_cost, 30)
        self.assertEqual(positions[0].market_value, 0)
        self.assertEqual(positions[0].unrealized_pnl, 0)

    def test_ibkr_adapter_treats_unset_portfolio_numbers_as_zero(self) -> None:
        app = IbkrInsyncApp.__new__(IbkrInsyncApp)
        app._ib = FakeIb(
            portfolio_rows=[
                _portfolio_row(
                    "INTC",
                    quantity=10,
                    average_cost=30,
                    market_value=1.7976931348623157e308,
                    unrealized_pnl=float("nan"),
                )
            ]
        )

        positions = app.request_positions(timeout_seconds=1)

        self.assertEqual(positions[0].market_value, 0)
        self.assertEqual(positions[0].unrealized_pnl, 0)
        self.assertEqual(positions[0].unrealized_pnl_pct, 0)

    def test_unavailable_when_app_factory_fails(self) -> None:
        provider = IbkrProvider(IbkrConfig(), app_factory=lambda: (_ for _ in ()).throw(RuntimeError("missing ib_insync")))
        result = provider.get_quote("INTC")
        self.assertFalse(result.available)
        self.assertIn("missing ib_insync", result.errors[0])

    def test_closed_port_connection_error_is_sanitized(self) -> None:
        provider = IbkrProvider(IbkrConfig(port=4999), app_factory=FakeConnectionFailureApp)
        result = provider.check_health()

        self.assertFalse(result.available)
        self.assertEqual(result.errors, ("IBKR unavailable on 127.0.0.1:4999",))

    def test_ibkr_noise_is_suppressed_and_returned_as_structured_error(self) -> None:
        provider = IbkrProvider(IbkrConfig(), app_factory=FakeNoisyEmptyCandleApp)
        stderr = io.StringIO()

        with contextlib.redirect_stderr(stderr):
            result = provider.get_candles("SQ", "5 mins")

        self.assertEqual(stderr.getvalue(), "")
        self.assertFalse(result.available)
        self.assertIn("IBKR could not return historical candles for SQ", result.errors[0])
        self.assertNotIn("reqId", result.errors[0])
        self.assertNotIn("contract", result.errors[0].lower())


if __name__ == "__main__":
    unittest.main()
