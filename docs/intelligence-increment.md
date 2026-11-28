# Intelligence integration candidate

This increment is an engineering release candidate, not a production deployment. The core remains Python/SQLite, with no new dependency, service, network permission or spending authority.

## Research diagnostics and semantic corroboration

Run from a checkout with the existing private database and owner credential:

```
python3 -m hq.intelligence --help
```

The `source-profile` command accepts a collected evidence ID. It checks enrollment status, source identity, collection age (30-day default), authenticated review and exact body duplicates across records. Collection age is not publication age, HTTPS is not a proof of factual accuracy, and different hosts are not proof of independent publication. No numeric credibility probability is assigned.

`compare-claim` accepts a registered claim ID, two distinct evidence IDs and a qualified local model ID. It requires current reviews, enabled enrolled sources, different hosts and exact body fingerprints, and current model qualification. Each source supplies at most 1,000 characters; the total prompt stays within the existing inference budget. The output must contain a stance and exact quote for each source. Results are unverified drafts, not claim attestations. They are revalidated after inference, with 64 stored comparisons maximum; `comparison-status` rechecks the input and qualification versions. Actual model inference requires the qualified target host. No external inference or collection is enabled here.

`learning-context` accepts an active opportunity ID and returns up to 16 currently reviewed experimental results from its revision lineage, including failures and limitations. It flags prior revisions, stale reviews and omitted outcomes. It does not assert that previous results apply to the revised proposal or automatically change strategic decisions.

## Financial variance

`python3 -m hq.variance --help` shows the private CLI. It compares a full calendar month's reconciled supplied INR statement to an active evidence-linked forecast scenario, with first-month startup costs included once and opening cash excluded from movement. It requires an authenticated review of an explicit attribution record bound to the exact projection, scenario, period and statement fingerprint. Create the attribution evidence using the core canonical JSON serializer, with keys `projection_id`, `scenario`, `first_month` (ISO first day of projection month one), `month` (1-based integer), `statement_sha256` (SHA-256 of canonical statement JSON), and `assertion` (exactly `all statement movements attributed to this projection scope`). The evidence source is `projection-scope:` followed by SHA-256 of that canonical attribution JSON; its observation must equal that JSON. Keep this data private. No bank authenticity, statement completeness, attribution, or profitability is independently established. The result explicitly reports whether the projection record predates the statement period (UTC date). This is a cash movement comparison, not accrual accounting or verified revenue.

## Verification status

Eight targeted tests passed locally using the available v0.6.0 source package (actual SQLite journal, reviewer credentials, controlled source fixtures and mocked model output); the 66 baseline tests passed in the same local run. Two additional full-current-repository lifecycle tests were added for strategy-to-experiment revision learning and finance-to-ledger-to-reconciliation variance. Those tests require the newer repository modules, not present in the local archive. Direct Git clone is blocked by DNS. GitHub Actions run 46133229068 completed successfully: 173 tests passed, including both lifecycle tests and all prior repository regressions. The release metadata is then rechecked by CI. No actual research collection, inference, financial records, production deployment or billing validation was performed.
