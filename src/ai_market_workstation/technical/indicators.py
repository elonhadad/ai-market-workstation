"""Core technical indicators: SMA, EMA, RSI, ATR, VWAP, relative volume."""

from __future__ import annotations

from ai_market_workstation.models import Candle
from ai_market_workstation.technical.models import IndicatorSet


def sma(closes: list[float], period: int) -> float | None:
    if len(closes) < period:
        return None
    return sum(closes[-period:]) / period


def ema(closes: list[float], period: int) -> float | None:
    if len(closes) < period:
        return None
    multiplier = 2 / (period + 1)
    value = sum(closes[:period]) / period
    for price in closes[period:]:
        value = (price - value) * multiplier + value
    return value


def rsi(closes: list[float], period: int = 14) -> float | None:
    if len(closes) < period + 1:
        return None
    gains: list[float] = []
    losses: list[float] = []
    for i in range(1, len(closes)):
        change = closes[i] - closes[i - 1]
        gains.append(max(0, change))
        losses.append(max(0, -change))
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def atr(candles: list[Candle], period: int = 14) -> float | None:
    if len(candles) < period + 1:
        return None
    true_ranges: list[float] = []
    for i in range(1, len(candles)):
        high = candles[i].high
        low = candles[i].low
        prev_close = candles[i - 1].close
        tr = max(high - low, abs(high - prev_close), abs(low - prev_close))
        true_ranges.append(tr)
    if len(true_ranges) < period:
        return None
    atr_val = sum(true_ranges[:period]) / period
    for i in range(period, len(true_ranges)):
        atr_val = (atr_val * (period - 1) + true_ranges[i]) / period
    return atr_val


def vwap(candles: list[Candle]) -> float | None:
    total_volume = 0
    total_tp_volume = 0.0
    for c in candles:
        if c.volume <= 0:
            continue
        typical_price = (c.high + c.low + c.close) / 3
        total_tp_volume += typical_price * c.volume
        total_volume += c.volume
    if total_volume == 0:
        return None
    return total_tp_volume / total_volume


def relative_volume(candles: list[Candle], lookback: int = 20) -> float | None:
    if len(candles) < 2:
        return None
    volumes = [c.volume for c in candles if c.volume > 0]
    if len(volumes) < 2:
        return None
    current = volumes[-1]
    historical = volumes[:-1][-lookback:]
    if not historical:
        return None
    avg = sum(historical) / len(historical)
    if avg == 0:
        return None
    return current / avg


def volatility_state(candles: list[Candle], period: int = 14) -> str:
    if len(candles) < period * 2:
        return "neutral"
    recent_atr = atr(candles[-period - 1:], period)
    earlier_atr = atr(candles[-period * 2 - 1:-period], period)
    if recent_atr is None or earlier_atr is None or earlier_atr == 0:
        return "neutral"
    ratio = recent_atr / earlier_atr
    if ratio > 1.2:
        return "expanding"
    if ratio < 0.8:
        return "contracting"
    return "neutral"


def compute_indicators(candles: list[Candle]) -> IndicatorSet:
    closes = [c.close for c in candles]
    vwap_val = vwap(candles)
    latest = closes[-1] if closes else None
    dist_vwap = None
    if vwap_val and latest and vwap_val != 0:
        dist_vwap = round(((latest - vwap_val) / vwap_val) * 100, 2)

    return IndicatorSet(
        sma_20=sma(closes, 20),
        sma_50=sma(closes, 50),
        sma_200=sma(closes, 200),
        ema_9=ema(closes, 9),
        ema_21=ema(closes, 21),
        rsi_14=rsi(closes, 14),
        atr_14=atr(candles, 14),
        vwap=vwap_val,
        distance_from_vwap_pct=dist_vwap,
        relative_volume=relative_volume(candles),
        volatility_state=volatility_state(candles),
    )
