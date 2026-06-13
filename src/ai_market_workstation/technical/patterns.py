"""Core reversal and structure pattern detection (TA-1: 10 patterns only).

Detection philosophy: prefer no signal over a weak/false signal.
Each detector requires strict geometric thresholds.
"""

from __future__ import annotations

from ai_market_workstation.models import Candle
from ai_market_workstation.technical.indicators import atr
from ai_market_workstation.technical.models import PatternSignal


def detect_patterns(candles: list[Candle], timeframe: str) -> tuple[PatternSignal, ...]:
    if not candles or len(candles) < 2:
        return ()
    signals: list[PatternSignal] = []
    signals.extend(_detect_engulfing(candles, timeframe))
    signals.extend(_detect_hammer(candles, timeframe))
    signals.extend(_detect_shooting_star(candles, timeframe))
    signals.extend(_detect_doji(candles, timeframe))
    signals.extend(_detect_wick_rejections(candles, timeframe))
    signals.extend(_detect_gap_reversal(candles, timeframe))
    signals.extend(_detect_failed_breakout(candles, timeframe))
    return tuple(signals)


def _body(c: Candle) -> float:
    return abs(c.close - c.open)


def _upper_wick(c: Candle) -> float:
    return c.high - max(c.open, c.close)


def _lower_wick(c: Candle) -> float:
    return min(c.open, c.close) - c.low


def _range(c: Candle) -> float:
    return c.high - c.low


def _is_bullish(c: Candle) -> bool:
    return c.close > c.open


def _is_bearish(c: Candle) -> bool:
    return c.close < c.open


def _avg_volume(candles: list[Candle], lookback: int = 10) -> float:
    vols = [c.volume for c in candles[-lookback:] if c.volume > 0]
    return sum(vols) / len(vols) if vols else 0


def _detect_engulfing(candles: list[Candle], tf: str) -> list[PatternSignal]:
    signals: list[PatternSignal] = []
    prev = candles[-2]
    curr = candles[-1]
    prev_body = _body(prev)
    curr_body = _body(curr)

    if prev_body == 0 or curr_body == 0:
        return signals
    min_body = _engulfing_min_body(candles, curr)
    if curr_body < min_body or prev_body < min_body * 0.35:
        return signals
    # Require current body to be at least 1.3x prior body (strict threshold)
    if curr_body < prev_body * 1.3:
        return signals

    avg_vol = _avg_volume(candles[:-1])
    vol_confirmed = curr.volume > avg_vol * 1.0 if avg_vol > 0 else False

    # Bullish engulfing: prior bearish, current bullish, current body engulfs prior
    if _is_bearish(prev) and _is_bullish(curr):
        if curr.open <= prev.close and curr.close >= prev.open:
            strength = min(80, int(50 + (curr_body / prev_body) * 10))
            if vol_confirmed:
                strength = min(85, strength + 10)
            signals.append(PatternSignal(
                name="bullish_engulfing",
                category="reversal",
                direction="bullish",
                strength=strength,
                candle_count=2,
                volume_confirmed=vol_confirmed,
                timeframe=tf,
                explanation="A bullish engulfing pattern suggests buyers have overwhelmed sellers with a body that fully covers the prior candle.",
                failure_condition="May fail if higher timeframe trend is strongly bearish or volume does not confirm.",
            ))

    # Bearish engulfing: prior bullish, current bearish, current body engulfs prior
    if _is_bullish(prev) and _is_bearish(curr):
        if curr.open >= prev.close and curr.close <= prev.open:
            strength = min(80, int(50 + (curr_body / prev_body) * 10))
            if vol_confirmed:
                strength = min(85, strength + 10)
            signals.append(PatternSignal(
                name="bearish_engulfing",
                category="reversal",
                direction="bearish",
                strength=strength,
                candle_count=2,
                volume_confirmed=vol_confirmed,
                timeframe=tf,
                explanation="A bearish engulfing pattern suggests sellers have overwhelmed buyers with a body that fully covers the prior candle.",
                failure_condition="May fail if higher timeframe trend is strongly bullish or volume does not confirm.",
            ))

    return signals


def _engulfing_min_body(candles: list[Candle], curr: Candle) -> float:
    price_anchor = max(abs(curr.close), abs(curr.open), 0.01)
    fallback = price_anchor * 0.005
    atr_value = atr(candles, 14)
    if atr_value is None or atr_value <= 0:
        return fallback
    return max(fallback, atr_value * 0.35)


