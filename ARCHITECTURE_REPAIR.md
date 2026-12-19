# Council repair architecture and migration

This document covers the September 2026 repair and December workflow additions. `ARCHITECTURE.md` remains the historical baseline. The source checkout and `config/agents.yaml` stay in place. The latter is protected by SHA-256 `e6aa536311bc1eddbf4334dd34c8fd0cf3c42545ca99d030cde9f6e8331cf99c`.

## December 2026 additions

- **Workflow selection.** The Manager dispatches `standard` tasks to `Workflow` and `council` tasks to `CouncilWorkflow`. Standard keeps a single editing developer. Full Council prepares two separate copies and delivers the same brief to both developers in parallel. The local judge compares the actual patches and test results. Only a passing candidate can win. The controller replays the winner's tests and requests independent verification, QA and operations readiness reports. The global judge receives the local decision, test evidence and prior reports. A rejection returns to development within the original repair limit.
- **Evidence.** Each full run keeps its brief under `executions/<job>/<attempt>/`. Each `round-<n>/` directory retains both implementations, their patches, the comparison input, decisions and review records. Synchronous assignments are logged as delivered. The local judge's rationale becomes a project-scoped lesson, separate from the founder's acceptance decision. The controller checks the candidate manifest, patch, full test log and recorded report before admitting the run for review, downloading its ZIP, revising or accepting. The earlier unbundled records remain historical evidence.
- **Continuing work.** A revision keeps the original job ID, cumulative patch and ledger. Starting a new task from an accepted version requires an explicit selection in Runs or `--from-run`. The controller verifies the same-project approval and checks that the copied bytes match it. Neither operation edits the project source.
- **Cost.** The US$2 per-task limit also applies to Full Council. The shared US$20 calendar-month limit covers all model calls in this SQLite database, including unsettled reservations. Calls count against the month in which the reservation was made. For older rows without a call timestamp the calculation uses the parent job's creation time. The configured time zone defaults to Asia/Kolkata.
- **Receptionist.** The [local simulator](receptionist/README.md) uses its own database and report folder below the same data root. Back it up separately or include it with the complete state directory. Its local matching and self-message inbox work independently of model credentials.

## Runtime and authority

`scripts/Start-Local.ps1` checks the environment and prompt integrity, imports legacy state, and launches a hidden local Python server. `scripts/Stop-Local.ps1` checks the recorded process identity and requests graceful shutdown. The CLI is an HTTP client. Imports, status queries, and Chief of Staff construction do not start workers. A Windows named mutex allows one worker owner for this source workspace.

`%LOCALAPPDATA%\CouncilOfAgents\<source-path-hash>` contains `council.sqlite3`, `executions`, `artifacts`, `logs`, and `backups`. `scripts/preflight.py --paths` prints the exact paths. `COUNCIL_STATE_ROOT` overrides the parent for isolated tests. SQLite transactions are the writable authority for projects, tasks, messages, receipts, decisions, lessons, blockers, approvals, jobs, calls, and events. Legacy JSON/YAML files are retained as import evidence, never mirrored writable state.

Projects have immutable IDs and editable unique names. References use IDs. Project deletion archives metadata and retains audit history. Personal Kanban tasks may be completed directly; agent jobs require explicit acceptance of current verified evidence. Priority ordering is derived from the current validated priority.

## Job contract

Submission has a stable operation ID. Claiming and lease expiry are transactional; one job per project runs at a time. The runtime renews leases and recovers abandoned claims on restart. Initial execution plus two infrastructure retries is the limit. A result, phase, artifact reference, task update, and follow-up message commit together. Human message read receipts never acknowledge worker delivery. Legacy messages are imported without automatic replay to avoid unexpected calls.

The shared service exposes submission, detail, cancellation, revision, acceptance, and bounded resume through CLI/HTTP. Revisions and resume preserve the original task's call ledger and $2 ceiling. Failed and blocked jobs retain execution copies and evidence. Blocker resolution requires a note and emits an audit event; visibility does not depend on the recent activity window.

`Workflow` creates a disposable baseline and candidate, supplies project-scoped context, and accepts structured list/read/search/write/test actions. It runs actual Python unittest checks, allows two code repair rounds, then obtains separate verification, QA, and judge reports. Reports must say `passed: true` and contain the current artifact hash. A changed candidate invalidates acceptance. Simulated operations cannot count as success. The final deliverable contains a cumulative patch, file manifest, test log, and acceptance report. Acceptance records founder review; it does not apply a patch or deploy anything.

## Execution boundary

Paths reject traversal, absolute/drive paths, reserved Windows names, alternate data streams, and links or junctions that resolve outside the permitted root. Source copies exclude credentials, runtime state, configuration, dependencies, and credential-shaped content. Agent tools cannot invoke arbitrary shell commands or edit controller acceptance tests. Tests use a fixed command, clean environment, disposable working directory, deadline, and a Windows Job Object that terminates descendants on close.

