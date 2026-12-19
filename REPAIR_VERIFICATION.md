# Repair verification — 21 September 2026

The repaired local runtime is running at http://127.0.0.1:8080. The self-improvement deliverable is in **review**, not accepted or integrated.

## Verified results

| Check | Result |
|---|---|
| Deterministic regression suite | 58 tests passed, Python 3.14.2 |
| Prompt/config integrity | Original SHA-256 unchanged |
| Browser | Drag-and-drop persisted after reload; injected HTML rendered as text, no injected image or script execution |
| Runtime ownership | A competing process was excluded by the Windows mutex |
| Native test containment | Timeout terminated the test process and its spawned descendant |
| Launcher | Start, CLI status, graceful stop, and restart passed |
| SQLite | Live integrity check returned `ok` |
| Migration | 1 project, 1 task, 23 messages, 222 memories, 3 blockers; no unresolved records |
| Backup | Byte-preserving legacy ZIP; consistent SQLite export restored into a temporary location successfully |
| Live self-improvement | Both original archive fix and requested empty-board revision passed |
| Patch replay | Applied to a fresh original copy, recreated the exact candidate hash, and passed all five pilot tests |

The live task used **33 OpenRouter calls and US$1.3826515**, including failed calls, reviews, repair attempts, and the revision. All calls have reported charges; no uncertain reservations remain. The budget was never increased. The ledger records four operator interventions: three explicit resumes and the requested revision. During the pilot, controller fixes addressed structured-response formatting, incomplete output, and patch line endings. This is a verified assisted pilot, not evidence of unattended reliability across arbitrary projects.

Candidate SHA-256: `21f3126802e4dc0b760feb2bfacfd732ca7b3ae2907a632910050b807f6a5eba`.

## Deliverables

- [Reviewable cumulative patch](runtime/self-improvement/changes.patch)
- [Acceptance, review reports, and manifest](runtime/self-improvement/acceptance.json)
- [Call-by-call cost ledger](runtime/self-improvement/cost-ledger.json)
- [Failing original regression evidence](runtime/self-improvement/baseline-failure.log)
- [Passing candidate tests](runtime/self-improvement/tests.log)
- [Independent patch replay tests](runtime/self-improvement/patch-replay-tests.log)
- [Architecture, contracts, and migration/restore guide](ARCHITECTURE_REPAIR.md)

The final database export is `runtime/backups/20260921T095341943003Z/council.sqlite3`, SHA-256 `4441660b7ae7d9ad4ff588e601f29f1f71460a353bb90b33be9e7091b999a833`. Its manifest notes that execution/artifact file trees require separate backup. Exported evidence and backups are ignored runtime files, not source files committed to Git.

## Regression coverage

`tests/test_repairs.py` covers canonical state, read receipts, priority changes, guarded task moves, stable identity, concurrent writes, lease recovery, retry exhaustion, deduplication, budgets, stale/missing evidence, path boundaries, clean subprocess environments, scoped context, HTTP errors, imports without workers, migrations, and prompt integrity.

`tests/test_workflow.py` exercises the shared workflow with mocked provider responses and real test subprocesses, rejects stale reviewer hashes, and checks ownership from another process. `tests/test_recovery.py` covers cumulative revision patches, cancellation/resume accounting, shared conversation budgets, persistent approval resolution, Unicode context limits, Windows junctions, acceptance-file protection, and process descendants. `tests/test_calendar_mock.py` checks midnight IST boundaries and conversion of naive scheduling times into UTC without live calendar calls.

## Limits

Native Windows execution is not an OS security sandbox. The pilot fixes a narrow defect in the preserved legacy JSON archiver; reviewers also noted corrupt-archive handling and concurrent legacy file updates as outside this pilot. The running repaired board uses transactional SQLite. The workflow currently has one editing developer with independent verification, QA, and local judge review; other agent entrypoints use compatibility adapters. No external deployment, live calendar mutation, credential copying into generated workspaces, or automatic patch integration occurred.

The existing test dependencies emit deprecation warnings, but all tests pass. The original `ARCHITECTURE.md` remains unchanged. Existing user edits were retained, including the legacy Kanban data.
