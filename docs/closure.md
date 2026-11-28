# Operational closure increment

## Founder-controlled workforce changes

`python3 -m hq.workforce_release --db /var/lib/yorphives-hq/hq.sqlite3 apply PROPOSAL_ID` applies a currently reviewed reduction only after an interactive owner credential check. Old credentials and pending jobs are invalidated. The returned credential is private; do not share or commit it. `rollback RELEASE_ID "reason"` restores the exact previous capability configuration as a new generation only while the applied version remains current, with a fresh owner credential check and new worker credential. No autonomous authorization or credential recovery.

## Full-history checkpoint

`python3 -m hq.checkpoint ARCHIVE_DIRECTORY NEW_PRIVATE_DIRECTORY EXPECTED_HEAD` creates a bounded verified physical SQLite compaction from an archive; the expected journal hash must be retained independently. It preserves every event and produces a compatible archive manifest. It never overwrites the active database. Semantic checkpointing that removes old events remains unimplemented; every engine currently reconstructs state from journal events, and truncating would break review, authority and audit history.

## Local watchdog

`python3 -m hq.watchdog --db /var/lib/yorphives-hq/hq.sqlite3` performs read-only journal integrity, storage, scheduler unit status and overdue schedule checks. A separate optional systemd timer can record alerts in systemd logs. No alert transmission, automatic repair, external monitoring or host availability guarantee. A unit reporting active is not evidence of continued progress; overdue schedules are additionally checked. Test on the target host before activation.

## Host deployment gate

First run the read-only commands in docs/host-readiness.md on the intended always-on Linux host. The supported local runner is a static executable with the existing JSON stdin/stdout contract, not a generic llama.cpp binary; model and runner qualification are separate manual prerequisites. Do not activate semantic or research timers before testing actual inference, HTTPS collection and effective cgroups. No server credentials or owner tokens belong in the public repo.

No production installation or spending is authorized by this increment.
