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

## 0.17.0 intelligence adapter
Cloud journal v2 explicitly permits opt-in managed inference of collected public evidence only. This is a schema/policy revision before any cloud DB is provisioned; do not initialize v1 then silently migrate it. Two fixed World Bank JSON sources, four UTC-day collection reservations, six-hour cooldown, 32 KiB response cap and no redirects. Scheduled triage may collect one opted-in source per hour if cost and research flags are enabled. Optional Workers AI adapter uses @cf/meta/llama-3.2-3b-instruct, four daily reservations including three qualification prompts and 256 requested output tokens per call. Exact public excerpt quote and schema validation; owner-supplied evidence is excluded. Inference endpoint is manual, not scheduled. No binding, live request, model qualification, or source terms verification performed. Internal reservations cannot guarantee shared account costs. Keep all deployment gates unset until account plan and usage are verified. Owner review is not independent. Full parity, migration/recovery, autonomous semantic scheduling and live acceptance remain pending.

## 0.18.0 recovery and review controls
Pre-provisioning journal v3 increases capacity to 16,384 events, rotates evidence scans, and supports separately authenticated reviewer enrollment and revocation. Generate reviewer credentials privately with 256 bits of randomness and enroll only their SHA-256 digest. Identity separation is not proof of independent review. Reviewers cannot read owner records. Revocation blocks future hypothesis/inference admission; historical records remain intact. The archive assembler pins an independently retained count and head; the offline Node SQLite restore validates the chain and SQLite integrity into a new directory. No import HTTP route or live overwrite. Cloud-format portability is not Python-format parity. No live resources, billing or AI activation.

## 0.18.1 staging console
Dedicated D1 schema v3 and Worker staging provisioned within the existing Workers Paid subscription after founder supplied usage screenshots. Browser console supports local random owner credential generation, privately enrolled secret authentication, explicit empty-journal initialization, append-only owner records and bounded journal inspection. The credential is not stored persistently by the console. All writes require confirmation; no scheduler/AI/financial action is activated by the UI. This is staging, not production authentication acceptance. Set HQ2_OWNER_TOKEN privately as a Worker secret; do not send the credential in chat or put it in source. No private records should be entered until hosted auth and recovery acceptance. No recurring jobs or AI binding have been activated.
