-- Phase 1 schema proposal. No live provider ingestion is implemented here.

CREATE TABLE IF NOT EXISTS quotes (
    id INTEGER PRIMARY KEY,
    symbol TEXT NOT NULL,
    last REAL,
    volume INTEGER,
    provider TEXT NOT NULL,
    freshness TEXT NOT NULL,
    timestamp TEXT,
    latency_ms INTEGER,
    cached INTEGER NOT NULL DEFAULT 0,
    raw_payload TEXT
);

CREATE TABLE IF NOT EXISTS candles (
    id INTEGER PRIMARY KEY,
    symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    extended_hours INTEGER NOT NULL DEFAULT 0,
    timestamp TEXT NOT NULL,
    open REAL NOT NULL,
    high REAL NOT NULL,
    low REAL NOT NULL,
    close REAL NOT NULL,
    volume INTEGER NOT NULL,
    provider TEXT NOT NULL,
    raw_payload TEXT
);

CREATE TABLE IF NOT EXISTS news_items (
    id INTEGER PRIMARY KEY,
    symbol TEXT NOT NULL,
    headline TEXT NOT NULL,
    source TEXT NOT NULL,
    url TEXT,
    published_at TEXT,
    reliability TEXT,
    classification TEXT,
    relevance_score REAL,
    impact_score REAL,
    narrative_tags TEXT,
    raw_payload TEXT
);

CREATE TABLE IF NOT EXISTS positions (
    id INTEGER PRIMARY KEY,
    account_id TEXT,
    symbol TEXT NOT NULL,
    quantity REAL NOT NULL,
    average_cost REAL NOT NULL,
    market_value REAL,
    unrealized_pnl REAL,
    unrealized_pnl_pct REAL,
    provider TEXT NOT NULL,
    snapshot_time TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS portfolio_snapshots (
    id INTEGER PRIMARY KEY,
    account_id TEXT,
    totals TEXT,
    concentration_by_symbol TEXT,
    concentration_by_group TEXT,
    correlation_clusters TEXT,
    provider TEXT NOT NULL,
    snapshot_time TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS provider_health (
    id INTEGER PRIMARY KEY,
    provider TEXT NOT NULL,
    capability TEXT NOT NULL,
    status TEXT NOT NULL,
    latency_ms INTEGER,
    failure_count INTEGER NOT NULL DEFAULT 0,
    stale_count INTEGER NOT NULL DEFAULT 0,
    reliability_score REAL,
    checked_at TEXT NOT NULL,
    error TEXT
);

CREATE TABLE IF NOT EXISTS provider_disagreements (
    id INTEGER PRIMARY KEY,
    symbol TEXT NOT NULL,
    data_type TEXT NOT NULL,
    providers TEXT NOT NULL,
    observed_values TEXT NOT NULL,
    severity TEXT NOT NULL,
    observed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS analysis_results (
    id INTEGER PRIMARY KEY,
    request_text TEXT NOT NULL,
    mode TEXT NOT NULL,
    intent TEXT,
    symbols TEXT NOT NULL,
    response TEXT NOT NULL,
    confidence INTEGER NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS analysis_provenance (
    id INTEGER PRIMARY KEY,
    analysis_id INTEGER,
    provider TEXT NOT NULL,
    capability TEXT NOT NULL,
    timestamp TEXT,
    freshness TEXT NOT NULL,
    cached INTEGER NOT NULL DEFAULT 0,
    fallback_chain TEXT,
    confidence_impact INTEGER,
    raw_payload_ref TEXT,
    FOREIGN KEY (analysis_id) REFERENCES analysis_results(id)
);

CREATE TABLE IF NOT EXISTS market_memory_entries (
    id INTEGER PRIMARY KEY,
    symbol_or_group TEXT NOT NULL,
    memory_type TEXT NOT NULL,
    summary TEXT NOT NULL,
    narrative_tags TEXT,
    confidence_at_time INTEGER,
    outcome_status TEXT,
    evidence_refs TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS analysis_outcomes (
    id INTEGER PRIMARY KEY,
    analysis_id INTEGER,
    symbol TEXT NOT NULL,
    horizon TEXT NOT NULL,
    observed_move REAL,
    outcome_label TEXT,
    notes TEXT,
    evaluated_at TEXT NOT NULL,
    FOREIGN KEY (analysis_id) REFERENCES analysis_results(id)
);

CREATE TABLE IF NOT EXISTS narrative_history (
    id INTEGER PRIMARY KEY,
    narrative_tag TEXT NOT NULL,
    symbols_or_groups TEXT NOT NULL,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    strength_score REAL,
    evidence_count INTEGER,
    status TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS earnings_reactions (
    id INTEGER PRIMARY KEY,
    symbol TEXT NOT NULL,
    event_date TEXT NOT NULL,
    expected_move REAL,
    actual_move REAL,
    volume_reaction TEXT,
    narrative_tags TEXT,
    interpretation TEXT,
    outcome_label TEXT
);

CREATE TABLE IF NOT EXISTS pattern_observations (
    id INTEGER PRIMARY KEY,
    symbol TEXT NOT NULL,
    pattern_type TEXT NOT NULL,
    setup_context TEXT,
    confidence_at_time INTEGER,
    result TEXT,
    horizon TEXT,
    notes TEXT,
    observed_at TEXT NOT NULL
);
