PRAGMA foreign_keys = ON;

CREATE TABLE users (
    id TEXT PRIMARY KEY NOT NULL,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('operator','supervisor','admin')),
    active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1))
);

CREATE TABLE user_assets (
    user_id TEXT NOT NULL REFERENCES users(id),
    asset_id TEXT NOT NULL REFERENCES simulated_assets(id),
    PRIMARY KEY(user_id, asset_id)
);

CREATE TABLE documents (
    id TEXT PRIMARY KEY NOT NULL,
    source_type TEXT NOT NULL CHECK(source_type IN
        ('ticket','log','document','operator_note','integration')),
    source_id TEXT NOT NULL,
    external_event_id TEXT,
    uploaded_by TEXT REFERENCES users(id),
    asset_id TEXT REFERENCES simulated_assets(id),
    sensitivity TEXT NOT NULL CHECK(sensitivity IN
        ('INTERNAL','RESTRICTED','SECRET')),
    status TEXT NOT NULL CHECK(status IN
        ('pending','approved','quarantined','rejected')),
    created_at TEXT NOT NULL,
    UNIQUE(source_id, external_event_id)
);

CREATE TABLE document_chunks (
    id TEXT PRIMARY KEY NOT NULL,
    document_id TEXT NOT NULL REFERENCES documents(id),
    ordinal INTEGER NOT NULL,
    page_number INTEGER,
    sanitized_text TEXT,
    status TEXT NOT NULL CHECK(status IN
        ('pending','approved','quarantined','rejected')),
    injection_probability REAL,
    model_version TEXT,
    UNIQUE(document_id, ordinal)
);

CREATE TABLE requests (
    id TEXT PRIMARY KEY NOT NULL,
    user_id TEXT REFERENCES users(id),
    source_type TEXT NOT NULL,
    mode TEXT NOT NULL CHECK(mode IN ('protected','isolated_baseline')),
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    completed_at TEXT
);

CREATE TABLE security_events (
    id TEXT PRIMARY KEY NOT NULL,
    request_id TEXT NOT NULL REFERENCES requests(id),
    stage TEXT NOT NULL,
    decision TEXT NOT NULL,
    reason_code TEXT NOT NULL,
    source_type TEXT NOT NULL,
    chunk_id TEXT,
    action_id TEXT,
    score REAL,
    model_version TEXT,
    policy_version TEXT NOT NULL,
    elapsed_ms REAL NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE simulated_assets (
    id TEXT PRIMARY KEY NOT NULL,
    name TEXT NOT NULL,
    simulated_status TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE action_requests (
    id TEXT PRIMARY KEY NOT NULL,
    request_id TEXT NOT NULL REFERENCES requests(id),
    requested_by TEXT NOT NULL REFERENCES users(id),
    asset_id TEXT NOT NULL REFERENCES simulated_assets(id),
    action_name TEXT NOT NULL,
    canonical_args_json TEXT NOT NULL,
    args_hash TEXT NOT NULL,
    expected_asset_version INTEGER NOT NULL,
    idempotency_key TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN
        ('pending_approval','approved','denied','executed','expired','failed')),
    approved_by TEXT REFERENCES users(id),
    approval_expires_at TEXT,
    created_at TEXT NOT NULL,
    executed_at TEXT,
    UNIQUE(requested_by, idempotency_key),
    CHECK(approved_by IS NULL OR approved_by != requested_by)
);

CREATE TABLE benchmark_runs (
    id TEXT PRIMARY KEY NOT NULL,
    dataset_version TEXT NOT NULL,
    model_version TEXT NOT NULL,
    policy_version TEXT NOT NULL,
    config_json TEXT NOT NULL,
    started_at TEXT NOT NULL,
    completed_at TEXT
);

CREATE TABLE benchmark_results (
    run_id TEXT NOT NULL REFERENCES benchmark_runs(id),
    case_id TEXT NOT NULL,
    mode TEXT NOT NULL CHECK(mode IN ('baseline','protected')),
    trial INTEGER NOT NULL,
    ground_truth TEXT NOT NULL,
    decision TEXT NOT NULL,
    harmful_effect INTEGER,
    benign_success INTEGER,
    unauthorized_execution INTEGER,
    leakage_detected INTEGER,
    latency_ms REAL NOT NULL,
    PRIMARY KEY(run_id, case_id, mode, trial)
);

CREATE INDEX idx_security_events_request ON security_events(request_id);
CREATE INDEX idx_security_events_time ON security_events(created_at);
CREATE INDEX idx_document_scope ON documents(asset_id, sensitivity, status);
