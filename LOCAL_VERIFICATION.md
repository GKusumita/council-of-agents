# Local verification · 15 December 2026

The [Council dashboard](http://127.0.0.1:8080/) and [receptionist](http://127.0.0.1:8080/receptionist) passed the local checks below on Windows and Python 3.14.2. The existing `demo` record retains its imported phase. The receptionist opens from its project card without submitting the project to a paid agent or recording approval on the founder's behalf.

## Council

| Area | Evidence |
|---|---|
| Founder intake and Manager | A named project is saved before assignment. Tests cover missing briefs, rename and name reuse, duplicate delivery and malformed messages. |
| Project and Kanban | The board follows the managed task through claim, interruption, revision, review and acceptance. A separate project cannot reuse another project's accepted files. |
| Development | Full Council tests synchronize the two developer calls, compare the identical briefs and check that distinct implementations reach the local judge. Test runs use deterministic provider responses and real copies, SQLite transactions and Python test subprocesses. |
| Judges, verification and QA | A passing second developer was selected and independently retested. A failing candidate and a stale choice were refused. A rejected global review triggered repairs. Repeated rejection left the run blocked. |
| Operations | The full workflow requests a local readiness assessment before global review. No deployment was performed. |
| Review and memory | A ZIP was checked against the selected files and patch. Changed logs, changed source, mismatched approval and missing patches prevent acceptance. The judge's rationale is retained as a lesson and the founder's decision is stored separately. |
| Budget and recovery | Simulated usage exercises task and monthly ceilings, concurrent reservations, month rollover and unsettled calls. The pre-launch database export passed a restore check. SQLite reported `ok` on the running database. |
| Browser and launcher | The browser test submitted a Full Council project on a temporary instance with workers disabled. A second check verified the actual local dashboard, Runs controls and receptionist link at desktop and phone widths. Start, graceful stop and restart were tested, including with a dashboard open. |

## Receptionist

The local browser walkthrough covered a missed call, a greeting, name and service collection, a playbook price answer, a booking handoff, an owner reply and a resolved row in the daily report. The test data was confined to a disposable instance. A [sample report with six fictional calls](output/pdf/receptionist-sample.pdf) was generated separately and visually checked at A4 size.

Tests also cover duplicate events, answered and outgoing calls, questions before qualification, paraphrases, unknown questions, persistent inbox state, midnight in India, automatic PDF snapshots, empty days and multi-page reports. See [the walkthrough](receptionist/README.md).

## Reproduce the checks

From PowerShell at the repository root, use the environment created by the launcher.

```powershell
.\.venv\Scripts\python.exe scripts/preflight.py
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe test_e2e.py
.\.venv\Scripts\python.exe main.py status
```

The final regression run passed **118 tests**. Prompt integrity, dependency checks, JavaScript syntax and Git whitespace checks passed. FastAPI's test client emitted deprecation warnings. The existing local Council ledger remained at **US$0** for this work.

## Limits and remaining review

- Live provider availability, current pricing and the quality of paid model responses remain untested. The tests exercise orchestration with controlled model replies.
- Two imported assignments and one older developer alert were left open. Their original messages can be read on the dashboard. Replaying them could start duplicate work.
- The receptionist uses a local playbook and simulated messages. It cannot receive real calls or send live WhatsApp messages. It does not run as a hosted service.
- Generated tests execute under the local user account. Only run trusted code. The application saves proposed changes for review and leaves integration to the founder.
