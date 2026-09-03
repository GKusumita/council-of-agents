# Council of Agents — Demo Project Issues & COS Validation Guide

Demo project: `demo`

## Demo project brief
AI receptionist for Indian SMBs that:
- detects WhatsApp missed voice calls
- auto-replies with a greeting and qualification flow
- answers from the business playbook / SOPs / FAQs
- escalates unresolved issues to the owner via WhatsApp self-message
- produces an end-of-day tabled summary and PDF report
- runs 24/7 on a VPS

## Purpose of this file
This file is the layer-by-layer checklist for the Chief of Staff (COS) agent to validate the Council of Agents end to end and report back with both positive and negative issues.

## How the COS agent should run the demo check
1. Confirm the demo project exists as a real project record, not only as a chat idea.
2. Verify each layer in order.
3. Record what worked, what failed, and what is still ambiguous.
4. Do not skip a layer if the previous one looks healthy.
5. Return findings in two buckets:
   - Positive issues: things that are working well or better than expected
   - Negative issues: bugs, gaps, missing artifacts, broken handoffs, or unclear behavior

## Layer-by-layer checklist

### Layer 1 — Founder intake / COS conversation
Check:
- Does COS understand the demo brief correctly?
- Does it preserve the project name `demo`?
- Does it avoid turning a clear project request into a vague chat response?

Positive signals:
- COS classifies the request as a real project
- COS replies clearly and briefly
- COS remembers the project context

Negative signals:
- COS loses the project name
- COS treats the request as generic chat
- COS does not create a persistent record

### Layer 2 — Project creation and source of truth
Check:
- Is the project folder created?
- Is there a canonical project overview file?
- Is the project visible in the registry/UI?
- Is there exactly one obvious source of truth for the project lifecycle?

Positive signals:
- Project exists on disk
- Overview file is present
- Dashboard can see the project

Negative signals:
- Project exists in conversation only
- Project folder is missing
- UI and filesystem disagree

### Layer 3 — Manager routing
Check:
- Does COS delegate the project brief to the Manager?
- Does Manager receive the right context and constraints?
- Does Manager keep the work tied to the project record?

Positive signals:
- Manager receives a structured brief
- Manager understands scope and ownership

Negative signals:
- Manager receives incomplete context
- Routing is ambiguous
- The project is not attached to downstream actions

### Layer 4 — Parallel development agents
Check:
- Do Dev Agent 1 and Dev Agent 2 receive the same problem?
- Do they produce meaningfully different approaches?
- Are their outputs stored where judges can read them?

Positive signals:
- Two independent solutions exist
- The approaches differ in useful ways
- Each agent documents its tradeoffs

Negative signals:
- Both agents converge to the same answer with no diversity
- One agent’s output is missing
- Outputs are not written to the right location

### Layer 5 — Local judge
Check:
- Does the local judge compare both dev outputs?
- Does it explain why one approach wins?
- Is the decision artifact easy to find?

Positive signals:
- Clear winner or valid hybrid recommendation
- Decision includes rationale and criteria

Negative signals:
- Judge output is invisible downstream
- Decision file path is inconsistent
- No rationale is recorded

### Layer 6 — Verification agent
Check:
- Is the system building the right product?
- Does the verification report match the demo brief?
- Are gaps and mismatches called out explicitly?

Positive signals:
- Requirements are checked one by one
- Missing product logic is flagged early

Negative signals:
- Verification is superficial
- It rubber-stamps the work
- It fails to identify requirement drift

### Layer 7 — QA agent
Check:
- Does QA check edge cases and failure paths?
- Are tests or test ideas documented?
- Are blockers surfaced clearly?

Positive signals:
- QA finds meaningful edge cases
- Test coverage gaps are visible

Negative signals:
- QA is too shallow
- Missing tests are not treated seriously
- Risk is not clearly communicated

### Layer 8 — Operations / deployment
Check:
- Is the demo deployable on a VPS?
- Are runtime assumptions documented?
- Are monitoring and rollback concerns visible?

Positive signals:
- Deployment path is clear
- Runtime dependencies are known

Negative signals:
- No deployment plan
- Monitoring is absent
- Failures would be hard to detect

### Layer 9 — Global judge
Check:
- Does the final judge consume the right artifacts?
- Does it reconcile discrepancies across layers?
- Does it fail closed when evidence is missing?

Positive signals:
- Final consensus is consistent with earlier layers
- Cross-layer evidence is aligned

Negative signals:
- The final judgment misses earlier decisions
- Missing artifacts are treated as success
- The system claims completion too early

### Layer 10 — Dashboard / visibility
Check:
- Can a human see current project state at a glance?
- Can messages and recent activity be inspected?
- Can unread or blocked items be spotted quickly?

Positive signals:
- Project status is obvious
- Recent activity is visible
- The UI matches reality

Negative signals:
- UI is empty even when work exists
- Important messages are hidden
- Kanban is the only visible surface

### Layer 11 — Memory and learning loop
Check:
- Do the agents write useful memory or lessons?
- Are recurring patterns captured for future use?
- Does the system improve from the demo run?

Positive signals:
- Lessons are written after the run
- Repeated patterns are identified

Negative signals:
- Memory is only passive storage
- Lessons are not reused
- The same mistakes would repeat next time

## Current positive findings already known
- The council has the right architectural layers in place.
- The demo project exists in the filesystem.
- The architecture already supports project, message, and judgment separation.
- The CoS path is designed to be the human-facing entry point.
- The review process already identified the main failure modes clearly.

## Current negative findings already known
- State can fragment across chat, project folders, kanban, message bus, and dashboard.
- A project can be discussed without becoming a canonical record if the flow is not strict.
- Message visibility can look broken if the UI does not read the same log source as the bus.
- Judge artifacts can get lost if file paths are not standardized.
- Memory exists, but may not yet be consistently used as active context.
- The dashboard can hide the most important project signals if it defaults to the wrong surface.

## COS reporting format requested
When the COS agent finishes the demo check, it should reply with:
- Project status
- What passed
- What failed
- What is ambiguous
- What needs immediate action
- What is a positive surprise
- What is the highest-risk negative issue

## Success criteria
The demo is successful only if all of these are true:
- the project exists as a real record
- the Manager receives the demo brief
- the downstream layers can see the same project context
- the dashboard can show the project and current status
- the final report includes both positive and negative issues
- missing evidence is reported as a blocker, not hidden
