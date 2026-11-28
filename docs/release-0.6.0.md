# Release 0.6.0 — YorpResearch and trust controls

Scope: the new greenfield yorphivesHQ2.0 project only. Zero paid external services, no model download, no third-party Python packages. The immutable genesis policy remains compatible with v0.5.0. It continues to deny generic network execution; the new owner-only research command is a separate narrow capability. No worker or scheduler network permission is introduced. No real source is enrolled by default.

## YorpResearch

- Exact URL registration with owner credential at CLI; source rationale, ID, and disable event. Local administrative library calls assume trusted OS access as in prior versions.
- HTTPS GET port 443 only, no redirects, query, fragment, credentials, literal IP, or proxy. Validate all DNS answers; reject non-public and multicast answers; connect to a validated numeric IPv4 address while preserving TLS hostname verification. IPv6-only sites are intentionally unsupported. Host egress filtering and routing verification are still necessary on deployment.
- One concurrent collection, sixteen lifetime enrolled sources, eight attempts per rolling day, six-hour per-source cooldown, 256 KiB response-body ceiling, 15-second subprocess deadline. Failed/interrupted reservations count toward budget. Body budget is not total wire traffic (headers/TLS/DNS overhead are excluded). Only uncompressed text/plain, text/html and application/json accepted. HTML stored as inert text excerpt, never evaluated. No browser automation or crawling.
- Conditional GET using ETag/Last-Modified; SHA-256 body deduplication; unreviewed evidence records include URL, retrieval timestamp, content type, body size and hash. At most 4,000 decoded characters retained; full response is deliberately not stored. The digest alone cannot independently reconstruct or validate the original response. Disable in-flight prevents evidence admission but does not undo an already-started GET.
- Live public HTTPS not exercised; transport/security behavior tested with controlled fixtures and actual subprocess rejection of invalid IP URL. No web/source terms or robots enforcement automated; owner must check before collection. No automatic source discovery, autonomous market research or claim validation yet.

## Credential and review lifecycle

Owner rotation, separate recovery enrollment and one-time recovery are transactionally journaled. Tokens are high entropy; only digests are persisted. Rotate invalidates previous recovery enrollment; recover invalidates old owner and recovery token. Recovery requires the original trusted OS owner. Already admitted commands may finish; revocation is not process termination. Backups containing earlier state may restore old credentials; treat restored databases as sensitive and rotate after recovery. No privileged OS-account compromise protection.

Authenticated reviewers use scoped local credentials (32 lifetime entries, 24 attestations per reviewer per day), separate from workers and owner. Existing socket accepts exact review envelope; no owner API. New collected evidence requires authenticated review. Legacy operator reviews remain distinguishable, cannot impersonate reserved reviewer IDs or replace authenticated attestations. Revocation stops future attestations, does not retroactively erase prior review history. Credential ownership is not verified subject expertise or independent human oversight. Separate host OS accounts and socket ACLs still need verification; current tests use local sockets under the test account.

## Model qualification and storage efficiency

Three exact-match fixture questions (arithmetic, source extraction, unknown handling), versioned and hashed. Uses existing inference reservation/caching/sandbox; records partial results and unmeasured cached latencies; no automatic model selection or promotion. Fixture tests are not real AI evaluation. Model execution still requires installed qualified runner/weights and verified host sandbox. Journal verification now streams events with constant extra memory per record; evidence state queries only relevant events. This is not log compaction, archival or a hard aggregate storage quota. Verification remains O(n) time.

## Verification

66 automated tests passed (49 previous + 17 additional). CLI smoke tested prior-release database verification, registration/disable, authenticated reviews, recovery, stale-token denial, scheduler and backup. No external HTTPS, real AI, host service installation, electricity measurement or hardware-level disk quota verified. Current local Python is 3.13.5. See test-results.txt and smoke-results.txt.

## Next gates

YorpStrategy opportunity hypothesis and evidence-gap analysis; actual source collection after owner selects permitted public sources; host isolation, installation and resource measurement; robust independent reviewer enrollment and source corroboration; storage archival/restore validation and durable external audit anchors; broader model evaluation and selection. No self-promotion or new financial authority.
