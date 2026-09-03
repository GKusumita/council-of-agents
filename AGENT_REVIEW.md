# Council of Agents Review

Date: 2026-06-16
Scope: Structure, working behavior, memory flow, message flow, project lifecycle, dashboard visibility, and agent-by-agent responsibilities.

## Executive Summary

The Council of Agents codebase is functional, but the biggest problems are not raw model quality. The real issues are orchestration, state ownership, artifact alignment, and visibility.

In practice, the system had three recurring failures:
1. A request could be discussed in CoS without becoming a real project record.
2. Inter-agent communication existed, but the UI did not consistently reveal it.
3. Several agents produced output, but their decisions were not always written to the same artifact locations, so downstream agents could not reliably see or act on them.

The good news is that the project already has most of the intended building blocks:
- Chief of Staff intent parsing and routing
- Manager delegation hub
- Dev agents for parallel work
- Judges for comparison and final approval
- Verification / QA / Operations stages
- Scribe for task synchronization
- ProjectManager for filesystem-backed project records
- MessageBus for inter-agent messages
- Dashboard for visibility

The main problem is that these pieces were not always aligned on the same source of truth.

---

## 1. What is wrong with the system overall

### 1.1 State is fragmented
The system spreads responsibility across multiple components:
- CoS handles conversation, calendar routing, task delegation, and project creation intent.
- main.py / CLI handles manual commands, project listing, phase execution, and system status.
- ProjectManager owns project folders and overview files.
- MessageBus owns inbox/outbox message files and message logs.
- Dashboard reads project and message data for the UI.

That division is not inherently bad, but the current implementation allows the same concept to be represented in several places at once:
- a project brief in chat
- a project folder on disk
- a kanban task
- a message to Manager
- a dashboard card

If one of those writes does not happen, the rest of the pipeline may still continue, which makes the system appear to work while actually losing state.

### 1.2 Project creation was not truly end-to-end
The most important bug was that a user could ask CoS to create a project, and the system would sometimes only forward a brief instead of actually creating the project record.

That meant:
- the project name never appeared in the project registry
- no project folder was created
- no workspace directory existed
- the UI had nothing to display
- later phase actions had no canonical project anchor

That is why a project like `demo` could be discussed but still not appear in the system.

### 1.3 Message visibility was incomplete
The inter-agent message bus was present, but the UI did not reliably show those communications.

The reason was not that messages did not exist. The problem was that the UI and the bus were not sufficiently joined:
- the bus stored mailbox messages and a message log
- the dashboard needed a readable log file to display recent activity
- if the log was absent or stale, the UI appeared empty

This created the impression that agents were not talking, even when they were.

### 1.4 Judges were not fully aligned
The review found a structural mismatch between the local judge and the global judge workflow.

The local judge could write its output to a path that the global judge did not naturally read. That creates a broken judgment chain:
- local review happens
- final review does not reliably consume it
- the system can claim incompleteness or miss a valid decision

This is a classic artifact contract problem.

### 1.5 Memory is present, but not yet consistently operationalized
The code now supports memory writes in the CoS path and some agent memory wiring exists, but the broader system still treats memory mostly as a persistence layer rather than a working input to reasoning.

In other words:
- agents can save things
- but not all agents reliably load recent context before acting

That reduces the value of memory, because it becomes a passive log instead of an active workflow helper.

### 1.6 The dashboard was too hidden by default
The dashboard originally emphasized Kanban first, even when the more important thing for the founder was project existence and status.

That made the system feel empty or broken, because projects existed in the project store but were not foregrounded in the UI.

---

## 2. What I fixed now

### 2.1 CoS now creates a real project record before delegating
I fixed the project-creation flow so that when CoS handles a project creation request, it now:
- creates the project folder structure
- creates the project overview file
- creates the workspace directory
- sends the project brief to Manager

This closes the gap where a project could be discussed but never actually tracked.

### 2.2 Message logs now persist to a UI-readable file
I updated the message bus so every inter-agent message is written to:
- `/home/agentuser/council-of-agents/logs/message-log.json`

I also updated the dashboard to read that log path.

That means the communication trail can now surface in the UI instead of remaining invisible in mailbox folders.

### 2.3 Dashboard now defaults to Projects instead of Kanban
I changed the dashboard’s default landing behavior so Projects are front and center.

This makes the system feel like a project workspace rather than a task board that happens to know about projects.

### 2.4 Dashboard now shows project summary cards on the home view
I added project summary cards so projects are visible immediately on the main dashboard, not buried only inside a secondary tab.

