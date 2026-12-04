CREATE TABLE login_limits (
    client TEXT PRIMARY KEY NOT NULL,
    expires_at INTEGER NOT NULL,
    attempts INTEGER NOT NULL
);
CREATE INDEX idx_login_limits_expiry ON login_limits(expires_at);
