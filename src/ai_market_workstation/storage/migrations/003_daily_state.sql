-- Daily State local snapshot schema.
-- This stores normalized Daily Attention / MV-TIC projection output only. It
-- must not contain broker account numbers, credentials, raw provider payloads,
-- orders, recommendations, or market-wide scan state.

CREATE TABLE IF NOT EXISTS daily_state_snapshots (
    id INTEGER PRIMARY KEY,
    scope_id TEXT NOT NULL,
    question TEXT NOT NULL,
    scope_symbols_json TEXT NOT NULL,
    enabled_watchlists_json TEXT NOT NULL,
    captured_at_utc TEXT NOT NULL,
    captured_at_israel TEXT NOT NULL,
    market_date_et TEXT NOT NULL,
    market_session TEXT NOT NULL,
    available INTEGER NOT NULL CHECK (available IN (0, 1)),
    limitations_json TEXT NOT NULL,
    daily_state_schema_version INTEGER NOT NULL,
    engine_version TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS daily_state_snapshot_symbols (
    id INTEGER PRIMARY KEY,
    snapshot_id INTEGER NOT NULL,
    ordinal INTEGER NOT NULL,
    symbol TEXT NOT NULL,
    sources_json TEXT NOT NULL,
    attention_lane TEXT NOT NULL,
    setup_kind TEXT NOT NULL,
    setup_status TEXT NOT NULL,
    confidence_score INTEGER,
    confidence_band TEXT NOT NULL,
    confidence_caps_json TEXT NOT NULL,
    support_anchor_price REAL,
    support_anchor_quality TEXT,
    resistance_anchor_price REAL,
    resistance_anchor_quality TEXT,
    invalidation_available INTEGER NOT NULL CHECK (invalidation_available IN (0, 1)),
    volume_state TEXT NOT NULL,
    catalyst_kind TEXT NOT NULL,
    session_state TEXT NOT NULL,
    limitations_json TEXT NOT NULL,
    provider_provenance_json TEXT NOT NULL,
    captured_at_utc TEXT NOT NULL,
    captured_at_israel TEXT NOT NULL,
    market_date_et TEXT NOT NULL,
    market_session TEXT NOT NULL,
    FOREIGN KEY(snapshot_id)
        REFERENCES daily_state_snapshots(id)
        ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_daily_state_snapshots_scope_captured
    ON daily_state_snapshots(scope_id, captured_at_utc, id);

CREATE INDEX IF NOT EXISTS idx_daily_state_snapshots_market_date
    ON daily_state_snapshots(market_date_et, captured_at_utc, id);

CREATE INDEX IF NOT EXISTS idx_daily_state_symbols_snapshot_ordinal
    ON daily_state_snapshot_symbols(snapshot_id, ordinal);

CREATE UNIQUE INDEX IF NOT EXISTS idx_daily_state_symbols_unique_symbol
    ON daily_state_snapshot_symbols(snapshot_id, symbol);
