-- PI-2 local portfolio history schema.
-- This stores normalized engine output only. It must not contain broker account
-- numbers, credentials, raw provider payloads, or order/trading state.

CREATE TABLE IF NOT EXISTS portfolio_history_snapshots (
    id INTEGER PRIMARY KEY,
    portfolio_scope_id TEXT NOT NULL,
    account_alias_hash TEXT,
    scope_label TEXT,
    snapshot_kind TEXT NOT NULL CHECK (
        snapshot_kind IN ('capture', 'review', 'manual_validation')
    ),
    review_note TEXT,
    captured_at_utc TEXT NOT NULL,
    captured_at_israel TEXT NOT NULL,
    market_date_et TEXT NOT NULL,
    market_session TEXT NOT NULL,
    source TEXT NOT NULL,
    positions_provider TEXT NOT NULL,
    positions_freshness TEXT NOT NULL,
    positions_timestamp TEXT,
    position_count INTEGER NOT NULL,
    total_market_value REAL,
    total_broker_reported_pnl REAL,
    total_estimated_pnl REAL,
    portfolio_confidence INTEGER NOT NULL,
    confidence_band TEXT NOT NULL,
    limitations_json TEXT NOT NULL,
    snapshot_schema_version INTEGER NOT NULL,
    engine_version TEXT NOT NULL,
    confidence_model_version TEXT NOT NULL,
    pi_version TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS portfolio_history_snapshot_positions (
    id INTEGER PRIMARY KEY,
    snapshot_id INTEGER NOT NULL,
    canonical_symbol TEXT NOT NULL,
    provider_symbol TEXT NOT NULL,
    instrument_id TEXT,
    currency TEXT NOT NULL,
    security_type TEXT NOT NULL,
    quantity REAL NOT NULL,
    market_value REAL,
    broker_pnl REAL,
    broker_pnl_pct REAL,
    pnl_source TEXT NOT NULL,
    support_distance_pct REAL,
    support REAL,
    latest_price REAL,
    technical_score INTEGER,
    technical_trend TEXT,
    attention_score REAL,
    data_quality_score REAL,
    health_score_inputs_json TEXT NOT NULL,
    confidence_score INTEGER NOT NULL,
    confidence_band TEXT NOT NULL,
    freshness TEXT NOT NULL,
    data_quality_flags_json TEXT NOT NULL,
    limitations_json TEXT NOT NULL,
    FOREIGN KEY(snapshot_id)
        REFERENCES portfolio_history_snapshots(id)
        ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS portfolio_history_snapshot_rankings (
    id INTEGER PRIMARY KEY,
    snapshot_id INTEGER NOT NULL,
    ranking_name TEXT NOT NULL CHECK (
        ranking_name IN (
            'attention_first',
            'biggest_damage',
            'closest_to_support',
            'weakest_technical',
            'strongest_technical',
            'largest_exposure',
            'carrying_positive_contributor'
        )
    ),
    ranking_method TEXT NOT NULL,
    ranking_version TEXT NOT NULL,
    canonical_symbol TEXT NOT NULL,
    rank INTEGER NOT NULL,
    score REAL NOT NULL,
    label TEXT NOT NULL,
    evidence_json TEXT NOT NULL,
    limitations_json TEXT NOT NULL,
    FOREIGN KEY(snapshot_id)
        REFERENCES portfolio_history_snapshots(id)
        ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_portfolio_history_snapshots_scope_captured
    ON portfolio_history_snapshots(portfolio_scope_id, captured_at_utc);

CREATE INDEX IF NOT EXISTS idx_portfolio_history_snapshots_scope_market_date
    ON portfolio_history_snapshots(
        portfolio_scope_id,
        market_date_et,
        snapshot_kind
    );

CREATE INDEX IF NOT EXISTS idx_portfolio_history_positions_symbol_snapshot
    ON portfolio_history_snapshot_positions(canonical_symbol, snapshot_id);

CREATE INDEX IF NOT EXISTS idx_portfolio_history_rankings_snapshot_name
    ON portfolio_history_snapshot_rankings(snapshot_id, ranking_name);

CREATE UNIQUE INDEX IF NOT EXISTS idx_portfolio_history_positions_unique_symbol
    ON portfolio_history_snapshot_positions(snapshot_id, canonical_symbol);

CREATE UNIQUE INDEX IF NOT EXISTS idx_portfolio_history_rankings_unique_rank
    ON portfolio_history_snapshot_rankings(snapshot_id, ranking_name, rank);

CREATE UNIQUE INDEX IF NOT EXISTS idx_portfolio_history_rankings_unique_symbol
    ON portfolio_history_snapshot_rankings(
        snapshot_id,
        ranking_name,
        canonical_symbol
    );
