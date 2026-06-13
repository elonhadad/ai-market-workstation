"""News relevance and source-quality scoring."""

from __future__ import annotations

from dataclasses import replace

from ai_market_workstation.models import NewsItem, NewsSummary

GENERIC_PHRASES = (
    "s&p 500 stocks are moving",
    "stocks are moving",
    "stock market today",
    "market summary",
    "broader market",
    "dow jones",
    "nasdaq composite",
    "wall street",
    "pre-market most active",
    "premarket movers",
    "why these stocks",
)

CLICKBAIT_PHRASES = (
    "whale activity",
    "unusual options",
    "what's going on",
    "what is going on",
    "why is",
    "why shares",
    "why the stock",
    "stocks to watch",
    "today's session",
    "against competitors",
    "performance against",
)

COMPANY_EVENT_TERMS = (
    "earnings",
    "guidance",
    "revenue",
    "margin",
    "contract",
    "partnership",
    "customer",
    "capacity",
    "expands",
    "launches",
    "raises",
    "cuts",
    "upgrade",
    "downgrade",
    "price target",
    "sec",
    "files",
    "acquisition",
    "lawsuit",
    "offering",
    "convertible",
    "senior notes",
    "notes due",
    "priced",
    "prices",
    "upsized",
    "debt",
    "financing",
)

SOURCE_QUALITY = {
    "official": 95,
    "high": 85,
    "medium": 60,
    "low": 35,
    "speculative": 20,
}

SECTOR_TERMS = {
    "semiconductor": {"semiconductor", "chip", "chips", "memory", "dram", "nand", "ai"},
    "payments": {"payments", "fintech", "checkout", "merchant", "digital wallet"},
    "bitcoin_infrastructure": {"bitcoin", "btc", "miner", "mining", "hashrate", "hpc", "gpu", "data center", "compute"},
    "cloud_software": {"cloud", "software", "subscription", "saas", "ai platform"},
}


def analyze_news(symbol: str, items: list[NewsItem] | None) -> NewsSummary:
    scored = tuple(sorted((_score_item(symbol.upper(), item) for item in items or []), key=lambda item: item.relevance_score, reverse=True))
    top_items = scored[:3]
    generic_count = sum(1 for item in scored if item.is_generic)
    low_quality_count = sum(1 for item in scored if "low_quality" in item.quality_flags)
    strong_company_count = sum(
        1 for item in scored if item.classification == "company_specific" and item.relevance_score >= 70
    )
    sector_count = sum(1 for item in scored if item.classification == "sector")
    average = int(sum(item.relevance_score for item in scored) / len(scored)) if scored else 0
    average_quality = int(sum(item.quality_score for item in scored) / len(scored)) if scored else 0
    confidence_impact = _confidence_impact(scored, strong_company_count, generic_count, low_quality_count)

    if strong_company_count:
        explanation = "Strong company-specific news is present, with weaker finance headlines discounted."
    elif sector_count:
        explanation = "News is mostly sector-related; no strong company-specific catalyst was found."
    elif generic_count or low_quality_count:
        explanation = "Available headlines are generic, clickbait-like, or weakly relevant; no strong company-specific catalyst was found."
    else:
        explanation = "No strong company-specific catalyst was found."

    return NewsSummary(
        items=scored,
        top_items=top_items,
        strong_company_specific_count=strong_company_count,
        sector_specific_count=sector_count,
        generic_count=generic_count,
        low_quality_count=low_quality_count,
        average_relevance=average,
        average_quality=average_quality,
        has_strong_company_catalyst=strong_company_count > 0,
        confidence_impact=confidence_impact,
        explanation=explanation,
    )


def _score_item(symbol: str, item: NewsItem) -> NewsItem:
    headline = item.headline.lower()
    generic = any(phrase in headline for phrase in GENERIC_PHRASES)
    clickbait = any(phrase in headline for phrase in CLICKBAIT_PHRASES)
    mentions_symbol = symbol.lower() in headline
    event_specific = any(term in headline for term in COMPANY_EVENT_TERMS)
    company_specific = mentions_symbol and event_specific
    sector_specific = item.classification == "sector" or _has_sector_term(headline)
    source_quality = SOURCE_QUALITY.get(item.reliability, 50)
    flags: list[str] = []

    score = 30
    classification = item.classification
    if generic:
        score -= 25
        classification = "low_relevance"
        flags.append("generic")
    if clickbait:
        score -= 25
        flags.append("clickbait_or_weak_headline")
    if item.classification == "company_specific" and not mentions_symbol:
        score -= 15
        flags.append("provider_company_tag_without_symbol_mention")
    if sector_specific:
        score += 15
        classification = "sector" if not company_specific else classification
    if company_specific:
        score += 35
        classification = "company_specific"
    elif mentions_symbol:
        score += 18
        flags.append("symbol_mentioned_without_clear_catalyst")
    if event_specific:
        score += 15
    if item.reliability in {"official", "high"}:
        score += 10
    elif item.reliability in {"low", "speculative"}:
        score -= 15

    if generic and not mentions_symbol:
        score = min(score, 30)
    if clickbait and not event_specific:
        score = min(score, 45)
    if score < 50:
        classification = "low_relevance"
        flags.append("low_quality")

    score = max(0, min(100, score))
    impact = max(-10, min(10, (score - 50) // 5))
    return replace(
        item,
        classification=classification,
        relevance_score=score,
        impact_score=impact,
        is_generic=generic,
        quality_score=source_quality if not flags else max(0, source_quality - 20),
        quality_flags=tuple(dict.fromkeys(flags)),
    )


def _has_sector_term(headline: str) -> bool:
    return any(term in headline for terms in SECTOR_TERMS.values() for term in terms)


def _confidence_impact(
    items: tuple[NewsItem, ...],
    strong_company_count: int,
    generic_count: int,
    low_quality_count: int,
) -> int:
    if not items:
        return -8
    if strong_company_count:
        return 4 if low_quality_count else 6
    if generic_count == len(items):
        return -8
    if low_quality_count == len(items):
        return -8
    if low_quality_count:
        return -5
    if generic_count:
        return -4
    return 0
