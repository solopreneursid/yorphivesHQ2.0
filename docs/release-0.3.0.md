# Release 0.3.0 — YorpFlow recurring scheduling

Implemented against the greenfield charter: a single local runtime, SQLite, and standard library only. No provisioned infrastructure, network calls, paid APIs, or new dependency packages. No AI or external research is active.

## Design

Schedules are event-sourced. Each dispatch transaction verifies the journal, checks the trusted handler registry and zero-spend policy, applies queue limits, enqueues the due work and advances its cadence atomically. At most one pending instance per schedule is admitted. Missed runs coalesce instead of generating a backlog. Foreground worker cycles use a bounded batch and sleep between polls. The user may pause future scheduling. Already queued jobs remain eligible for execution.

## Verification

26 tests pass on Python 3.13.5, including 10 scheduler tests and 16 prior tests. The CLI smoke test initializes an empty database, creates a recurring schedule, runs it, checks the high-water stop, backs up and verifies a restored copy. See test-results.txt and smoke-results.txt. This is local test evidence, not a hosted deployment or owner-hardware benchmark.

## Decisions and limits

Defaults: 32 active schedules; 60-second minimum interval and default poll; four attempts per cycle; 64 MiB scheduler storage high-water mark; bounded foreground runtime (five minutes default, 24 hours maximum). These are provisional limits, not hardware-specific measurements. A high-water check is not a filesystem quota; individual transactions may overshoot, and direct manual commands are not subject to this threshold. CPU and wall time are telemetry, not hard caps. RAM, energy, monetary costs and OS quotas remain unmeasured or unenforced. No always-on service or supervisor has been installed. Journal replay is linear; do not increase workload before benchmarking. Actor labels remain unauthenticated and the journal is not externally anchored. Only trusted source-code handlers are executed; no untrusted agent access is supported. No change in autonomy ceiling A0–A2 or external budget ₹0.

Next: authenticated local actor/worker boundary and versioned capability/role registry, followed by model runtime evaluation on owner hardware. Do not grant new permissions automatically.
