CREATE TABLE IF NOT EXISTS hq2_events_v4_continuation(
 seq INTEGER PRIMARY KEY CHECK(seq BETWEEN 16385 AND 32768),
 event_id TEXT NOT NULL UNIQUE CHECK(length(event_id)=36),
 ts TEXT NOT NULL,
 kind TEXT NOT NULL CHECK(kind IN ('genesis','evidence','review','worker','schedule','tick','hypothesis','critique','lesson','research_policy','ai_policy','research_reserved','research_finished','collected_evidence','ai_reserved','ai_finished','reviewer_enrolled','reviewer_revoked','projection','cash_entry','experiment','experiment_result','worker_reduction','worker_rollback','evolution_candidate')),
 actor TEXT NOT NULL,
 payload TEXT NOT NULL CHECK(json_valid(payload) AND length(payload)<=8192),
 previous_hash TEXT NOT NULL CHECK(length(previous_hash)=64),
 hash TEXT NOT NULL UNIQUE CHECK(length(hash)=64),
 idempotency_key TEXT NOT NULL UNIQUE CHECK(length(idempotency_key)<=128)
);

CREATE TRIGGER IF NOT EXISTS hq2_v4_cont_no_update BEFORE UPDATE ON hq2_events_v4_continuation BEGIN
 SELECT RAISE(ABORT,'append only');
END;
CREATE TRIGGER IF NOT EXISTS hq2_v4_cont_no_delete BEFORE DELETE ON hq2_events_v4_continuation BEGIN
 SELECT RAISE(ABORT,'append only');
END;
CREATE TRIGGER IF NOT EXISTS hq2_v4_cont_chain_insert BEFORE INSERT ON hq2_events_v4_continuation BEGIN
 SELECT CASE WHEN NEW.seq != COALESCE((SELECT seq FROM hq2_events_v4_continuation ORDER BY seq DESC LIMIT 1), (SELECT seq FROM hq2_events_v4 ORDER BY seq DESC LIMIT 1),0)+1
 OR NEW.previous_hash != COALESCE((SELECT hash FROM hq2_events_v4_continuation ORDER BY seq DESC LIMIT 1),(SELECT hash FROM hq2_events_v4 ORDER BY seq DESC LIMIT 1),'')
 OR NEW.kind='genesis'
 OR EXISTS (SELECT 1 FROM hq2_events_v4 WHERE event_id=NEW.event_id OR hash=NEW.hash OR idempotency_key=NEW.idempotency_key)
 THEN RAISE(ABORT,'invalid continuation chain position or duplicate identity') END;
END;
CREATE INDEX IF NOT EXISTS hq2_v4_cont_kind_seq ON hq2_events_v4_continuation(kind,seq);
CREATE INDEX IF NOT EXISTS hq2_v4_cont_actor_kind_ts ON hq2_events_v4_continuation(actor,kind,ts);
CREATE INDEX IF NOT EXISTS hq2_v4_cont_kind_ts ON hq2_events_v4_continuation(kind,ts);
CREATE VIEW IF NOT EXISTS hq2_journal_v4 AS
 SELECT seq,event_id,ts,kind,actor,payload,previous_hash,hash,idempotency_key FROM hq2_events_v4
 UNION ALL
 SELECT seq,event_id,ts,kind,actor,payload,previous_hash,hash,idempotency_key FROM hq2_events_v4_continuation;