def _detect_hammer(candles: list[Candle], tf: str) -> list[PatternSignal]:
    curr = candles[-1]
    body = _body(curr)
    rng = _range(curr)
    lower_w = _lower_wick(curr)
    upper_w = _upper_wick(curr)

    if rng == 0 or body == 0:
        return []
    # Hammer: small body at top, long lower wick (>= 2x body), tiny upper wick
    if lower_w >= body * 2 and upper_w <= body * 0.5:
        avg_vol = _avg_volume(candles[:-1])
        vol_confirmed = curr.volume > avg_vol * 1.0 if avg_vol > 0 else False
        strength = 55
        if vol_confirmed:
            strength = 65
        # Require some downtrend context (last 5 candles trending down)
        if len(candles) >= 5:
            recent = candles[-5:-1]
            if recent[-1].close < recent[0].open:
                strength += 5
            else:
                # No downtrend context, reduce confidence significantly
                strength -= 15
        return [PatternSignal(
            name="hammer",
            category="reversal",
            direction="bullish",
            strength=max(30, strength),
            candle_count=1,
            volume_confirmed=vol_confirmed,
            timeframe=tf,
            explanation="A hammer at a potential low suggests buyers stepped in, creating a long lower wick rejection.",
            failure_condition="Single-candle pattern, requires next candle confirmation. May fail without volume or in strong downtrend.",
        )]
    return []


def _detect_shooting_star(candles: list[Candle], tf: str) -> list[PatternSignal]:
    curr = candles[-1]
    body = _body(curr)
    upper_w = _upper_wick(curr)
    lower_w = _lower_wick(curr)

    if body == 0:
        return []
    # Shooting star: small body at bottom, long upper wick (>= 2x body), tiny lower wick
    if upper_w >= body * 2 and lower_w <= body * 0.5:
        avg_vol = _avg_volume(candles[:-1])
        vol_confirmed = curr.volume > avg_vol * 1.0 if avg_vol > 0 else False
        strength = 55
        if vol_confirmed:
            strength = 65
        # Require some uptrend context
        if len(candles) >= 5:
            recent = candles[-5:-1]
            if recent[-1].close > recent[0].open:
                strength += 5
            else:
                strength -= 15
        return [PatternSignal(
            name="shooting_star",
            category="reversal",
            direction="bearish",
            strength=max(30, strength),
            candle_count=1,
            volume_confirmed=vol_confirmed,
            timeframe=tf,
            explanation="A shooting star at a potential high suggests sellers rejected the push higher.",
            failure_condition="Single-candle pattern, requires next candle confirmation. May fail without volume or in strong uptrend.",
        )]
    return []


def _detect_doji(candles: list[Candle], tf: str) -> list[PatternSignal]:
    curr = candles[-1]
    body = _body(curr)
    rng = _range(curr)

    if rng == 0:
        return []
    # Doji: body is <= 10% of total range
    if body / rng > 0.10:
        return []

    avg_vol = _avg_volume(candles[:-1])
    vol_confirmed = curr.volume > avg_vol * 1.0 if avg_vol > 0 else False
    return [PatternSignal(
        name="doji",
        category="reversal",
        direction="neutral",
        strength=40,
        candle_count=1,
        volume_confirmed=vol_confirmed,
        timeframe=tf,
        explanation="A doji indicates indecision between buyers and sellers; the session opened and closed near the same price.",
        failure_condition="Doji alone is weak; requires directional confirmation from the next candle and context from higher timeframes.",
    )]


def _detect_wick_rejections(candles: list[Candle], tf: str) -> list[PatternSignal]:
    curr = candles[-1]
    body = _body(curr)
    rng = _range(curr)
    upper_w = _upper_wick(curr)
    lower_w = _lower_wick(curr)
    signals: list[PatternSignal] = []

    if rng == 0:
        return signals
    # Long upper wick rejection: upper wick > 60% of range and > 2.5x body
    if upper_w > rng * 0.6 and body > 0 and upper_w > body * 2.5:
        avg_vol = _avg_volume(candles[:-1])
        vol_confirmed = curr.volume > avg_vol * 1.0 if avg_vol > 0 else False
        signals.append(PatternSignal(
            name="long_upper_wick_rejection",
            category="reversal",
            direction="bearish",
            strength=60 if vol_confirmed else 50,
            candle_count=1,
            volume_confirmed=vol_confirmed,
            timeframe=tf,
            explanation="A long upper wick indicates sellers aggressively rejected higher prices within this session.",
            failure_condition="May fail if strong momentum persists from higher timeframe; single candle requires confirmation.",
        ))
    # Long lower wick rejection: lower wick > 60% of range and > 2.5x body
    if lower_w > rng * 0.6 and body > 0 and lower_w > body * 2.5:
        avg_vol = _avg_volume(candles[:-1])
        vol_confirmed = curr.volume > avg_vol * 1.0 if avg_vol > 0 else False
        signals.append(PatternSignal(
            name="long_lower_wick_rejection",
            category="reversal",
            direction="bullish",
            strength=60 if vol_confirmed else 50,
            candle_count=1,
            volume_confirmed=vol_confirmed,
            timeframe=tf,
            explanation="A long lower wick indicates buyers aggressively defended lower prices within this session.",
            failure_condition="May fail if strong downward momentum persists from higher timeframe; single candle requires confirmation.",
        ))
    return signals