This is **not an OS security sandbox**. Native generated Python runs under the user's account and can access host resources despite tool restrictions and the cleaned environment. Execution workspaces are exposure reduction, not a hostile-code trust boundary. Configuration is kept outside generated copies. No external deployment or automatic integration exists in this phase.

## Budget and model calls

Configured OpenRouter models and original system prompts remain unchanged. Context/tool contracts are separate messages. Before each call, the service fetches current model prices and reserves a conservative input-byte bound plus the maximum output tokens and request price. Provider routing has price caps and no hidden retries. Every development/review/revision call uses the same task ledger. Missing pricing, cancellation, or insufficient funds stops before the paid request. Reported usage cost settles the reservation; unknown charges retain it. Uncertain requests must not be assumed free.

Structured output is validated; a single fenced JSON block may be extracted from a narrative response, then subjected to the same validation. Malformed output is a typed failure. Model response diagnostics remain local. Sources for provider fields: [OpenRouter API overview](https://openrouter.ai/docs/api_reference/overview) and [usage accounting](https://openrouter.ai/docs/cookbook/administration/usage-accounting).

The dashboard shows calls, reported/reserved charges, execution state, evidence, and revision controls. Durations are stored with calls and tests; repairs are in the acceptance result. Founder acceptance, revision, cancellation, and blocker resolution are audited. Context is project scoped and bounded; proposed decisions are distinct from accepted founder decisions. Retrieved text is evidence, not executable instruction.

## Interface and calendar

Legacy routes and common CLI commands remain adapters. Mutation errors return HTTP errors. Kanban drag uses POST, checks the response, and refreshes from committed state. Dynamic text uses DOM text nodes; event handlers are listeners. Calendar day boundaries use Asia/Kolkata by default; stored application timestamps are UTC. Calendar testing is mocked; this rollout makes no live calendar changes.

## Migration and recovery procedure

1. Stop the local runtime. Do not run old source versions against legacy files during cutover.
2. Run `.\.venv\Scripts\python.exe scripts/migrate_state.py`. A named mutex excludes the new runtime. The importer hashes source records, saves a byte-preserving ZIP, imports in one transaction, checks unchanged source hashes, and records ambiguous references instead of guessing. Re-running finalizes interrupted backup/restore checks without duplicating records.
3. Inspect `migration-report.json` in local state. Check imported counts, unresolved records, excluded credential-shaped records, and `restore_verified`. Legacy completion claims are preserved only as historical metadata, not trusted modern verification.
4. Run the regression suite and start the runtime. Verify `/api/canonical-checks` points at the expected SQLite database. Do not enable simultaneous legacy and SQLite writers.
5. Create a consistent database export with `.\.venv\Scripts\python.exe scripts/backup_state.py`. It writes `runtime/backups/<timestamp>/council.sqlite3` and a checksum manifest and restores it into a temporary directory to check integrity and foreign keys. This database export does not include execution file trees. For a complete recovery set, stop the runtime and separately copy the entire workspace-specific local-state directory, including execution copies, artifacts, and logs, to your backup storage.
6. To restore: stop Council; retain the current local-state directory as a rollback copy. Verify the selected backup checksum. Restore the complete state directory to the same workspace path, or restore the SQLite export together with its matching execution/artifact trees. Do not combine a database with unrelated candidate files; hash checks will reject them. Ensure no old SQLite WAL/SHM files accompany a standalone database restore. Run `verify_restore()` on the restored database, then start Council and verify canonical paths. Source-path changes produce a different workspace hash and require an explicit state-directory relocation.

The actual import on 2026-09-21 contained 1 project, 1 task, 23 messages, 222 memories, and 3 blockers. No unresolved or excluded records were reported. The database restored successfully into a temporary location. Historical records remain unchanged in the checkout.

## Acceptance and known limits

See [REPAIR_VERIFICATION.md](REPAIR_VERIFICATION.md) for the completed checks and live pilot evidence: 58 regression tests passed; both pilot requirements reached verified review for US$1.3826515 across 33 calls. The exported patch was independently replayed against the original source and retested. The pilot needed controller fixes and explicit resumes; these are recorded rather than presented as unattended success.

Run `.\.venv\Scripts\python.exe test_e2e.py` for deterministic regressions and `.\.venv\Scripts\python.exe scripts/preflight.py` for prompt integrity. Browser verification uses a disposable fixture on port 8099 and checks safe HTML rendering and drag persistence after reload.

`scripts/run_pilot.py` executes the archive-overwrite task against the preserved pre-repair source, then requests the empty-board revision under the same job and budget. It never integrates its patch. `pilot-report.json` in local state is the authoritative live outcome; blocked or budget-exhausted runs are incomplete, even if an intermediate candidate passes tests. Paid calls are not part of deterministic tests. The pilot operation ID is stable, preventing reruns from silently creating a new budget.

The September pilot used the standard single-developer workflow. See [local verification](LOCAL_VERIFICATION.md) for December coverage of Full Council and the receptionist. Native tests run under the user's account. The local verification excluded external deployment, live calendar writes, credential migration and automatic patch integration.
