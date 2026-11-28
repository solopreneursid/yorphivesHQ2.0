# Release 0.11.0 — controlled evolution and evidence assurance

## Implemented
- `hq/evolution.py`: bounded, hash-pinned candidate/baseline registration, seven distinct candidate-bound validation attestations, CPU/memory non-regression gate, separate authenticated critique, owner release recommendation, outcome/rollback recommendation and learning record. No candidate execution, software replacement or privilege change.
- `hq/corroboration.py`: explicit claim and reviewer stance records, source host/publisher-label/body-digest/reviewer diversity checks, conflict and revocation tracking. Labels are attested, not verified publisher independence; no semantic inference.
- `hq/archive.py`: private point-in-time backup, SHA-256 manifest, restore drill on isolated copy, optional separately retained head check. No purge/compaction, no automatic restoration of live data.
- `hq/accounting.py`: append-only INR cash receipts/payments, duplicate-reference and reused-evidence rejection, full reversal, review revocation status. No bank reconciliation, accrual accounting or statutory statements. No transaction execution.
- All four capabilities exposed through authenticated CLI (archive verification uses private OS-owner filesystem access without needing the live DB); candidate, claim and cash records exposed on the local read-only console.

## Verification
138 automated tests (114 previous + 24 new) passed on the development execution environment. Synthetic fixtures are not operational evidence. No additional packages or infrastructure. Source candidate validation checks are reviewed attestations, not actual sandboxed candidate tests or independent security certification. A0–A2 remains the maximum authorized autonomy.

## Outstanding
Real local AI model and live research qualification; semantic market intelligence; verified publisher independence; evidence backlog rotation; automatic update discovery, isolated test execution, promotion and rollback; autonomous workforce restructuring; actual deployed recovery and archival retention; secure remote access and continuous host installation; actual accounting reconciliation; automatic preview builds and billing verification. See `docs/host-readiness.md` for target-host prerequisites. No production database, model or agent was activated.
