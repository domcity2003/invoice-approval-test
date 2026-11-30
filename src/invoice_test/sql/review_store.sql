CREATE TABLE IF NOT EXISTS sources (
    group_id TEXT PRIMARY KEY,
    body TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cases (
    id TEXT PRIMARY KEY,
    group_id TEXT NOT NULL,
    body TEXT NOT NULL,
    import_hash TEXT NOT NULL,
    vendor TEXT NOT NULL,
    number TEXT NOT NULL,
    invoice_id TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'REVIEW',
    import_order BIGINT NOT NULL UNIQUE,
    UNIQUE (vendor, number)
);

CREATE TABLE IF NOT EXISTS events (
    id BIGINT PRIMARY KEY,
    case_id TEXT NOT NULL,
    action TEXT NOT NULL,
    reviewer TEXT NOT NULL,
    rationale TEXT NOT NULL,
    created_at TEXT NOT NULL,
    snapshot TEXT NOT NULL,
    explanation TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS explanations (
    id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL,
    snapshot_hash TEXT NOT NULL,
    config_key TEXT NOT NULL,
    body TEXT NOT NULL
);