def _detect_gap_reversal(candles: list[Candle], tf: str) -> list[PatternSignal]:
    if len(candles) < 3:
        return []
    prev = candles[-2]
    curr = candles[-1]
    signals: list[PatternSignal] = []

    # Gap up reversal: current opened above prior high, then closed below prior close
    if curr.open > prev.high and curr.close < prev.close:
        avg_vol = _avg_volume(candles[:-1])
        vol_confirmed = curr.volume > avg_vol * 1.0 if avg_vol > 0 else False
        signals.append(PatternSignal(
            name="gap_up_reversal",
            category="reversal",
            direction="bearish",
            strength=65 if vol_confirmed else 55,
            candle_count=2,
            volume_confirmed=vol_confirmed,
            timeframe=tf,
            explanation="Price gapped up but reversed to close below the prior close, suggesting the gap was rejected.",
            failure_condition="May fail if broader trend is strongly bullish; gap fills are common in volatile markets.",
        ))

    # Gap down reversal: current opened below prior low, then closed above prior close
    if curr.open < prev.low and curr.close > prev.close:
        avg_vol = _avg_volume(candles[:-1])
        vol_confirmed = curr.volume > avg_vol * 1.0 if avg_vol > 0 else False
        signals.append(PatternSignal(
            name="gap_down_reversal",
            category="reversal",
            direction="bullish",
            strength=65 if vol_confirmed else 55,
            candle_count=2,
            volume_confirmed=vol_confirmed,
            timeframe=tf,
            explanation="Price gapped down but reversed to close above the prior close, suggesting the gap was rejected.",
            failure_condition="May fail if broader trend is strongly bearish; gap fills are common in volatile markets.",
        ))

    return signals


def _detect_failed_breakout(candles: list[Candle], tf: str) -> list[PatternSignal]:
    """Detect failed breakout/breakdown over last 10+ candles."""
    if len(candles) < 10:
        return []
    signals: list[PatternSignal] = []
    lookback = candles[-20:] if len(candles) >= 20 else candles

    # Find resistance (highest high excluding last 2 candles) for failed breakout
    prior = lookback[:-2]
    resistance = max(c.high for c in prior)
    support = min(c.low for c in prior)

    curr = candles[-1]
    prev = candles[-2]
    avg_vol = _avg_volume(candles[:-1])
    vol_confirmed = curr.volume > avg_vol * 1.0 if avg_vol > 0 else False

    # Failed breakout: prev broke above resistance but current closed back below
    if prev.high > resistance and prev.close > resistance and curr.close < resistance:
        signals.append(PatternSignal(
            name="failed_breakout",
            category="structure",
            direction="bearish",
            strength=70 if vol_confirmed else 60,
            candle_count=2,
            volume_confirmed=vol_confirmed,
            timeframe=tf,
            explanation="Price broke above resistance but immediately failed to hold, trapping breakout buyers.",
            failure_condition="May fail if the retest holds and price reclaims the level on the next attempt.",
        ))

    # Failed breakdown: prev broke below support but current closed back above
    if prev.low < support and prev.close < support and curr.close > support:
        signals.append(PatternSignal(
            name="failed_breakdown",
            category="structure",
            direction="bullish",
            strength=70 if vol_confirmed else 60,
            candle_count=2,
            volume_confirmed=vol_confirmed,
            timeframe=tf,
            explanation="Price broke below support but immediately failed to hold, trapping breakdown sellers.",
            failure_condition="May fail if selling pressure resumes and support is retested with volume.",
        ))

    return signals
