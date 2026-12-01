# yorphivesHQ2.0

Independent greenfield strategic intelligence system for YorpHives.

## Current release tracks

| Track | Source release | Purpose |
| --- | --- | --- |
| Cloud runtime | 0.28.0 | Remote staging, founder workspace, bounded scheduled research and intelligence |
| Portable Python foundation | 0.15.0 | Local reference implementation and offline engineering tools |

The release source of truth for remote operation is [cloud/core.mjs](cloud/core.mjs); see [cloud runtime release history and deployment gates](docs/cloud-runtime.md). The Python version below does not describe the hosted system. A source release is not proof of deployment or production acceptance. Stage I is still gated on isolated live model qualification, independently corroborated market evidence, actual customer validation, and independent recovery.

The default branch is the integration branch; historical validation branches must be compared against it before any merge. Preserve existing founder secrets, journal data and cost gates. Do not provision paid services or activate inference based on this README.

## Portable Python foundation — 0.15.0

Independent greenfield strategic intelligence foundation. Nothing is imported from any existing YorpHives implementation. See `docs/foundational-definition.md` for the user-supplied governing specification.

## Run locally

Requires a POSIX host and Python 3.12+ with SQLite support; no third-party packages or network services. Tested on Python 3.13.5. Run from the extracted project directory, using a dedicated OS user and private directory (Linux: `umask 077`).

```sh
python3 -m unittest discover -s tests -v
python3 -m hq init
python3 -m hq owner-enroll
python3 -m hq status
python3 -m hq verify
python3 -m hq backup data/backup.sqlite3
python3 -m hq export data/events.json
```

Save the one-time owner credential privately; protected CLI commands prompt for it or read it from stdin. Database directory must be mode 0700, database files mode 0600. Existing v0.4.0 databases require one-time owner enrollment and permission adjustment before protected CLI access. Historical examples below use the new credential prompt automatically. The first run creates a fresh local database at `data/hq.sqlite3`. No strategic evidence is preloaded. `--db PATH` before the command selects a different database. Existing unrelated databases are rejected, not initialized. Use unique backup/export names. Open a restored copy via `python3 -m hq --db data/backup.sqlite3 verify`; compare its head hash with the backup result before relying on it.

## Interface

`python3 -m hq --help` lists commands. `python3 -m hq evidence --help`, `review --help`, `recommend --help`, and `authorize --help` show required arguments. Evidence is operator-supplied and unreviewed initially. Review requires a different actor label; accepted reviews are human/operator attestations, not independently authenticated factual verification. Recommendations need accepted evidence and a counterargument. They remain non-executable proposals. Later rejection of evidence marks dependent recommendations for reassessment.

`python3 -m hq authorize --actor operator --action deploy --cost-paise 0` records a denial and returns exit status 3. Only observe/analyze/recommend at zero external cost are allowlisted. The policy check itself never executes any action. There are no network, paid API, deployment, process execution or update adapters. No external spend is possible through this CLI. Hardware/electricity costs are not measured.

## Architecture and limitations

Single Python process, SQLite WAL with full synchronous writes, serialized transactional journal. Every record includes sequence, UTC timestamp, actor label, payload and SHA-256 chain link. Triggers reject ordinary update/delete. Verification detects modification of hashed rows and missing internal links. This is not a cryptographically anchored immutable log: a privileged filesystem/database owner can rewrite the complete chain, remove its tail, or change the application. Save head hashes separately when stronger audit assurance is required. Worker task submission now has scoped bearer authentication. Operator commands are still trusted OS-local commands with unauthenticated actor labels; no sandbox exists. Restrict OS access. Do not expose the CLI or database to untrusted agents. There is no web API.

Storage is local and exportable as JSON. Backup uses SQLite online backup and validates the resulting journal. Current verification and state replay are linear in event count; this is suitable for the initial low-volume system, not high-throughput workloads. YorpFlow provides durable local scheduling, a manual tick and a bounded foreground runner. No service is installed; autonomous research, AI model integration, autonomous workforce restructuring and self-update are not implemented.

## Delivery gates

