"""Support/resistance level detection v1.

Sources: swing highs/lows, repeated touches, overnight levels, premarket levels.
No volume-aware levels in TA-1.
"""

from __future__ import annotations

from dataclasses import replace

from ai_market_workstation.models import Candle
from ai_market_workstation.technical.indicators import atr
from ai_market_workstation.technical.models import LevelMap, PriceLevel

MAX_LEVELS_PER_SIDE = 5


def compute_levels(
    candles: list[Candle],
    *,
    overnight_close: float | None = None,
    overnight_high: float | None = None,
    overnight_low: float | None = None,
    premarket_high: float | None = None,
    premarket_low: float | None = None,
) -> LevelMap:
    if not candles:
        return LevelMap(
            supports=(),
            resistances=(),
            nearest_support=None,
            nearest_resistance=None,
            breakout_invalidation=None,
        )

    levels: list[PriceLevel] = []
    levels.extend(_swing_levels(candles))
    levels.extend(_repeated_touch_levels(candles))
    levels.extend(_overnight_levels(overnight_close, overnight_high, overnight_low))
    levels.extend(_premarket_levels(premarket_high, premarket_low))

    latest = candles[-1].close
    min_distance = _minimum_level_distance(candles, latest)
    reclassified = _reclassify_relative_to_price(levels, latest)
    filtered_supports = _filter_side(
        [lv for lv in reclassified if lv.level_type == "support"],
        latest,
        min_distance,
        max_count=MAX_LEVELS_PER_SIDE,
    )
    filtered_resistances = _filter_side(
        [lv for lv in reclassified if lv.level_type == "resistance"],
        latest,
        min_distance,
        max_count=MAX_LEVELS_PER_SIDE,
    )
    supports = tuple(sorted(
        filtered_supports,
        key=lambda l: l.price, reverse=True,
    ))
    resistances = tuple(sorted(
        filtered_resistances,
        key=lambda l: l.price,
    ))

    nearest_support = _nearest_below(supports, latest)
    nearest_resistance = _nearest_above(resistances, latest)

    # Breakout invalidation: nearest resistance * 1.005 (half percent above)
    breakout_inv = None
    if nearest_resistance:
        breakout_inv = round(nearest_resistance.price * 1.005, 4)

    return LevelMap(
        supports=supports,
        resistances=resistances,
        nearest_support=nearest_support,
        nearest_resistance=nearest_resistance,
        breakout_invalidation=breakout_inv,
    )


def _minimum_level_distance(candles: list[Candle], latest: float) -> float:
    """Volatility-aware spacing so dense/noisy candles do not produce clutter."""
    fallback = max(abs(latest) * 0.005, 0.01)
    atr_value = atr(candles, 14)
    if atr_value is None or atr_value <= 0:
        return fallback
    return max(atr_value * 0.5, abs(latest) * 0.003, 0.01)


def _reclassify_relative_to_price(levels: list[PriceLevel], latest: float) -> list[PriceLevel]:
    reclassified: list[PriceLevel] = []
    for level in levels:
        if level.price < latest:
            reclassified.append(replace(level, level_type="support"))
        elif level.price > latest:
            reclassified.append(replace(level, level_type="resistance"))
    return reclassified


def _filter_side(
    levels: list[PriceLevel],
    latest: float,
    min_distance: float,
    *,
    max_count: int,
) -> list[PriceLevel]:
    selected: list[PriceLevel] = []
    candidates = sorted(
        levels,
        key=lambda lv: (abs(latest - lv.price), -lv.strength, -lv.touch_count),
    )
    for candidate in candidates:
        if any(abs(candidate.price - kept.price) < min_distance for kept in selected):
            continue
        selected.append(candidate)
        if len(selected) >= max_count:
            break
    selected = _preserve_explicit_session_level(levels, selected, latest, max_count)
    return selected


def _preserve_explicit_session_level(
    levels: list[PriceLevel],
    selected: list[PriceLevel],
    latest: float,
    max_count: int,
) -> list[PriceLevel]:
    explicit = [lv for lv in levels if lv.source in {"overnight", "premarket"}]
    if not explicit or any(lv.source in {"overnight", "premarket"} for lv in selected):
        return selected

    best = min(explicit, key=lambda lv: (abs(latest - lv.price), -lv.strength, -lv.touch_count))
    if len(selected) < max_count:
        return selected + [best]

    farthest_index = max(range(len(selected)), key=lambda index: abs(latest - selected[index].price))
    preserved = list(selected)
    preserved[farthest_index] = best
    return preserved


