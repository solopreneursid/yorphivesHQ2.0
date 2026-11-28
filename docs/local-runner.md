# Local inference runner contract (experimental)

No external service or model download is required for core operation. Do not install a model until hardware, licensing and workload justify it. Only an owner-reviewed, statically linked Linux executable that implements this contract may be enrolled; no shell, Python interpreter, arbitrary CLI arguments or host mounts are exposed to the executable. The runner reads one JSON object from stdin: `prompt` (text), `weights` (always `/weights`), `max_output_bytes` (16384). It emits exactly one UTF-8 JSON object `{"text":"draft response"}` on stdout, exits zero on success, and never writes to a host path. The runner and weights must be regular files. The model ID is immutable; register a new version under a new ID. The operator supplies license metadata and reviews license terms; the system does not certify them.

The adapter stages and hashes both artifacts (runner <= 32 MiB, weights <= 2 GiB) and mounts only those copies into a new sandbox, with private PID/network namespaces, no inherited environment, and no host database or home mount. `prlimit` constrains per-process CPU, virtual memory, output file size and file descriptors; the parent enforces a wall timeout on the subprocess. Cgroup admission requires a nonroot UID and bounded aggregate memory, process count and CPU rate; those are host controls, not model-specific aggregate CPU time guarantees. Staging time, disk usage and energy are not hard capped. Model output is not evidence, a recommendation approval or a command. No tools are provided to the model. The runner must be qualified using a non-sensitive test prompt, an actual host sandbox test (including denied filesystem/network access), and resource measurement before any real organizational data is supplied.

Example owner-controlled registration (replace the paths and license declaration with real artifacts):

```sh
python3 -m hq model-register --actor owner --id local-v1 --runner /opt/local-model/runner --weights /opt/local-model/model.bin --license 'reviewed license identifier' --cpu 10 --wall 30 --memory 512
```

On a compatible Linux host, an administrator can create a bounded cgroup using a service manager. For example, from the trusted nonroot owner session with systemd user scopes and cgroup v2 delegation enabled:

```sh
systemd-run --user --scope -p MemoryMax=1G -p TasksMax=16 -p CPUQuota=100% python3 -m hq infer --actor owner --model local-v1 --prompt 'Return a short draft analysis of this test input.'
```

This command is an installation example, not a verified host deployment. If the scope is unavailable or the required kernel/tools are absent, the adapter rejects execution. Never weaken the checks to work around a failure. No model-specific implementation, trained weights, or benchmark claim is bundled. Model selection remains explicit (deterministic default), and automatic ranking requires real benchmark evidence.

## Scheduler deployment (optional)

`deploy/yorphives-hq.service` is a Linux systemd template for one scheduler process, with 192 MiB aggregate memory, 25% CPU rate, eight tasks, and 96 MiB per-file size limit. It is not a total disk quota. Administrator creates dedicated `yorphq` user/group, installs read-only source under `/opt/yorphives-hq`, creates `/var/lib/yorphives-hq` with mode 0700 owned by `yorphq`, and initializes and enrolls owner while executing as that account. Install unit at `/etc/systemd/system/yorphives-hq.service`; use `systemctl daemon-reload` and `systemctl enable --now yorphives-hq.service` only after reviewing host paths, Python version and unit. Unit syntax checked in build environment; live systemd not tested. Scheduler only runs trusted deterministic handlers; model runner is never launched by scheduler. No added daemon required for local CLI use.