- Phase 01: initial governance, zero external budget, allowlist and denial logging implemented; worker task submission is authenticated; operator identity and hardened process isolation remain future work.
- Phase 02: portable modular local core implemented; local scheduling implemented; model interface and operational service packaging remain future work.
- Phase 03: initial evidence journal, review, recommendations, export, backup and restoration test implemented; source capture and authenticated independent review remain future work.
- Phase 04 partial: durable local queue, priority, delayed execution, retry/backoff, dead-letter states, idempotency, batch and pending-task limits, deterministic manual runner and audit integration implemented. Recurring scheduling, bounded foreground execution and per-cycle resource telemetry are implemented; hard resource quotas, supervision and leases for non-atomic work remain future work. No network or paid operation until separately authorized.

No existing remote repository or infrastructure has been accessed or changed. No services have been provisioned. The supplied code is a tested foundation, not a production-ready autonomous organization.

## YorpFlow quick start

```sh
python3 -m hq task-enqueue --actor operator --kind integrity_check --key first-integrity --priority 9
python3 -m hq task-enqueue --actor operator --kind memory_summary --key first-summary
python3 -m hq task-run --limit 2
python3 -m hq task-list
```

Only trusted local read-only handlers are available. Queue writes and completion are recorded in the audit journal. The runner executes one atomic task at a time; an interrupted transaction is rolled back. Use a distinct key for each intended logical task. A duplicate key with the same specification returns the existing task ID; conflicting reuse is rejected. Pending tasks are capped at 100, batch size at 20, attempts at three, with 30/60-second retry delays. These are count limits, not CPU, RAM or disk quotas. Tasks execute when due while the foreground scheduler is running, or when a manual tick is invoked. The current event replay design scales linearly with history. See `docs/ecosystem.md` and `docs/dependencies.json`.

## Recurring scheduler (v0.3.0)

```sh
python3 -m hq schedule-add --actor operator --name integrity-daily --kind integrity_check --interval 86400 --priority 9
python3 -m hq schedule-add --actor operator --name memory-daily --kind memory_summary --interval 86400
python3 -m hq scheduler-tick
python3 -m hq scheduler-run --seconds 300 --poll 60
python3 -m hq schedule-list
```

The first execution is due immediately. Subsequent execution follows the original cadence; missed periods coalesce, and a pending/retrying instance suppresses additional instances. Queue saturation defers dispatch. Dispatch and cursor advancement share one SQLite transaction. `schedule-pause` stops future dispatch, not already queued tasks. To replace a schedule, pause it and create a new one. The runner is foreground-only, exits after its bounded duration or Ctrl-C, and sleeps between cycles. Maximum duration is 24 hours. Default batch is four attempts per cycle; maximum 32 active schedules, minimum period 60 seconds. A 64 MiB database/WAL/SHM size high-water threshold pauses automatic cycles, with a configurable limit; this is not a hard disk quota and does not cover manual commands, backups or other files. CPU time and elapsed time are observed for each cycle, not enforced as process limits. No memory or energy metering yet. A single trusted handler may overrun the foreground duration. No data is silently deleted.

Operating model: one local trusted OS operator, no untrusted agent execution. Operator actor labels are not authenticated. The new schedule events are compatible with existing HQ2.0 databases; use a backup before upgrading. No previous non-HQ2.0 project data is needed or imported. See `docs/release-0.3.0.md` for verification and remaining gates.


## YorpAgents (v0.4.0)

The trusted operator can create, revise, suspend and inspect worker configurations. Workers are not AI processes: only the existing two deterministic task handlers can be requested. No worker is pre-enrolled. Example commands (run as the trusted OS operator in a private terminal):

```sh
python3 -m hq worker-add --actor owner --name analyst --role 'Review organizational memory' --capability memory_summary
python3 -m hq worker-list
python3 -m hq worker-submit --worker-id WORKER_ID --kind memory_summary --key initial-summary
python3 -m hq task-run
python3 -m hq worker-list
```

