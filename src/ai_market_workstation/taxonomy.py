"""Symbol taxonomy used by sector, narrative, and memory engines."""

from __future__ import annotations

from ai_market_workstation.models import TaxonomyProfile


TAXONOMY: tuple[TaxonomyProfile, ...] = (
    TaxonomyProfile(
        key="bitcoin_infrastructure",
        label="Bitcoin infrastructure / HPC compute",
        symbols=("IREN",),
        peers=("CLSK", "MARA", "RIOT", "CORZ"),
        sector_symbols=("IBIT", "WGMI"),
        cluster="bitcoin_and_ai_compute",
        narrative_tags=("bitcoin_linked_momentum", "ai_infrastructure_rotation"),
        themes=("bitcoin infrastructure", "HPC / AI compute", "AI infrastructure"),
    ),
    TaxonomyProfile(
        key="memory_semiconductors",
        label="Memory semiconductors",
        symbols=("MU", "DRAM", "SNDK"),
        peers=("WDC", "STX", "INTC"),
        sector_symbols=("SOXX", "SMH"),
        cluster="memory_semiconductors",
        narrative_tags=("memory_recovery_cycle", "semiconductor_weakness"),
        themes=("DRAM/NAND pricing", "memory recovery cycle", "semiconductor supply/demand"),
    ),
    TaxonomyProfile(
        key="ai_compute_semiconductors",
        label="AI compute semiconductors",
        symbols=("INTC", "NVDA", "AMD"),
        peers=("MU", "SNDK", "SMH", "SOXX"),
        sector_symbols=("SOXX", "SMH", "SOXL"),
        cluster="semiconductors_and_ai",
        narrative_tags=("ai_infrastructure_rotation", "semiconductor_weakness", "china_export_fears"),
        themes=("AI accelerators", "data-center compute", "semiconductor leadership"),
    ),
    TaxonomyProfile(
        key="consumer_payments",
        label="Consumer payments",
        symbols=("PYPL",),
        peers=("SQ", "AFRM", "V", "MA"),
        sector_symbols=("QQQ", "SPY"),
        cluster="payments_growth",
        narrative_tags=("consumer_spending", "risk_off_rotation"),
        themes=("checkout volume", "consumer spending", "fintech competition"),
    ),
    TaxonomyProfile(
        key="cloud_software",
        label="Cloud software",
        symbols=("GOOGL", "MSFT", "CRM", "SNOW"),
        peers=("NOW", "ORCL", "ADBE"),
        sector_symbols=("IGV", "QQQ"),
        cluster="cloud_software",
        narrative_tags=("ai_infrastructure_rotation", "risk_off_rotation"),
        themes=("cloud demand", "software multiples", "AI platform spending"),
    ),
)

DEFAULT_PROFILE = TaxonomyProfile(
    key="unknown",
    label="Unclassified symbol",
    symbols=(),
    peers=(),
    sector_symbols=("SPY", "QQQ"),
    cluster=None,
    narrative_tags=("risk_off_rotation",),
    themes=("broad market context",),
)


def taxonomy_for(symbol: str) -> TaxonomyProfile:
    upper = symbol.upper()
    for profile in TAXONOMY:
        if upper in profile.symbols:
            return profile
    return DEFAULT_PROFILE


def cluster_for(symbol: str) -> str | None:
    return taxonomy_for(symbol).cluster
