# Council of Agents — Urgent Fix Priority List

Source documents reviewed:
- AGENT_SPEC.md
- AGENT_REVIEW.md
- ARCHITECTURE.md

Purpose:
- identify the most urgent production blockers
- define the order to fix them
- record how changing one agent or file can introduce regressions in another

## 1. Urgent priorities

### P0 — Blocker: project creation must be end-to-end
Problem:
- CoS can discuss a project without guaranteeing a real project record exists.
- This breaks the whole system because everything else depends on a canonical project anchor.

Must fix:
- CoS must create the project record first.
- ProjectManager must own the project folder, overview file, and lifecycle state.
- Manager must only receive a brief after the project record exists.

Affects:
- CoS
- ProjectManager
- Manager
- Dashboard
- Scribe
- any downstream phase agent that expects a project path

Regression risk:
- If CoS changes the project creation flow without updating Manager input expectations, Manager may receive an incomplete brief.
- If ProjectManager path naming changes, dashboard project cards and phase agents may stop finding the project.

### P0 — Blocker: canonical artifact contract is inconsistent
Problem:
- Several agents produce output, but not always in the same canonical location.
- Global Judge and downstream agents can miss the real decision.

Must fix:
- Define exact artifact paths for project, message, task, judge, verification, and QA output.
- Require each agent to write only to its owned store.
- Make missing artifact writes fail closed.

Affects:
- Local Judge
- Global Judge
- Verification
- QA
- Operations
- Scribe
- Dashboard

Regression risk:
- Standardizing judge paths can break any code that reads old paths.
- If the dashboard still reads stale file locations, it will appear empty even when agents are working.

### P0 — Blocker: dashboard visibility must reflect reality
Problem:
- The dashboard previously hid projects behind kanban-first behavior.
- Message visibility also depended on a readable log file.

Must fix:
- Dashboard home must show Projects first.
- Dashboard must read MessageBus log consistently.
- Project cards must point to the canonical project record.

Affects:
- Dashboard
- MessageBus
- ProjectManager
- CoS

Regression risk:
- If the dashboard is updated before the log path is stabilized, it may show empty or stale activity.
- If project summaries depend on fields that change in ProjectManager, the UI can break.

### P0 — Blocker: lifecycle must be exact and enforced
Problem:
- The lifecycle is defined as exact, but enforcement may be loose.
- If lifecycle transitions are not canonical, agents will drift.

Must fix:
- Enforce the exact state machine:
  created → briefed → development → verification → qa → operations → review → done
- Store lifecycle state in the project record only.
- Reject illegal transitions.

Affects:
- ProjectManager
- CoS
- Manager
- Verification
- QA
- Operations
- Global Judge

Regression risk:
- Agents that assume flexible phases may stop working until their prompts or logic are aligned.
- Any hidden phase names in old code become bugs.

### P0 — Blocker: MessageBus and direct execution need a clear rule
Problem:
- AGENT_SPEC says hybrid routing is allowed.
- ARCHITECTURE says all inter-agent communication flows through Manager.
- These are not the same rule.

Must fix:
- Choose the actual execution rule for the codebase.
- If keeping hybrid routing, define when direct calls are allowed and when MessageBus is mandatory.
- If Manager remains the hub for complex workflows, make that explicit.

Affects:
- CoS
- Manager
- MessageBus
- all agent routing logic

Regression risk:
- Fixing CoS routing without updating Manager/message protocol can create duplicate or missing messages.
- A hybrid rule without clear thresholds can cause inconsistent behavior across agents.

## 2. High priority next layer

### P1 — Judges must read the correct artifacts
Problem:
- Local Judge and Global Judge can drift if they read different paths.

Must fix:
- Standardize judge output paths.
- Local Judge writes a local decision artifact.
- Global Judge reads that exact artifact plus verification and QA reports.

Affects:
- Local Judge
- Global Judge
- Verification
- QA
- Manager

Regression risk:
- Changing judge artifact names can break review automation and any summary scripts.

### P1 — Memory must be loaded for reasoning agents
Problem:
- Memory exists, but may not be part of normal reasoning.

Must fix:
- CoS, Manager, Judges, Verification, and QA must load recent memory and latest project context before reasoning.
- Writes should persist decisions back into memory.

Affects:
- CoS
- Manager
- Judges
- Verification
- QA
- memory-loading helpers

Regression risk:
- If memory payloads become too large, prompt size or latency can increase.
- If memory schema changes, all loaders must be updated together.

### P1 — Scribe must reliably sync kanban/task state
Problem:
- Task synchronization can silently fail if kanban coupling is missing.

Must fix:
- Scribe must own task synchronization.
- Sync failures must be visible.
- Task state must match project state.

Affects:
- Scribe
- Dashboard
- ProjectManager
- CoS
- Manager

Regression risk:
- Updating task formats can break kanban cards and task summaries.

## 3. Lower priority

### P2 — Model cost routing
Problem:
- Budget is limited to $20/month.
- Model routing should be optimized after core reliability is stable.

Must fix:
- Keep reasoning-heavy models on orchestration and review.
- Use cheaper models for procedural work.

Affects:
- all agents
- config/model routing

Regression risk:
- Cost optimization can accidentally reduce quality if applied too aggressively.

### P2 — Agent role clarity and prompt precision
Problem:
- Some agents can behave too similarly.

Must fix:
- Dev Agent 1 and Dev Agent 2 should have distinct output style and tradeoff focus.
- Manager should enforce strict project context.

Affects:
- Dev Agent 1
- Dev Agent 2
- Manager
- Local Judge

Regression risk:
- Over-tightening roles may reduce flexibility in edge cases.

## 4. Fix order recommendation

Recommended sequence:
1. Project creation end-to-end
2. Canonical artifact paths
3. Dashboard visibility and log reading
4. Exact lifecycle enforcement
5. Routing rule clarification
6. Judge artifact alignment
7. Memory loading for reasoning agents
8. Scribe kanban sync hardening
9. Model cost routing
10. Prompt and role refinement

## 5. Cross-agent impact notes

- Fixing CoS project creation without updating ProjectManager will create a mismatch between chat intent and filesystem state.
- Fixing ProjectManager lifecycle without updating Manager can cause Manager to send briefs to the wrong phase.
- Fixing MessageBus logging without updating Dashboard will make messages invisible again.
- Fixing Local Judge output without updating Global Judge will break final review.
- Fixing Scribe task sync without updating Dashboard kanban views will make task changes appear lost.
- Fixing memory loading without normalizing memory format can create inconsistent reasoning across agents.

## 6. Immediate next action

Start with P0 items only. Do not optimize cost or prompt style until:
- project creation is canonical
- artifact writes are canonical
- dashboard visibility is correct
- lifecycle enforcement is strict
- routing rules are unambiguous