Each card highlights:
- project name
- client
- phase
- status

This makes the project registry visible at a glance.

### 2.5 I verified the demo project now exists
I ran a live check and confirmed the project now exists at:
- `/home/agentuser/council-of-agents/projects/master/demo`

And the overview file is present with the correct name and requirements.

---

## 3. Agent-by-agent review

### 3.1 Chief of Staff
Role:
- primary human-facing entry point
- parses founder intent
- routes calendar, task, project, and delegation requests
- writes conversation to memory

What is good:
- It has the right central role.
- It can interpret natural language into actionable workflows.
- It persists exchanges into memory.
- It can delegate to Manager and route tasks.

What was wrong:
- Project creation was not always turned into a real system object.
- The CoS could forward a brief without creating a canonical project record.
- This caused project visibility failures.

What is fixed now:
- CoS now creates the project record first, then delegates the brief.

What can be better:
- It should classify more request types explicitly.
- It should make stronger use of stored memory for repeated founder preferences and prior project context.
- It should expose clearer project lifecycle status in its replies.

### 3.2 Manager
Role:
- orchestration hub
- receives work from CoS
- creates briefs and manages downstream agent activity

What is good:
- It is the right place for task breakdown and coordination.
- It sits between founder intent and execution agents.

What is wrong:
- It still depends on project context being present and correctly named.
- Fallback behavior can be too loose.
- If the project is not explicit, routing can become ambiguous.

What can be better:
- Require a strict project context contract.
- Reject or clearly resolve ambiguous project references.
- Log the project brief and resulting actions in a durable project artifact.

### 3.3 Dev Agent 1
Role:
- primary implementation agent
- should produce one implementation approach or code direction

What is good:
- It is a dedicated implementation worker.
- It can act independently in parallel with Dev Agent 2.

What was wrong:
- It did not consistently participate in shared memory behavior earlier.
- It can produce useful output, but continuity across runs is still weak.

What is fixed now:
- It was wired to shared memory support earlier in the session.

What can be better:
- Inject recent project memory into its prompt more consistently.
- Make its output format more structured so judge comparison is easier.
- Capture architecture decisions separately from raw implementation ideas.

### 3.4 Dev Agent 2
Role:
- secondary implementation agent
- should provide an alternative or complementary technical direction

What is good:
- It gives the system a second implementation perspective.
- It supports comparison and reduces single-model bias.

What was wrong:
- Same as Dev Agent 1: earlier memory wiring was incomplete.
- It can become too similar to Dev Agent 1 unless given a distinct role.

What is fixed now:
- It was also wired into shared memory support.

What can be better:
- Give it a more distinct persona or technical angle.
- Force more explicit tradeoff analysis.
- Require a concise summary of why its solution differs.

### 3.5 Local Judge
Role:
- compares implementation options at a stage level
- selects the better approach for the current phase

What is good:
- The local judge is useful for narrowing multiple candidate solutions.
- It is a good quality-control stage before final judgment.

What was wrong:
- Its judgment output path was not aligned with the global judge’s expectations.
- That can make its decision effectively invisible downstream.

What can be better:
- Standardize judgment artifact names and folders.
- Write to a shared decision location, not a private path.
- Include explicit decision rationale and comparison criteria.

### 3.6 Global Judge
Role:
- final review and approval before founder review

What is good:
- It provides a final checkpoint before release or review.
- It is the right place for cross-agent consistency checking.

What was wrong:
- It depended on file-layout assumptions that could miss actual judge outputs.
- Sparse or misfiled artifacts could lead to false negatives.

What can be better:
- Make it read a canonical decision registry.
- Require explicit evidence of local judgment, verification, and QA status.
- Fail closed instead of assuming completeness from missing artifacts.

### 3.7 Verification Agent
Role:
- checks whether implementation meets requirements

What is good:
- This stage is conceptually correct and necessary.
- It reduces the chance of false completion.

What can be better:
- It should emit a structured verification report.
- It should write the exact requirements checked, pass/fail status, and gaps.
- It should feed into a project-wide decision trail.

### 3.8 QA Agent
Role:
- performs quality assurance
- checks edge cases and testability

What is good:
- This adds a proper quality layer beyond implementation.
- It gives the system a place to document test concerns.

What can be better:
- QA should emit a richer artifact: test ideas, gaps, regressions, and risk level.
- It should influence global judgment more directly.
- It should be able to flag missing tests as a blocker.

