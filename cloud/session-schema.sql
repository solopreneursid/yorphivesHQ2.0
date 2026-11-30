-- Mutable authentication metadata, separate from immutable organizational events.
CREATE TABLE IF NOT EXISTS hq2_owner_sessions_v1(
 digest TEXT PRIMARY KEY CHECK(length(digest)=64),
 expires_ms INTEGER NOT NULL CHECK(expires_ms>0)
);
CREATE INDEX IF NOT EXISTS hq2_owner_sessions_expiry ON hq2_owner_sessions_v1(expires_ms);
