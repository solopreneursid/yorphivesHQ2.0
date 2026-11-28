# 0.5.0 — Local inference foundation and hardening

Greenfield continuation of 0.4.0; no legacy project integrations. No packages, cloud services, model downloads or new paid resources. The existing event schema is unchanged. Back up the DB before upgrading; set directory 0700 and DB/WAL/SHM files 0600 under the owner account, then run `owner-enroll` once. Backups must be protected and credentials reviewed after restore. CLI credentials are an application gate, not a boundary against a privileged OS owner or direct Python library calls. Actor labels remain operator assertions; independent reviewer identity is not yet enforced. No CLI owner reset or rotation is implemented.

## Delivered

- Local model inventory with immutable IDs, SHA-256 fingerprints, license declaration and disabling.
- Real deterministic memory summary with state-sensitive cache; model runner contract for optional external local execution. Drafts remain unverified and cannot invoke tools.
- Durable rolling reservations: 24 new requests/24 hours and 120 CPU seconds reserved/24 hours. Failures consume reservations; cache hits do not. Single inference across cooperating processes via file lock. Abandoned reservations block briefly and stay charged in rolling budget.
- Private CLI database permissions and owner credential gate; scheduler and worker ingress retain separate scoped/trusted OS boundary.
- Optional Unix-domain worker socket with request size, timeout and duration limits and capability authorization. Tested on real local socket; distinct OS user deployment and abuse/load hardening remain unverified.
- Optional supervised Linux scheduler unit with cgroup resource limits. No automatic service installation.

## Remaining limitations

No actual AI model or adapter executable is provided; no external runner inference was executed. Bubblewrap is absent in build environment. Adapter boundary tests use fixtures/mocks; deterministic summary and Unix socket tests are real. Host cgroup/sandbox enforcement, distinct-user isolation, service restarts, hardware sizing and actual model output quality still require host verification. Aggregate energy, total disk quotas, and model-specific CPU consumption are not measured; budget reserves worst-case per-process CPU, not actual energy or aggregate CPU. Owner credential is not a substitute for OS account separation. No authenticated independent reviewer, credential rotation for owner, auto model ranking, AI workforce allocation or autonomous update/promotion. Cache retains previous successful drafts until storage threshold; no retention/compaction policy. Journal replay remains linear. No real market collection or strategic business inference. No production-ready claim.

Verification: see test-results.txt and smoke-results.txt. All previous regression tests plus new tests run locally. Unit verified syntactically; no live service installed.