Replace `WORKER_ID` with the ID returned by enrollment. The enrollment response contains a one-time-displayed bearer credential; retain it privately, do not send it to logs or store it in command arguments. Submission reads a credential from an interactive hidden prompt or stdin. A revision (`worker-revise` with the worker ID and full new configuration) issues a new credential, increments the version and atomically cancels queued work under the former version. Suspension also cancels pending tasks. Re-enrollment of a suspended worker is a revision with new credentials. The journal stores only a SHA-256 digest of a high-entropy random token, not the token itself. List output omits the digest. Private database backups and journal exports still contain digests. Restoring an old snapshot can revive formerly valid credentials; rotate all worker credentials after restoration before resuming submissions.

Limits: 16 active workers, two pending jobs per worker by default (configurable 1–8), 24 new tasks per worker per rolling 24 hours across versions, worker priority at most 3 of 9, and the existing global 100 pending-task limit. The rolling window uses the trusted system clock; limits count tasks, not compute, energy or money. Authenticated submissions are idempotent within a worker generation. Credential checks, job creation, revocation and execution eligibility use serialized transactions. Task outcomes are actual deterministic handler outcomes, not AI productivity or commercial impact.

The `Workforce.submit` method is the intended narrow future broker boundary, but a Python method is not an isolation boundary by itself. The full CLI, interpreter and database remain trusted operator-only. Do not give an untrusted agent shell, filesystem or direct Python access. No HTTP/IPC service, authenticated operator administration, untrusted model execution, automated task matching, or self-restructuring is implemented. A local isolated broker must precede running untrusted models. See `docs/release-0.4.0.md`.


## v0.5.0: YorpMind and execution boundaries

See `docs/release-0.5.0.md` for current behavior; it supersedes previous release limitations and examples where they conflict. No model is bundled. The built-in summary is deterministic, not an AI model. Run `python3 -m hq infer --actor owner`, `python3 -m hq model-list`, and `python3 -m hq inference-usage`. The default summary uses current local evidence counts. Registered external model output is an unverified draft only, never executed. Model registration is local and owner-approved; no downloads are performed. The sandbox adapter is optional and requires Linux, a nonroot UID, Bubblewrap, prlimit and a constrained cgroup v2 scope (memory <= 2560 MiB, tasks <= 32, CPU <= one core). It fails closed if these prerequisites are missing. The actual model runner and sandbox on your machine still require qualification. See `docs/local-runner.md` for the executable contract and host setup.

The optional Unix-socket worker broker accepts only a scoped task submission, never an administrative operation. Start with `python3 -m hq broker-run --socket /path/to/private-broker-dir/worker.sock` in an owner terminal; supply the owner credential. Use a separate worker OS account with shared socket-group access, no access to the owner database, credentials, application write path or shell as the owner. The directory must be owner-controlled and group-traversable, not group-writable; the socket is group-readable/writable. Requests are newline-delimited JSON with `worker_id`, `credential`, `kind`, `key`, and optional `priority`, `delay`. The response contains `ok` and a result or generic denial. No socket listener is started by default. The broker is bounded in time and request count. The supplied systemd unit supervises only the deterministic scheduler. No systemd service is automatically installed.

## v0.6.0: bounded research, authenticated evidence review and credential recovery

See `docs/release-0.6.0.md` for the current boundaries; this section supersedes earlier limitations where they conflict. No live source or external service is configured. The owner may authorize an exact public HTTPS URL by enrolling it, then initiate a single GET separately. No workers or scheduler jobs have this capability. Public sites remain optional evidence inputs, not runtime dependencies.

```sh
python3 -m hq research-add --url https://example.com/ --rationale 'Example only; replace with a public source you are permitted to retrieve'
python3 -m hq research-status
```

Use the returned source ID with `research-collect --source-id ID` only after confirming access permissions and acceptable usage policies; `research-disable --source-id ID` revokes future collection. The examples do not run automatically. The collector supports no query strings, redirects, logins, compressed responses, JS, or private destinations. Results are unverified bounded excerpts with URL, timestamp and body digest; full body is not retained. The owner must assess source accuracy and legal/robots restrictions.

`owner-rotate` requires the current owner credential. `owner-recovery-enroll` generates a separate one-time recovery credential; store it offline. `owner-recover` requires that recovery credential and the original OS owner. Rotation invalidates existing recovery credentials; recovery consumes the recovery credential and revokes the old owner credential. Re-enroll recovery afterward. If both credentials are lost, there is no application reset; do not rely on a restored old credential without considering rollback of all subsequent data.