def _swing_levels(candles: list[Candle], lookback: int = 3) -> list[PriceLevel]:
    """Detect swing highs and lows using a simple pivot approach."""
    levels: list[PriceLevel] = []
    if len(candles) < lookback * 2 + 1:
        return levels

    for i in range(lookback, len(candles) - lookback):
        # Swing high: candle[i].high is higher than all neighbors
        is_swing_high = all(
            candles[i].high >= candles[i + j].high
            for j in range(-lookback, lookback + 1) if j != 0
        )
        if is_swing_high:
            levels.append(PriceLevel(
                price=candles[i].high,
                level_type="resistance",
                source="swing_high",
                touch_count=1,
                strength=55,
            ))

        # Swing low: candle[i].low is lower than all neighbors
        is_swing_low = all(
            candles[i].low <= candles[i + j].low
            for j in range(-lookback, lookback + 1) if j != 0
        )
        if is_swing_low:
            levels.append(PriceLevel(
                price=candles[i].low,
                level_type="support",
                source="swing_low",
                touch_count=1,
                strength=55,
            ))

    return levels


def _repeated_touch_levels(candles: list[Candle], tolerance_pct: float = 0.3) -> list[PriceLevel]:
    """Find price levels touched 3+ times (within tolerance %).

    Uses a clustering approach: group highs and lows within tolerance,
    and if a cluster has 3+ touches, it becomes a level.
    """
    if len(candles) < 5:
        return []

    # Collect all highs and lows as candidate prices
    prices: list[tuple[float, str]] = []
    for c in candles:
        prices.append((c.high, "resistance"))
        prices.append((c.low, "support"))

    # Sort by price
    prices.sort(key=lambda p: p[0])

    levels: list[PriceLevel] = []
    used = [False] * len(prices)

    for i in range(len(prices)):
        if used[i]:
            continue
        cluster = [prices[i]]
        used[i] = True
        base = prices[i][0]
        if base == 0:
            continue
        tol = base * tolerance_pct / 100

        for j in range(i + 1, len(prices)):
            if used[j]:
                continue
            if abs(prices[j][0] - base) <= tol:
                cluster.append(prices[j])
                used[j] = True
            elif prices[j][0] > base + tol:
                break

        if len(cluster) >= 3:
            avg_price = sum(p[0] for p in cluster) / len(cluster)
            # Determine type by majority
            res_count = sum(1 for p in cluster if p[1] == "resistance")
            sup_count = len(cluster) - res_count
            level_type = "resistance" if res_count >= sup_count else "support"
            strength = min(80, 45 + len(cluster) * 5)
            levels.append(PriceLevel(
                price=round(avg_price, 4),
                level_type=level_type,
                source="repeated_touch",
                touch_count=len(cluster),
                strength=strength,
            ))

    return levels


def _overnight_levels(
    close: float | None,
    high: float | None,
    low: float | None,
) -> list[PriceLevel]:
    levels: list[PriceLevel] = []
    if close is not None:
        levels.append(PriceLevel(
            price=close,
            level_type="support",
            source="overnight",
            touch_count=1,
            strength=50,
        ))
    if high is not None:
        levels.append(PriceLevel(
            price=high,
            level_type="resistance",
            source="overnight",
            touch_count=1,
            strength=50,
        ))
    if low is not None:
        levels.append(PriceLevel(
            price=low,
            level_type="support",
            source="overnight",
            touch_count=1,
            strength=50,
        ))
    return levels


def _premarket_levels(high: float | None, low: float | None) -> list[PriceLevel]:
    levels: list[PriceLevel] = []
    if high is not None:
        levels.append(PriceLevel(
            price=high,
            level_type="resistance",
            source="premarket",
            touch_count=1,
            strength=45,
        ))
    if low is not None:
        levels.append(PriceLevel(
            price=low,
            level_type="support",
            source="premarket",
            touch_count=1,
            strength=45,
        ))
    return levels


def _nearest_below(levels: tuple[PriceLevel, ...], price: float) -> PriceLevel | None:
    for lv in levels:
        if lv.price < price:
            return lv
    return None


def _nearest_above(levels: tuple[PriceLevel, ...], price: float) -> PriceLevel | None:
    for lv in levels:
        if lv.price > price:
            return lv
    return None
