ALTER TABLE security_events ADD COLUMN actor_id TEXT REFERENCES users(id);
ALTER TABLE security_events ADD COLUMN actor_role TEXT;
ALTER TABLE security_events ADD COLUMN asset_id TEXT REFERENCES simulated_assets(id);
ALTER TABLE action_requests ADD COLUMN approved_hash TEXT;
ALTER TABLE action_requests ADD COLUMN approved_version INTEGER;
ALTER TABLE documents ADD COLUMN scan_decision TEXT CHECK(scan_decision IN ('allow','redact','review','block','error'));
CREATE INDEX idx_event_visibility ON security_events(asset_id, actor_id, created_at);
CREATE INDEX idx_requests_user_time ON requests(user_id,created_at);