Use `reviewer-enroll --name NAME`, then `review-authenticated --reviewer-id ID --evidence-id ID --verdict accepted --rationale TEXT` with the reviewer credential; use `reviewer-revoke --reviewer-id ID` to stop further attestations. In production, reviewers should use the existing Unix socket from a different OS user, not share the owner account. Review envelope: `{"action":"review","reviewer_id":"ID","credential":"TOKEN","evidence_id":"ID","verdict":"accepted","rationale":"TEXT"}` plus newline. This grants no administrative or network access. Authentication proves possession of a credential, not independence or truth. Legacy operator attestations are retained and labeled; new research evidence requires authenticated review.

`model-qualify --model ID` runs three versioned exact-answer tasks through the existing budget and sandbox policy. It refuses the deterministic memory summary. It records partial/failing results and distinguishes cached responses from measured wall time. This is a smoke qualification, not model quality certification or automatic model promotion.

## v0.7.0: strategic hypotheses and local console

All operations remain proposal-only. An opportunity is a structured hypothesis, not an approved investment. Register evidence, obtain authenticated reviews, then register a hypothesis with `strategy-propose` (run `python -m hq strategy-propose --help` for the five evidence dimensions). Missing evidence is allowed for research, but blocks advancement. A distinct enrolled reviewer uses `strategy-critique` to advance, revise or reject. `strategy-list` displays current readiness; a changed review or revoked reviewer invalidates an existing candidate. Use `--supersedes` to register a revised hypothesis. Reviewer credentials establish identity possession, not actual expertise or independence.

Start the local read-only dashboard from the project directory on the POSIX host after enrolling the owner:

```sh
python3 -m hq console-run --port 8765
```

Open `http://127.0.0.1:8765/`; browser username is `owner`, password is your enrolled owner credential. Refresh manually to read current data. Do not bind, proxy or tunnel this HTTP service to the public Internet. There is no public runtime connection. Cloudflare's development snapshot is deliberately separate.

## Financial intelligence (v0.8.0)

YorpFinance calculates bounded INR cash-flow scenarios for strategic opportunities, records evidence gaps and shows projections in the authenticated local console. See [v0.8.0 release notes](docs/release-0.8.0.md) for the JSON input contract, calculation scope and limitations. Use `python3 -m hq finance-project --help` and `python3 -m hq finance-list`. No forecast grants financial authority.

## v0.9.0 — Intelligence operations

All owner commands require the existing owner credential. `research-plan` lists due sources, freshness and unverified link candidates; `research-cycle --limit 2` selects due enrolled sources. `research-auto-enable` explicitly authorizes periodic bounded collection of exact owner-enrolled sources; `research-auto-disable` revokes it. `research-tick` is a trusted local OS service entry point; it does nothing while disabled. See `deploy/yorphives-research.service` and `.timer` for optional systemd units using the existing dedicated `yorphq` account. Install only after verifying the actual host, credentials, network policy and source permissions. The timer is not installed by the source package. No private evidence belongs in GitHub or the public Cloudflare preview.

`lab-plan --opportunity-id ID --hypothesis TEXT --metric TEXT --unit TEXT --direction at_least --threshold 10 --protocol TEXT` registers an experiment; `lab-result --experiment-id ID --observed 12 --evidence-id ID --limitations TEXT` records an owner-reported result with authenticated accepted evidence registered after the plan. `lab-list` shows reassessment status. `health` checks local journal, SQLite, storage and job health; `evolution-review` gives advisory restructuring candidates only. `console-run` exposes these records only via the existing authenticated loopback interface. For remote access, use an existing trusted SSH tunnel to loopback rather than publicly exposing the HTTP server.

## v0.10.0 — Local intelligence coordination

`python -m hq coordination-plan` returns a read-only, bounded action plan for evidence reviews, strategic gaps, financial projections and experiments. It uses actual local records and does not infer semantic market opportunities or corroboration. The authenticated local console includes this plan.

To opt in to a recurring review allocated to an eligible configured worker (owner credential required by each administrative command):