### 3.9 Operations Agent
Role:
- deployment, runtime, monitoring, and post-release support

What is good:
- The role exists and completes the lifecycle picture.
- It gives the council a production-minded agent.

What can be better:
- It needs more explicit deployment/monitoring artifact conventions.
- It should record operational lessons in a reusable way.
- It should be more tightly connected to release readiness and rollback logic.

### 3.10 Scribe
Role:
- task synchronization
- project task creation and decision recording
- kanban alignment

What is good:
- Scribe is a very important glue agent.
- It turns abstract work into visible tasks.
- It helps keep the kanban board current.

What was wrong:
- If kanban coupling is missing, task sync can silently fail.
- That makes tracking appear worse than it is.

What can be better:
- Make task synchronization visibly fail when kanban is unavailable.
- Add stronger logging for task creation/movement.
- Have Scribe also summarize project progress, not just task movement.

---

## 4. Architecture and workflow issues

### 4.1 There should be one canonical source of truth
Right now, the project life is represented in multiple places.

Better architecture:
- ProjectManager owns project records
- MessageBus owns messages
- Scribe owns task synchronization
- CoS owns founder-level intent and routing
- Dashboard reads from these canonical stores, not duplicate state

### 4.2 Project lifecycle should be explicit
The system should have a clear lifecycle model such as:
- created
- briefed
- development
- verification
- qa
- operations
- review
- done

Each transition should write one artifact and update one central state file.

### 4.3 Agents need stronger context injection
Memory is only helpful if reasoning agents use it.

Recommended pattern:
- load recent memory before each reasoning step
- include recent project overview and last decisions in prompts
- write the result back to memory after completion

This is especially important for:
- CoS
- Manager
- Judges
- Verification
- QA

### 4.4 Message visibility should be project-aware
A flat global message feed is useful, but not enough.

Better approach:
- show messages by project
- show messages by sender/receiver
- show unread by agent
- link messages to the relevant phase

### 4.5 The UI should reflect the user’s mental model
The founder thinks in terms of projects and current status, not just task columns.

So the UI should prioritize:
- active projects
- current phase
- recent messages
- blocked items
- outstanding decisions

Kanban should be a drill-down, not the only visible surface.

---

## 5. Current model configuration summary

Based on the configuration reviewed earlier, the current model setup is roughly:
- Chief of Staff: Claude Sonnet 4
- Manager: Claude Sonnet 4
- Dev Agent 1: Claude Sonnet 4
- Dev Agent 2: GPT-4o
- Local Judge: Claude Sonnet 4
- Verification: GPT-4o
- QA: Claude Sonnet 4
- Operations: Claude Sonnet 4
- Global Judge: Claude Sonnet 4
- Scribe: Claude Sonnet 4

This is broadly sensible.

Comments:
- Sonnet 4 is appropriate for reasoning-heavy orchestration roles.
- GPT-4o is a good fit for fast implementation/checking roles.
- The biggest opportunity is not model replacement, but role clarity and artifact discipline.

If cost needs tightening later, Scribe and some procedural operations tasks may be candidates for cheaper models.

---

## 6. Detailed fixes completed in this session

1. Fixed CoS project creation flow.
2. Fixed message log persistence for UI visibility.
3. Updated dashboard landing emphasis toward Projects.
4. Added project cards to the dashboard home view.
5. Verified that the demo project now exists in the filesystem.
6. Confirmed the UI can now read the message log source.

---

## 7. Priority improvement list

### High priority
- Unify ProjectManager / MessageBus / Scribe / dashboard around one canonical state model.
- Standardize artifact paths for judge output.
- Make memory loading part of normal agent reasoning, not just logging.
- Add explicit lifecycle state transitions and phase tracking.

### Medium priority
- Improve dashboard drill-down for projects and messages.
- Strengthen QA and verification artifact structure.
- Make Manager stricter about project context.
- Improve error surfacing when task sync or message logging fails.

### Lower priority
- Tune model choices for cost.
- Refine agent personality/style prompts.
- Add richer analytics and historical trends.

---

## 8. Bottom line

The system is not fundamentally broken. The biggest issue was that several good components were not tied together tightly enough.

The most important fix was making project creation real, not just conversational.

The next most important step is to make all agents read and write the same lifecycle/state story so that:
- projects always exist when discussed
- messages always show up where the founder can see them
- judges always read the same artifacts
- the dashboard reflects reality instead of only one slice of it

That is what will make the Council of Agents feel reliable instead of fragmented.
