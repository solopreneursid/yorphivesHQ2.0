# Cloudflare-first architecture — 0.16.0 validation candidate

The founder's laptop is not a runtime dependency. Preserve Python/SQLite v0.15.0 as a portable reference; the new ECMAScript core uses a narrow storage contract and a Cloudflare D1 adapter. The cloud journal has a separate versioned format: Python journal import/export compatibility requires an explicit verified migration, not silent conversion. No legacy project is reused.

## Implemented
- Dedicated schema with append-only triggers, optimistic compare-and-insert, bounded capacity, SHA-256 canonical event chain, idempotency and paginated verifiable exports.
- Owner-authenticated HTTPS interface, public minimal endpoint availability, browser token entry without persistent client storage. Owner review is an attestation, not independent review.
- Evidence, review, hypothesis, critique, lesson and deterministic worker records; recurring hourly triage with two activation gates plus owner journal opt-in. No execution rights, no public data exposure.
- Tests exercise the actual SQLite schema and SQL adapter via Node's standard SQLite module, not live D1. D1 concurrency, CPU budget, and actual deployment still require staging verification.

## Cost and security gates
Account inventory returned 12 D1 databases; subscription and billing reads returned HTTP 403. Cloudflare documents 10 databases for Workers Free. Do not create or reuse a database until the founder confirms plan and available allowance. No AI calls, Cron triggers, D1 databases, paid upgrades, or private data migration in this increment. Keep the existing public preview untouched. Use a new Worker and dedicated D1 database only. Owner token must be generated and entered privately as a Worker secret, never committed or shared in chat. Production authentication, rate limiting, reviewer identities and least-privilege deployment credentials must be verified before real data.

## Remaining phases
Real HTTPS collection with safe egress, independent reviewer identities, bounded managed AI adapter and account-wide budget checks, full strategy/finance/experiment/evolution parity, verified archive recovery and cross-runtime migration, production auth and deployment acceptance remain outstanding. The scheduler scans only the latest 16 evidence rows in this increment. Export pages must be verified against a separately retained head; no live import or pruning implemented. No provider-independent AI is claimed.

## Verification
Node >=22.13: `node --experimental-sqlite --test cloud/test/*.test.mjs`. Python: `python3 -m unittest discover -s tests -v`. Run in GitHub CI; personal computer not required.
