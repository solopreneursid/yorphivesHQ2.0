# Independently owned ecosystem policy

Scope: greenfield yorphivesHQ2.0 only. No legacy code, credentials, resources or business assumptions imported. Founder owns constitutional authority; modules cannot promote themselves to higher autonomy. The proposed module names are internal labels, not external products or integrations.

## Ownership and dependency rules

- Business logic, task state, governance, evidence, model selection, memory and learning stay inside the owned system.
- No mandatory remote API, SaaS, cloud runtime, hosted source control, MCP intermediary or external agent framework.
- Open-source foundational components are permitted if replaceable, locally executable, license-reviewed and inventoried. This is operational independence, not a claim to own every underlying technology.
- Future models must be locally runnable, separately license-reviewed and benchmarked on available hardware. No model weights or external inference are installed in this release.
- External public evidence is an optional input, not an authority or executable instruction. Network collection is disabled by default; v0.6 adds a separate owner-triggered exact HTTPS collector. Workers and scheduler remain offline.
- External spending remains zero by default. Resource usage on owner hardware is not free and must be metered before continuous workloads are enabled.

## Module boundary and implementation status

| Module | Function | Status |
|---|---|---|
| YorpCore | Runtime and transactional records | Initial implementation |
| YorpGuard | Governance and permission decisions | Owner and scoped worker/reviewer credentials; OS boundary required |
| YorpMemory | Evidence, reviews and recommendations | Initial implementation |
| YorpVault | Audit, export and backup | Initial implementation |
| YorpFlow | Persistent tasks, priorities, backoff | Recurring local scheduler and bounded foreground runner implemented |
| YorpAgents | Dynamic role and workforce management | Versioned registry and scoped submission |
| YorpMind | Local inference and model selection | Deterministic summary, optional isolated model adapter and limited qualification; real models pending |
| YorpResearch | Evidence capture and research | Owner-triggered bounded collector; live source verification pending |
| YorpFinance | Budget and commercial viability | Zero-spend guard only |
| YorpEvolution | Validated change lifecycle | Planned |
| YorpLab | Isolated experiments and benchmarks | Planned; not authorized |
| YorpSentinel | Health and recovery | Journal check task only |
| YorpConsole | Founder interface | CLI only |

## YorpFlow design

A task is represented by a queued event and terminal or retry events. Replay reconstructs the queue. A stable idempotency key identifies each logical task. Each worker acquires a SQLite write transaction, selects a due pending task by priority, rechecks governance, executes an allowlisted read-only function and records its result atomically. On interruption the transaction rolls back. This avoids leases for short atomic local jobs; long-lived processes and external effects require a different execution protocol. No arbitrary shell, code execution or network adapters are exposed. All handlers are trusted source code, not sandboxed plugins. Delays depend on the system clock. Failed tasks retry at 30 and 60 seconds before dead-lettering. Limits: 100 pending tasks, 20 per run, 3 attempts. Logs grow without bound. Scheduler cycles check a configurable storage high-water threshold and report CPU/wall time; hard quotas, RAM/energy metering, authenticated actors, retention and long-running service supervision remain future gates.

## Next gates

1. Validate scheduler on owner hardware; add operational supervision and hard resource quotas before untrusted or long-running workloads.
2. Add authenticated internal identities and least-privilege worker interfaces before any untrusted workers.
3. Build versioned workforce manifests and capability registry, with policy-checked lifecycle and no dynamic arbitrary code loading.
4. Evaluate local model runtimes and licenses against actual owner hardware; introduce an adapter only after resource benchmarks.
5. Introduce controlled public evidence capture only after explicit network policy and input isolation.

No self-updates, deployments, purchases or autonomous external side effects are authorized. Owner-triggered research is a separately scoped GET capability; source enrollment does not execute a request. No services have been provisioned.
