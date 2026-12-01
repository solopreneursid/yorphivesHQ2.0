// D1-compatible binding adapter. All writes use a single atomic CAS statement.
export class D1Storage {
 constructor(db){this.db=db;}
 query(sql,...params){return this.db.prepare(sql).bind(...params);}
 async head(){return this.query("SELECT * FROM hq2_journal_v4 ORDER BY seq DESC LIMIT 1").first();}
 async at(seq){return this.query("SELECT * FROM hq2_journal_v4 WHERE seq=?",seq).first();}
 async byKey(key){return this.query("SELECT * FROM hq2_journal_v4 WHERE idempotency_key=?",key).first();}
 async byId(id){return this.query("SELECT * FROM hq2_journal_v4 WHERE event_id=?",id).first();}
 async latest(kind){return this.query("SELECT * FROM hq2_journal_v4 WHERE kind=? ORDER BY seq DESC LIMIT 1",kind).first();}
 async latestFor(kind,field,id){if(!["evidence_id","hypothesis_id","source_id","case_id","reservation_id","reviewer_id","experiment_id","worker_id","reduction_id"].includes(field))throw new Error("invalid field");return this.query("SELECT * FROM hq2_journal_v4 WHERE kind=? AND json_extract(payload,?)=? ORDER BY seq DESC LIMIT 1",kind,"$."+field,id).first();}
 async count(kind){return (await this.query("SELECT count(*) AS n FROM hq2_journal_v4 WHERE kind=?",kind).first()).n;}
 async rows(after,limit){return (await this.query("SELECT * FROM hq2_journal_v4 WHERE seq>? ORDER BY seq LIMIT ?",after,limit).all()).results;}
 async evidenceAfter(after,limit){return (await this.query("SELECT * FROM hq2_journal_v4 WHERE kind IN ('evidence','collected_evidence') AND seq>? ORDER BY seq LIMIT ?",after,limit).all()).results;}
 async marketEvidence(limit){return (await this.query("SELECT * FROM hq2_journal_v4 WHERE kind=\'evidence\' AND json_type(payload,\'$.market\')=\'object\' ORDER BY seq DESC LIMIT ?",limit).all()).results;}
 async recentEvidence(limit){return (await this.query("SELECT * FROM hq2_journal_v4 WHERE kind IN ('evidence','collected_evidence') ORDER BY seq DESC LIMIT ?",limit).all()).results;}
 async workers(){return (await this.query("SELECT w.* FROM hq2_journal_v4 w WHERE w.kind='worker' AND NOT EXISTS (SELECT 1 FROM hq2_journal_v4 r WHERE r.kind='worker_reduction' AND json_extract(r.payload,'$.worker_id')=w.event_id AND NOT EXISTS (SELECT 1 FROM hq2_journal_v4 b WHERE b.kind='worker_rollback' AND json_extract(b.payload,'$.reduction_id')=r.event_id)) ORDER BY w.seq LIMIT 16").all()).results;}
 async countActorSince(kind,actor,since){return (await this.query("SELECT count(*) AS n FROM hq2_journal_v4 WHERE kind=? AND actor=? AND ts>=?",kind,actor,since).first()).n;}
 async countSince(kind,since){return (await this.query("SELECT count(*) AS n FROM hq2_journal_v4 WHERE kind=? AND ts>=?",kind,since).first()).n;}
 async byKind(kind,limit=64){return (await this.query("SELECT * FROM hq2_journal_v4 WHERE kind=? ORDER BY seq DESC LIMIT ?",kind,limit).all()).results;}
 async append(e){
  const table=e.seq<=16384?"hq2_events_v4":"hq2_events_v4_continuation";
  const r=await this.query("INSERT INTO "+table+"(seq,event_id,ts,kind,actor,payload,previous_hash,hash,idempotency_key) SELECT ?,?,?,?,?,?,?,?,? WHERE COALESCE((SELECT seq FROM hq2_journal_v4 ORDER BY seq DESC LIMIT 1),0)=? AND COALESCE((SELECT hash FROM hq2_journal_v4 ORDER BY seq DESC LIMIT 1),?)=? AND NOT EXISTS(SELECT 1 FROM hq2_journal_v4 WHERE idempotency_key=?)",e.seq,e.event_id,e.ts,e.kind,e.actor,e.payload,e.previous_hash,e.hash,e.idempotency_key,e.seq-1,"0".repeat(64),e.previous_hash,e.idempotency_key).run();
  return r.meta.changes===1;
 }
}
