# Council of Agents Implementation Plan

> For Hermes: implement this plan step by step. Each task should be small, verifiable, and completed before moving on.

**Goal:** Turn the Council of Agents specification into a production-ready founder-facing operating layer with canonical project state, visible coordination, and enforceable quality gates.

**Architecture:**
- Treat ProjectManager, MessageBus, and Scribe as canonical domain owners.
- Keep the dashboard as a read model, never a hidden source of truth.
- Preserve the hybrid routing model from AGENT_SPEC and ARCHITECTURE together: direct execution is allowed for simple local work, but all meaningful inter-agent coordination must be routed through Manager and recorded in MessageBus.
- Enforce the exact lifecycle: created → briefed → development → verification → qa → operations → review → done.
- Fail closed when critical artifacts or writes are missing.
- Preserve the review rules: local judge and global judge stay separate, verification and QA are mandatory gates, and post-phase reflection artifacts must be written.
- Preserve the self-reflection phases and skill-learning loop so lessons feed back into future work.

**Tech Stack:**
- Python
- YAML for project overview records
- JSON for messages, reports, and judgments
- Kanban/task store
- FastAPI dashboard
- Existing Hermes agent framework

---

## Step 1: Lock the canonical contracts

**Objective:** Define the one true source of truth for each domain.

**Files:**
- Modify: `core/project_manager.py`
- Modify: `core/message_bus.py`
- Modify: `core/kanban.py`
- Modify: `agents/scribe/scribe.py`
- Modify: `dashboard/app.py`
- Modify: `agents/judge/local_judge.py`
- Modify: `agents/judge/global_judge.py`
- Modify: `agents/verification/verification_agent.py`
- Modify: `agents/qa/qa_agent.py`

**Work:**
- Confirm ProjectManager owns project records, folders, overview YAML, and lifecycle state.
- Confirm MessageBus owns inter-agent messages and message logs.
- Confirm Scribe owns task creation, kanban synchronization, reflection summaries, and task-action artifacts.
- Confirm the dashboard only reads from canonical stores.
- Confirm local judge, global judge, verification, and QA each have one explicit artifact contract.

**Verification:**
- Search the repo for duplicate or conflicting ownership.
- Ensure each domain has one canonical write path.
- Confirm judge, verification, and QA outputs are stored where downstream readers expect them.

---

## Step 2: Enforce the lifecycle exactly

**Objective:** Make every runtime writer use the canonical lifecycle states only.

**Files:**
- Modify: `core/project_manager.py`
- Modify: `main.py`
- Modify: `agents/manager/manager.py`
- Modify: `agents/cos/chief_of_staff.py`
- Modify: `agents/scribe/scribe.py`

**Canonical states:**
- created
- briefed
- development
- verification
- qa
- operations
- review
- done

**Work:**
- Set new projects to `created`.
- Replace non-canonical status labels like `development-complete` and `ready-for-review`.
- Update manager phase progression to use only canonical states.
- Ensure every transition updates the project record explicitly.
- Ensure the Scribe reflects phase changes rather than inventing parallel lifecycle labels.

**Verification:**
- Run a repo-wide search for old lifecycle labels.
- Confirm the runtime writers only emit the canonical states.
- Confirm Scribe and the project record agree on phase names.
- Compile affected files.

---

## Step 3: Make project creation fully end-to-end

**Objective:** Ensure project creation always produces a real project record and usable workspace.

**Files:**
- Modify: `core/project_manager.py`
- Modify: `agents/cos/chief_of_staff.py`
- Modify: `main.py`

**Work:**
- Create the project folder, workspace folder, overview YAML, and requirements document.
- Ensure CoS creates the project record before delegation.
- Ensure the manager receives a project-created message in MessageBus.
- Fail closed if project creation fails.

**Verification:**
- Create a fresh test project in a clean temp directory.
- Confirm the project folder, workspace folder, overview file, and requirements file exist.
- Confirm CoS returns the project path and workspace path.

---

## Step 4: Standardize artifact paths for development decisions

**Objective:** Make local judge output land in the canonical development decision store.

**Files:**
- Modify: `agents/judge/local_judge.py`
- Modify: `agents/judge/global_judge.py`
- Modify: `core/project_manager.py`
- Modify: `agents/manager/manager.py`

**Work:**
- Store local judge decisions in `memory/development/decisions`.
- Ensure the global judge reads the correct local artifacts.
- Ensure Manager can route dispute-resolution and judgment follow-up through the canonical decision flow.
- Keep decision artifacts structured and auditable.

**Verification:**
- Run the local judge on a sample project.
- Confirm the decision JSON appears in the canonical folder.
- Confirm the global judge reads from the same contract.
- Confirm Manager can resolve or escalate when a judgment dispute appears.

---

## Step 5: Standardize verification artifacts

**Objective:** Ensure verification writes a structured report in the expected location and format.

**Files:**
- Modify: `agents/verification/verification_agent.py`
- Modify: `core/project_manager.py`

**Work:**
- Write verification reports to `memory/verification/reports`.
- Include pass/fail coverage, gaps, blockers, and overall result.
- Fail closed if requirements or outputs are missing.

**Verification:**
- Run verification against a sample project.
- Confirm the report file is written.
- Confirm the report contains structured fields and clear failure reasons when inputs are missing.

---

## Step 6: Standardize QA artifacts

**Objective:** Ensure QA writes test reports and bug findings to canonical stores.

**Files:**
- Modify: `agents/qa/qa_agent.py`
- Modify: `core/project_manager.py`

**Work:**
- Write QA test reports to `memory/qa/test-reports`.
- Write bug findings to the QA memory area.
- Keep severity explicit and block progression on critical failures.