```sh
python -m hq worker-add --actor owner --name intelligence-review --role 'Local evidence triage' --capability intelligence_review
python -m hq schedule-add --actor owner --name intelligence-cycle --kind intelligence_review --interval 3600 --assign-worker
python -m hq scheduler-tick
```

Keep the worker credential private. Existing workers may be revised to include the new capability; revision revokes old credentials. Without `--assign-worker`, an explicitly created schedule runs under the trusted local scheduler. Routed tasks respect current worker capabilities, generation, pending limits and rolling daily submission quotas; the scheduler waits when no eligible worker has capacity. Pausing a routed schedule prevents pending execution. This does not grant workers network, inference, spending, or arbitrary-code permissions. No schedule is enabled by default.

## v0.11.0 — Controlled evolution, corroboration, archives and cash records

The authenticated CLI now supports `update-propose`, `update-report`, `update-critique`, `update-decide`, `update-followup`, `update-list`, `claim-register`, `claim-attest`, `claim-list`, `archive-create`, `archive-verify`, `cash-record`, and `cash-list`. Use `python3 -m hq <command> --help` for exact arguments. Candidate evidence must identify its hash in the source as `update:<sha256>:<check>` (or `:outcome` for a follow-up); cash evidence must use `cash:<transaction-reference>`. Candidate artifacts are read and fingerprinted, never executed. Validation is operator/reviewer attestation and does not grant release or spending authority. The local console shows actual private records; the cloud preview remains a static release snapshot. See [release notes](docs/release-0.11.0.md) and [host readiness](docs/host-readiness.md).

## v0.12.0: semantic drafts, candidate tests and operational evaluation

New authenticated commands: `semantic-list`, `semantic-generate EVIDENCE_ID MODEL_ID`, `candidate-test CANDIDATE_ID BASELINE CANDIDATE FIXTURE EXPECTED`, `effectiveness`, `archive-retention DIRECTORY --keep 3`. Use existing owner authentication. Candidate comparisons require a non-root, cgroup-bounded Linux host with Bubblewrap, prlimit and GNU time and statically linked executables; model execution requires the existing qualified local runner. No automatic execution or promotion is authorized. See [release notes](docs/release-0.12.0.md) for assurance limits.

The preview deploy helper accepts `--release` and `--sha256` for local validation; only `--apply` uses a dedicated token supplied through `HQ2_CF_PREVIEW_TOKEN`, `HQ2_CF_ACCOUNT_ID`, `HQ2_CF_SUBDOMAIN`. Compute the SHA-256 from the reviewed Git checkout. The helper targets only the existing HQ2 preview Worker. No CI secrets or automatic trigger are installed.

Optional `.github/workflows/preview.yml` is fail-closed unless the repository variable `HQ2_PREVIEW_AUTODEPLOY` is explicitly set to `true`. Set the dedicated Cloudflare token as a GitHub Actions secret and the account ID/subdomain as repository variables before enabling it. The job uses the exact commit, reruns tests, and verifies the deployed HTTP content. Do not enable until runner minutes and Cloudflare billing are verified; no secrets or opt-in variable were configured by this release.


## Intelligence integration (0.13.0)

See [intelligence integration](docs/intelligence-increment.md) for source diagnostics, evidence-bound semantic comparisons, historical experiment learning and scoped cash-flow variance. See [operational increment](docs/operational-increment.md) for host preflight, restructuring and reconciliation. The local core remains independent; the public Cloudflare dashboard is a release snapshot only.


## Local operation and recovery (0.14.0)

See [operational readiness](docs/operation-readiness.md) for the opt-in bounded semantic timer, historical lesson tasks and non-destructive rollback staging. No timer is enabled by default. Real local model execution and continuous deployment remain target-host verification gates.


## Operational closure (0.15.0)

See [closure](docs/closure.md) for owner-controlled workforce release and rollback, full-history SQLite checkpoints and an independent local watchdog; [technology watches](docs/technology-watch.md) for scheduled technology/learning review; and [source staging](docs/stage-release.md) for exact-commit deployment preparation. Actual target-host installation and inference remain unverified.
