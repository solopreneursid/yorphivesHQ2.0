# Release 0.4.0 — YorpAgents foundation

Scope: extend only the greenfield HQ2.0 v0.3.0 package. No remote resources, other projects, paid APIs, AI frameworks or third-party Python packages. No preset organization or workers. The charter remains unchanged.

## Design

Owner configuration -> versioned workforce journal -> credential-scoped task submission -> existing durable YorpFlow queue -> dispatch-time scope recheck -> atomic deterministic handler -> recorded result. Workforce state and task counters are derived from the existing journal. No new services or database schema are necessary. The worker credential is a 256-bit random secret, stored only as a digest. The trusted operator receives the plaintext once per enrollment/revision. Worker name and descriptive role are metadata; executable authority comes only from the registered capability allowlist, version, active status and deterministic governance. Worker credentials cannot grant administration via the submission interface. No unrestricted executable payload is accepted. All mutations serialize through SQLite. Credential rotation and suspension cancel pending tasks atomically; a stale task is rejected again at dispatch. Already-completed local results remain in history.

Limits: 16 active workers, 2 default/8 maximum pending tasks per worker, 24 task creations per worker per rolling 24 hours, maximum worker priority 3, global pending limit 100. This is count-based control, not hard resource isolation. Existing scheduler storage high-water behavior is unchanged. Journal replay cost grows with history. No external spending through the task interface.

## Compatibility and safety boundaries

New event kinds are additive; upgrade an HQ2.0 database with a verified backup first. Do not downgrade and run older code on a database containing worker tasks: older code does not enforce worker generation checks. Restoration of an older backup can restore old credential validity; rotate all worker credentials before accepting submissions after restoration. Do not expose the full CLI or database to agents. Operator identity is still the trusted OS account, not an authenticated application principal. The broker method alone cannot sandbox arbitrary Python. No agents run autonomously, no local inference runtime is installed, no external network calls, no independent reviewers are authenticated. A local broker with process isolation is required before untrusted execution. Automatic workforce restructuring, assignment based on skills, and AI reasoning remain future increments.

## Verification

See `test-results.txt` for 37 passing tests (26 existing and 11 new), and `smoke-results.txt` for the CLI/upgrade verification. Runtime: Python 3.13.5, SQLite via standard library. Tests cover scope, credentials, rotation, cancellation, reactivation, global/per-worker/rolling quotas, duplicate handling, concurrent submission, scheduler integration and backup compatibility. All claims concern local test execution, not production operation. No hardware or electricity cost measured.
