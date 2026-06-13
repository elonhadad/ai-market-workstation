"""Small dependency-free config loader for provider settings."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

LOCALHOSTS = {"127.0.0.1", "localhost", "::1"}
IBKR_MARKET_DATA_TYPES = {"realtime", "live", "delayed", "frozen", "delayed_frozen", "delayed-frozen"}


@dataclass(frozen=True)
class IbkrConfig:
    host: str = "127.0.0.1"
    port: int = 4001
    client_id: int = 101
    readonly: bool = True
    timeout_seconds: float = 5.0
    market_data_type: str = "delayed"

    @property
    def validation_error(self) -> str | None:
        if self.host not in LOCALHOSTS:
            return "IBKR host must be localhost."
        if not self.readonly:
            return "IBKR readonly must be true."
        if self.port <= 0:
            return "IBKR port must be positive."
        if self.market_data_type not in IBKR_MARKET_DATA_TYPES:
            return "IBKR market_data_type must be realtime, delayed, frozen, or delayed_frozen."
        return None


@dataclass(frozen=True)
class FinnhubConfig:
    api_key: str | None = None
    api_key_env: str = "FINNHUB_API_KEY"
    base_url: str = "https://finnhub.io/api/v1"
    timeout_seconds: float = 5.0

    @property
    def resolved_api_key(self) -> str | None:
        return self.api_key or os.environ.get(self.api_key_env)


@dataclass(frozen=True)
class YahooConfig:
    base_url: str = "https://query1.finance.yahoo.com"
    timeout_seconds: float = 5.0


def load_ibkr_config(path: str | Path = "config/providers.yaml") -> IbkrConfig:
    """Load the small IBKR subset from providers.yaml without a YAML dependency."""

    config_path = Path(path)
    if not config_path.exists():
        return IbkrConfig()

    values: dict[str, str] = {}
    in_ibkr = False
    ibkr_indent: int | None = None

    for raw_line in config_path.read_text().splitlines():
        line = raw_line.rstrip()
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        indent = len(raw_line) - len(raw_line.lstrip(" "))
        if stripped == "ibkr:":
            in_ibkr = True
            ibkr_indent = indent
            continue

        if in_ibkr and ibkr_indent is not None and indent <= ibkr_indent:
            break

        if in_ibkr and ":" in stripped and not stripped.startswith("-"):
            key, raw_value = stripped.split(":", 1)
            value = raw_value.strip()
            if value:
                values[key] = value

    return IbkrConfig(
        host=values.get("host", IbkrConfig.host),
        port=_as_int(values.get("port") or values.get("live_port"), IbkrConfig.port),
        client_id=_as_int(values.get("client_id"), IbkrConfig.client_id),
        readonly=_as_bool(values.get("readonly"), IbkrConfig.readonly),
        timeout_seconds=_as_float(values.get("timeout_seconds"), IbkrConfig.timeout_seconds),
        market_data_type=values.get("market_data_type", IbkrConfig.market_data_type),
    )


def load_finnhub_config(path: str | Path = "config/providers.yaml") -> FinnhubConfig:
    values = _load_provider_values("finnhub", path)
    return FinnhubConfig(
        api_key=values.get("api_key") or None,
        api_key_env=values.get("api_key_env", FinnhubConfig.api_key_env),
        base_url=values.get("base_url", FinnhubConfig.base_url),
        timeout_seconds=_as_float(values.get("timeout_seconds"), FinnhubConfig.timeout_seconds),
    )


def load_yahoo_config(path: str | Path = "config/providers.yaml") -> YahooConfig:
    values = _load_provider_values("yahoo", path)
    return YahooConfig(
        base_url=values.get("base_url", YahooConfig.base_url),
        timeout_seconds=_as_float(values.get("timeout_seconds"), YahooConfig.timeout_seconds),
    )


def _load_provider_values(provider_name: str, path: str | Path) -> dict[str, str]:
    config_path = Path(path)
    if not config_path.exists():
        return {}

    values: dict[str, str] = {}
    in_provider = False
    provider_indent: int | None = None

    for raw_line in config_path.read_text().splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        indent = len(raw_line) - len(raw_line.lstrip(" "))
        if stripped == f"{provider_name}:":
            in_provider = True
            provider_indent = indent
            continue

        if in_provider and provider_indent is not None and indent <= provider_indent:
            break

        if in_provider and ":" in stripped and not stripped.startswith("-"):
            key, raw_value = stripped.split(":", 1)
            value = raw_value.strip()
            if value:
                values[key] = value

    return values


def _as_int(value: str | None, default: int) -> int:
    if value is None:
        return default
    try:
        return int(value)
    except ValueError:
        return default


def _as_float(value: str | None, default: float) -> float:
    if value is None:
        return default
    try:
        return float(value)
    except ValueError:
        return default


def _as_bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    return value.lower() in {"true", "yes", "1"}
