"""Basic contradiction detection."""

from __future__ import annotations

from ai_market_workstation.models import Contradiction, NewsSummary, SectorContext, TechnicalSummary


def detect_contradictions(
    technical: TechnicalSummary,
    news: NewsSummary,
    sector: SectorContext,
) -> tuple[Contradiction, ...]:
    contradictions: list[Contradiction] = []

    if technical.trend == "down" and not news.has_strong_company_catalyst:
        contradictions.append(
            Contradiction(
                "bearish_price_neutral_news",
                "Bearish price action but no strong company-specific news catalyst was found.",
                -5,
            )
        )
    if technical.trend == "up" and not technical.volume_available:
        contradictions.append(
            Contradiction(
                "bullish_move_weak_volume",
                "Bullish intraday move but volume confirmation is weak or missing.",
                -5,
            )
        )
    if sector.divergence:
        contradictions.append(
            Contradiction(
                "sector_stock_divergence",
                sector.divergence,
                -6,
            )
        )

    return tuple(contradictions)