**Verification:**
- Run QA on a sample project.
- Confirm the QA report is written.
- Confirm bugs are grouped and severity is visible.

---

## Step 7: Make MessageBus the audit trail for meaningful coordination

**Objective:** Ensure all meaningful inter-agent exchanges are recorded.

**Files:**
- Modify: `core/message_bus.py`
- Modify: `agents/cos/chief_of_staff.py`
- Modify: `agents/manager/manager.py`
- Modify: `agents/judge/local_judge.py`
- Modify: `agents/judge/global_judge.py`
- Modify: `agents/verification/verification_agent.py`
- Modify: `agents/qa/qa_agent.py`
- Modify: `dashboard/app.py`

**Work:**
- Record coordination messages for project creation, delegation, judge outputs, verification, QA, and phase transitions.
- Ensure the message log is persisted.
- Keep direct execution possible, but never invisible.
- Make the dashboard read the persisted message log rather than an alternate source of truth.

**Verification:**
- Trigger one full project flow.
- Confirm messages were written for each meaningful handoff.
- Confirm the message log persists.
- Confirm the dashboard can surface recent messages from the canonical log.

---

## Step 8: Make the dashboard reflect founder mental model

**Objective:** Put projects first and show operational visibility clearly.

**Files:**
- Modify: `dashboard/app.py`
- Modify: any dashboard templates/components used by the app

**Work:**
- Make the home view prioritize projects.
- Show project name, client, phase, status, recent messages, blocked items, and outstanding decisions.
- Keep kanban as a drill-down, not the primary object.

**Verification:**
- Load the dashboard with sample data.
- Confirm project information appears first.
- Confirm messages and blocking items are visible without digging.

---

## Step 9: Ensure memory influences reasoning agents

**Objective:** Make reasoning agents load recent context before making decisions.

**Files:**
- Modify: `agents/cos/chief_of_staff.py`
- Modify: `agents/manager/manager.py`
- Modify: `agents/judge/local_judge.py`
- Modify: `agents/judge/global_judge.py`
- Modify: `agents/verification/verification_agent.py`
- Modify: `agents/qa/qa_agent.py`
- Modify: `agents/scribe/scribe.py`

**Work:**
- Load recent project overview, decisions, founder preferences, and constraints.
- Keep memory outputs durable and relevant.
- Make memory influence routing and judgment.
- Ensure Scribe records lessons learned after each phase so self-reflection is not lost.

**Verification:**
- Inspect an agent run with project context available.
- Confirm the output reflects current project state and recent decisions.
- Confirm post-phase lesson artifacts are written.

---

## Step 10: Enforce fail-closed behavior for critical operations

**Objective:** Stop pretending success when a critical write or artifact is missing.

**Files:**
- Modify: `core/project_manager.py`
- Modify: `core/message_bus.py`
- Modify: `agents/scribe/scribe.py`
- Modify: `agents/judge/global_judge.py`
- Modify: `agents/verification/verification_agent.py`
- Modify: `agents/qa/qa_agent.py`
- Modify: `dashboard/app.py`

**Work:**
- Fail explicitly on missing project creation, missing required artifacts, missing message log writes, and failed task sync.
- Surface errors clearly.
- Block progression when a required gate cannot complete.
- Make the dashboard show the failure instead of hiding it behind stale data.

**Verification:**
- Simulate a missing artifact or failed write.
- Confirm the system blocks progression and returns an explicit error.
- Confirm the dashboard surfaces the failure state clearly.

---

## Step 11: Keep routing hybrid but unambiguous

**Objective:** Clarify when direct calls are allowed and when MessageBus must be used.

**Files:**
- Modify: `agents/cos/chief_of_staff.py`
- Modify: `agents/manager/manager.py`
- Modify: `core/message_bus.py`
- Modify: `AGENT_SPEC.md` only if clarification is needed in the spec text itself

**Work:**
- Allow direct calls for simple execution.
- Require MessageBus for coordination, visibility, and multi-agent workflows.
- Ensure complex workflows never lose auditability.
- Keep the CoS/Manager boundary aligned with the architecture document’s orchestration expectations.

**Verification:**
- Review the routing paths in CoS and Manager.
- Confirm every meaningful handoff is logged.
- Confirm Manager remains the central orchestration hub for inter-agent coordination.

---

## Step 12: Final production-readiness check

**Objective:** Validate the system against the combined requirements from AGENT_SPEC.md, ARCHITECTURE.md, and AGENT_REVIEW.md.

**Files:**
- All touched runtime files
- `test_e2e.py`
- `dashboard/app.py`

**Checklist:**
- Project creation always creates a real project record before delegation
- MessageBus always records meaningful agent-to-agent communication
- Manager remains the orchestration hub for inter-agent coordination
- Scribe keeps kanban/task state synchronized and records reflection outputs
- Dashboard shows projects first and reads canonical stores only
- Lifecycle follows the exact state sequence
- Memory is loaded for reasoning agents
- Judges write structured artifacts and read the correct downstream inputs
- Verification and QA can block progression
- Required writes fail closed
- Direct execution and MessageBus coexist cleanly
- No hidden duplicate source of truth remains for project, message, or task state

**Verification:**
- Run the end-to-end test suite.
- Run a sample project flow from creation to review.
- Confirm all canonical files exist and are updated.
- Confirm the dashboard reflects the same state as the canonical stores.

---

## Execution rule

Do not move to the next step until the current step is verified.

## Final output requirement

At the end of implementation, the system should behave like one coherent operating layer for the founder:
- projects exist when discussed
- messages are visible
- tasks stay synchronized
- reviews are auditable
- lifecycle is explicit
- failures are obvious
- cost stays controlled
- dashboard matches the canonical stores
