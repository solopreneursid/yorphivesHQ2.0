# Target host readiness and deployment gates

Keep the existing portable Python/SQLite core, and do not run it as root. Cloudflare is a public, read-only development snapshot, not a private runtime. Do not expose the local database, owner token, private research, cash receipts or broker to the internet. The GitHub repository is public.

## Readiness checks (run on the intended Linux server)

```sh
python3 --version
id
uname -m
free -h
df -h /var/lib
command -v bwrap
command -v prlimit
stat -fc %T /sys/fs/cgroup
systemctl --version
```

Python 3.12+ with SQLite support, a private OS account/directory, and cgroup-v2 resource controls are prerequisites. The existing model runner also requires Bubblewrap and a non-root process, a compatible locally installed inference executable/weights, and verified memory isolation. Do not install a model or purchase hardware before measuring available CPU/RAM/disk and confirming model license and workload. Run `model-qualify` only after registering a real supported runner; fixtures are not proof of real model intelligence. The development environment has neither Bubblewrap nor a local model runner and runs as root, so it cannot qualify production inference isolation.

## Secure remote console without an internet-facing app

The existing console binds only to 127.0.0.1, port 8765. On the trusted server, run it as the owner OS user using `python3 -m hq --db /var/lib/yorphives-hq/hq.sqlite3 console-run` and enter the owner credential interactively. On a trusted client use OpenSSH local port forwarding (`ssh -N -L 127.0.0.1:8765:127.0.0.1:8765` followed by the actual SSH login target). Open `http://127.0.0.1:8765/` and authenticate as `owner`. Keep the listener on loopback and use key-based SSH with host key verification. Do not bypass Host/Origin enforcement. This route avoids Cloudflare Access, a new API and public exposure. Target-host SSH access and actual forwarding have not been verified.

## Service activation and recovery gates

1. Verify source checkout, run the full tests, install under `/opt/yorphives-hq` read-only to the service account, create a dedicated `yorphq` OS account and initialize private state under `/var/lib/yorphives-hq`. Enroll owner/recovery credentials privately; never commit them.
2. Review `deploy/yorphives-hq.service` and `deploy/yorphives-research.service`/`.timer`. Validate using `systemd-analyze verify`; run the deterministic scheduler under its own existing limits. Check effective cgroup memory, CPU and process limits, restart, logs and independent uptime checks before any unattended operation.
3. Keep research automation disabled until sources, bandwidth and scope are approved. Enable the timer only after live HTTPS collection verification. Research collectors and local model inference are distinct permission boundaries.
4. Create a private archive before migration or release. Store the manifest head hash separately under owner control; run a restore drill and retain the last known good software artifact. Archive creation never deletes live state. Do not restore over a running database; stop writers, preserve current database/sidecars and validate the rollback against the correct schema in an isolated copy first. No automated production rollback is authorized.
5. Verify aggregate filesystem quotas and energy telemetry on the actual host. `LimitFSIZE` is per-file, not aggregate disk enforcement. Do not claim host enforcement from configuration syntax checks alone.

No paid services or subscriptions are authorized by this procedure. No target-host installation was performed in this release.
