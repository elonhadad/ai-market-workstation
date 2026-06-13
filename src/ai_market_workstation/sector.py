"""Sector, peer, and watchlist context."""

from __future__ import annotations

from dataclasses import dataclass

from ai_market_workstation.models import SectorContext, WatchlistItem, WatchlistSummary
from ai_market_workstation.router import DataRouter
from ai_market_workstation.taxonomy import cluster_for, taxonomy_for
from ai_market_workstation.technical import analyze_candles


@dataclass(frozen=True)
class _SymbolMove:
    change_pct: float | None
    fallback: bool
    unavailable: bool


def analyze_sector_context(symbol: str, router: DataRouter) -> SectorContext:
    upper = symbol.upper()
    profile = taxonomy_for(upper)
    group_name = profile.key if profile.key != "unknown" else None
    peers = tuple(item for item in profile.peers if item != upper)
    sector_symbols = profile.sector_symbols
    peer_moves = tuple((peer, _symbol_move(peer, router)) for peer in peers[:4])
    sector_moves = tuple((item, _symbol_move(item, router)) for item in sector_symbols)
    symbol_move = _symbol_move(upper, router)
    valid_peer_changes = [
        item.change_pct
        for _, item in peer_moves + sector_moves
        if item.change_pct is not None
    ]
    average_peer = sum(valid_peer_changes) / len(valid_peer_changes) if valid_peer_changes else None
    sector_trend = _trend(average_peer)
    divergence = _divergence(symbol_move.change_pct, average_peer)
    fallback_symbols = _dedupe(
        name for name, move in peer_moves + sector_moves if move.fallback and not move.unavailable
    )
    unavailable_symbols = _dedupe(name for name, move in peer_moves + sector_moves if move.unavailable)
    note = _note(
        upper,
        profile.label,
        profile.themes,
        sector_trend,
        divergence,
        average_peer,
        fallback_symbols,
        unavailable_symbols,
    )

    return SectorContext(
        group=group_name,
        peers=peers,
        sector_symbols=sector_symbols,
        average_peer_change_pct=average_peer,
        symbol_change_pct=symbol_move.change_pct,
        sector_trend=sector_trend,
        divergence=divergence,
        correlated_risk_cluster=profile.cluster,
        note=note,
    )


def analyze_watchlist(symbols: tuple[str, ...], router: DataRouter) -> WatchlistSummary:
    items = tuple(_watchlist_item(symbol.upper(), router) for symbol in symbols)
    with_changes = [item for item in items if item.change_pct is not None]
    strongest = tuple(sorted(with_changes, key=lambda item: item.change_pct or 0, reverse=True)[:3])
    weakest = tuple(sorted(with_changes, key=lambda item: item.change_pct or 0)[:3])
    unusual_volume = tuple(item for item in items if item.volume and item.volume >= 5_000_000)
    clusters = tuple(sorted({item.cluster for item in items if item.cluster}))
    divergences = []
    for item in items:
        context = analyze_sector_context(item.symbol, router)
        if context.divergence:
            divergences.append(f"{item.symbol}: {context.divergence}")
    note = f"{len(items)} symbols scanned; {len(unusual_volume)} show elevated mock/current volume."
    return WatchlistSummary(strongest, weakest, unusual_volume, tuple(divergences), clusters, note)


def _watchlist_item(symbol: str, router: DataRouter) -> WatchlistItem:
    quote = router.get_quote(symbol)
    candles = router.get_candles(symbol, "5 mins", extended_hours=True)
    technical = analyze_candles(candles.data)
    change = _change_from_candles(candles.data)
    volume = quote.data.volume if quote.data else None
    return WatchlistItem(symbol, change, volume, technical.trend, cluster_for(symbol))


def _symbol_move(symbol: str, router: DataRouter) -> _SymbolMove:
    result = router.get_candles(symbol, "5 mins", extended_hours=True)
    return _SymbolMove(
        change_pct=_change_from_candles(result.data),
        fallback=result.is_fallback,
        unavailable=not result.available,
    )


def _change_from_candles(candles) -> float | None:
    if not candles:
        return None
    first = candles[0]
    last = candles[-1]
    if not first.open:
        return None
    return ((last.close - first.open) / first.open) * 100


def _trend(change: float | None) -> str:
    if change is None:
        return "unknown"
    if change > 0.5:
        return "strong"
    if change < -0.5:
        return "weak"
    return "neutral"


def _divergence(symbol_change: float | None, peer_change: float | None) -> str | None:
    if symbol_change is None or peer_change is None:
        return None
    if symbol_change < -0.5 and peer_change > 0.5:
        return "stock weakness while sector remains strong"
    if symbol_change > 0.5 and peer_change < -0.5:
        return "stock strength while sector remains weak"
    return None


def _note(
    symbol: str,
    label: str,
    themes: tuple[str, ...],
    sector_trend: str,
    divergence: str | None,
    average_peer: float | None,
    fallback_symbols: tuple[str, ...] = (),
    unavailable_symbols: tuple[str, ...] = (),
) -> str:
    taxonomy = f"Taxonomy: {label}."
    theme_text = f" Themes: {', '.join(themes)}." if themes else ""
    limitation = _peer_data_limitation(fallback_symbols, unavailable_symbols)
    if average_peer is None:
        return f"{taxonomy}{theme_text} No reliable peer/sector data for {symbol}.{limitation}"
    base = f"Peer/sector basket is {sector_trend} at {average_peer:+.2f}% average move."
    if divergence:
        return f"{taxonomy}{theme_text} {base} Divergence: {divergence}.{limitation}"
    return f"{taxonomy}{theme_text} {base}{limitation}"


def _peer_data_limitation(fallback_symbols: tuple[str, ...], unavailable_symbols: tuple[str, ...]) -> str:
    fallback_symbols = _dedupe(fallback_symbols)
    unavailable_symbols = _dedupe(unavailable_symbols)
    notes: list[str] = []
    if unavailable_symbols:
        notes.append(f" Some peer/sector data was unavailable: {', '.join(unavailable_symbols)}.")
    if fallback_symbols:
        notes.append(
            " Some peer/sector data was unavailable from the primary provider and used fallback sources: "
            f"{', '.join(fallback_symbols)}."
        )
    return "".join(notes)


def _dedupe(items) -> tuple[str, ...]:
    return tuple(dict.fromkeys(items))
