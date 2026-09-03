# Council of Agents — Full System Architecture
# Version 1.1 | June 2026

---

## 1. SYSTEM OVERVIEW

A local, AI-powered executive council that acts as a virtual company
for a solo founder building and selling agentic AI micro-SaaS products.

The council operates on a hierarchical pipeline with multiple judgment
layers, self-reflection loops, and skill learning — all running on
the founder's local Windows 11 machine via WSL2.

---

## 2. FOUNDER DECISIONS (Locked)

| Decision | Choice |
|----------|--------|
| Dev Agents | 2 (expandable later) |
| Operating System | Windows 11 + WSL2 |
| Interface | CLI primary + Web dashboard for kanban/visuals |
| Product Language | Python |
| Budget | $20/month (OpenRouter API) |
| Client Interaction | Founder only — council has no client access |
| Calendar | Google Calendar |
| Version Control | Git |

---

## 3. ORGANIZATIONAL STRUCTURE

### Level 0 — FOUNDER (You)
- Vision, direction, client communication
- Final review before deployment
- Interacts with Chief of Staff via natural language
- Does NOT interact with clients directly on technical matters

### Level 1 — CHIEF OF STAFF (COS)
- Calendar management (Google Calendar API)
- Task management (Kanban board: To Do → In Progress → Done)
- Daily priority routing — decides which agent handles what
- Natural language interface for the Founder
- Proactive scheduling (prevents clashes, suggests optimal times)
- Morning briefing generation

### Level 2 — MANAGER (Reasoning Model)
- Central orchestrator — all inter-agent communication flows through Manager
- Dispute resolution between agents
- WHY-based reasoning: when agents disagree, Manager discusses the
  reasoning behind each opinion and drives consensus
- Assigns tasks to agents based on skills and availability
- Runs standup meetings (post-discussion sync)

### Level 3 — DEVELOPMENT TEAM

#### 3a. Dev Agent 1, Dev Agent 2 (Coding Models)
- Each receives the same problem
- Works INDEPENDENTLY on their own solution
- Works in their own Git branch
- Produces: working code + approach documentation

#### 3b. Local Judge (Reasoning Model)
- Compares both solutions
- Evaluates: correctness, efficiency, maintainability, scalability
- Picks the best approach (or merges best parts of both)
- If agents disagree on approach → escalates to Manager

### Level 4 — VERIFICATION AGENT
- "Are we building the RIGHT product?"
- Validates against client requirements
- Checks alignment with project goals
- Produces: verification report

### Level 5 — QA AGENT
- "Is the product built RIGHT?"
- Runs tests, checks edge cases, security review
- Produces: test report, bug list

### Level 6 — OPERATIONS / DEVOPS AGENT
- Manages infrastructure, deployments, monitoring
- Handles staging environment for preview
- Manages production deployment (after Founder approval)
- Produces: deployment logs, monitoring reports

### Level 7 — GLOBAL JUDGE
- Final consensus layer — ensures ALL agents are aligned
- Reviews the ENTIRE product holistically
- Checks cross-agent consistency
- If disagreement → Manager resolves with reasoning discussion
- Final pass → goes to Founder for review

### Level 8 — SCRIBE (Secretary)
- Records all decisions, discussions, and phase transitions
- Maintains the project memory folder structure
- Generates standup summaries
- [ADDRESS] master project file
- Ensures self-reflection logs are written after each phase

---

## 4. JUDGMENT LAYERS

### LOCAL JUDGMENT (Development Team Level)
```
Dev Agent 1 → Solution A ──┐
                            ├→ Local Judge → Best Solution
Dev Agent 2 → Solution B ──┘         │
                            (if dispute) → Manager resolves
```

Process:
1. Both dev agents receive the same problem brief
2. Each works independently in their own branch
3. Solutions are compared by Local Judge
4. Best solution is selected (or hybrid created)
5. If no clear winner → Manager facilitates discussion

### GLOBAL JUDGMENT (Final Consensus)
```
Development Output ──┐
Verification Report ──┤→ Global Judge → APPROVED or REJECTED
QA Report            ──┤         │
Operations Status    ──┘    (if rejected) → Manager resolves
                          (if approved) → Founder review
```

Process:
1. All phase outputs are collected
2. Global Judge reviews everything holistically
3. Checks for cross-agent consistency
4. If all agree → passes to Founder
5. If disagreement → Manager runs reasoning discussion until consensus

### DISPUTE RESOLUTION PROTOCOL
```
Agent A says X, Agent B says Y
         │
         ▼
    Manager Agent
    - Asks Agent A: "Why do you believe X?"
    - Asks Agent B: "Why do you believe Y?"
    - Analyzes reasoning from both sides
    - Identifies root of disagreement
    - Proposes resolution
    - If agents accept → consensus reached
    - If still stuck → Manager makes final call with documented reasoning
```

---

## 5. SELF-REFLECTION PHASES

After each phase, the Scribe records lessons learned and the relevant
agents update their understanding.

### Phase A — Post Team Discussion (Standup)
- When: After Manager assigns tasks from dev discussion
- What: Each agent states what they will do, how, and estimated effort
- Output: Standup log in memory/standup/
- Agents become aware of each other's responsibilities

### Phase B — Post Verification
- When: After Verification Agent completes validation
- What: Did we build the right thing? Any requirement gaps?
- Output: Verification lessons in memory/verification/
- Feeds into: Next dev cycle, approach selection criteria

### Phase C — Post QA
- When: After QA Agent completes testing
- What: What bugs were found? What patterns? What was missed?
- Output: QA lessons in memory/qa/
- Feeds into: Dev agent coding practices, QA test coverage

### Phase D — Post Deployment
- When: After Operations deploys to staging
- What: Deployment issues? Performance? Unexpected behavior?
- Output: Deployment lessons in memory/operations/
- Feeds into: Operations procedures, monitoring thresholds

### Skill Learning Loop
- Repeated tasks across projects → system identifies patterns
- Scribe flags recurring workflows
- Manager approves new automated skill
- Skill is added to the skill library for all agents
- Example: "QA report format" becomes a reusable skill after 2-3 uses

---

## 6. MEMORY / LOG STRUCTURE

```
~/council-of-agents/
├── config/
│   ├── agents.yaml          # Agent definitions, models, roles
│   ├── skills.yaml          # Learned skills and workflows
│   └── settings.yaml        # System settings, API keys
│
├── projects/
│   └── master/
│       ├── clients/
│       [ADDRESS]   └── {client-name}/
│       │       ├── client-info.yaml
│       │       ├── contracts/
│       │       └── communications/
│       └── {project-name}/
│           ├── project-overview.yaml
│           ├── requirements.md
│           ├── timeline.yaml
│           ├── memory/
│           │   ├── development/
│           [ADDRESS]   ├── approaches/       # Dev agent solutions
│           [ADDRESS]   ├── decisions/         # Local judge decisions
│           [ADDRESS]   ├── standups/          # Phase A logs
│           [ADDRESS]   └── disputes/          # Manager resolutions
│           [ADDRESS]   ├── verification/
│           [ADDRESS]   ├── reports/           # Verification reports
│           [ADDRESS]   └── lessons/           # Phase B lessons
│           [address]   ├── qa/
│           [ADDRESS]   ├── test-reports/      # QA test results
│           [ADDRESS]   ├── bugs/              # Bug reports
│           [address]   └── lessons/           # Phase C lessons
│           [ADDRESS]   ├── operations/
│           [ADDRESS]   ├── deployments/       # Deployment logs
│           [ADDRESS]   ├── monitoring/        # Monitoring data
│           [address]   └── lessons/           # Phase D lessons
│           [ADDRESS]   └── global/
│           │       ├── judge-reports/     # Global judge decisions
│           │       └── consensus-log/     # Final consensus records
│           └── skills/
│               └── {project-specific skills}
│
├── skills/
│   ├── templates/            # Reusable templates (reports, etc.)
│   ├── workflows/            # Learned automated workflows
│   └── library/              # Master skill library
│
├── agents/
│   ├── cos/                  # Chief of Staff agent files
│   ├── manager/              # Manager agent files
│   ├── dev-1/                 # Dev Agent 1 files
│   ├── dev-2/                 # Dev Agent 2 files
│   ├── local-judge/          # Local Judge files
│   ├── verification/         # Verification Agent files
│   ├── qa/                   # QA Agent files
│   ├── operations/           # Operations Agent files
│   ├── global-judge/         # Global Judge files
│   └── scribe/               # Scribe agent files
│
├── [ADDRESS]   └── {project-name}/       # Active working directory
│       ├── src/              # Source code
│       ├── tests/            # Test files
│       ├── docs/             # Documentation
│       └── staging/          # Staging environment
│
├── dashboard/                # Web dashboard (kanban, visual reports)
│   ├── app.py                # Flask/FastAPI backend
│   ├── templates/            # HTML templates
│   ├── static/               # CSS, JS
│   └── data/                 # Dashboard data (read from projects/)
│
└── logs/
    ├── agent-conversations/   # Full agent chat logs
    ├── phase-transitions/    # Phase change records
    └── system/               # System-level logs
```

---

## 7. AGENT COMMUNICATION PROTOCOL

### Orchestrator Pattern (Manager as Hub)

All inter-agent communication flows through the Manager agent.
Agents do NOT talk to each other directly.

```
Agent X wants to send message to Agent Y:
  1. Agent X writes message to Manager
  2. Manager reads, processes, routes to Agent Y
  3. Agent Y responds to Manager
  4. Manager routes response back to Agent X
```

### Message Format (JSON)

```json
{
  "from": "dev-agent-1",
  "to": "manager",
  "type": "solution-submission",
  "phase": "development",
  "timestamp": "2026-06-11T10:30:00Z",
  "content": {
    "approach": "microservice-architecture",
    "summary": "Using FastAPI with Redis queue for agent routing",
    "branch": "dev-1-microservice",
    "confidence": 0.85
  },
  "requires_action": true
}
```

### Message Types

| Type | Description |
|------|-------------|
| task-assignment | Manager assigns task to agent |
| solution-submission | Dev agent submits solution |
| dispute | Agent raises disagreement |
| resolution | Manager resolves dispute |
| verification-request | Dev output sent for verification |
| qa-request | Verified output sent for QA |
| approval | Global judge approves |
| rejection | Global judge rejects with reason |
| standup-update | Post-discussion task awareness |
| skill-suggestion | Scribe suggests new skill |
| phase-complete | Agent signals phase done |

### Shared Artifacts (Files)

While communication goes through Manager, actual WORK PRODUCTS
are stored as files in the workspace:

- Code → workspace/{project}/src/
- Reports → projects/master/{project}/memory/{phase}/
- Decisions → projects/master/{project}/memory/{phase}/decisions/
- Logs → logs/

---

## 8. AGENT CONFIGURATION

### Model Assignment Strategy

With a $20/month budget, we use cost-effective models and only
upgrade where reasoning genuinely matters.

```
Agent              | Model                   | Est. Monthly Cost
-------------------|-------------------------|------------------
Chief of Staff     | Claude Sonnet 4 (fast)  | ~$0.20
Manager            | Claude Sonnet 4 (reason)| ~$0.40
Dev Agent 1        | Claude Sonnet 4         | ~$0.30
Dev Agent 2        | GPT-4o (different视角)  | ~$0.30
Local Judge        | Claude Sonnet 4         | ~$0.20
Verification       | GPT-4o                  | ~$0.15
QA                 | Claude Sonnet 4         | ~$0.20
Operations         | Claude Sonnet 4 (fast)  | ~$0.10
Global Judge       | Claude Sonnet 4 (reason)| ~$0.10
Scribe             | Claude Sonnet 4 (fast)  | ~$0.10
-------------------|-------------------------|------------------
TOTAL              |                         | ~$2.05
```

Budget headroom: ~$18/month for longer conversations, complex
tasks, and occasional model upgrades on specific agents.

Key principle: Same model can serve different roles through
different system prompts. Only differentiate where the task
genuinely requires different capabilities.

Using TWO different models for Dev Agents (Sonnet + GPT-4o)
gives you genuinely different perspectives — this is where
diversity of thought matters most.

### Agent Prompt Structure

Each agent has:
1. **System Prompt** — Role definition, rules, personality
2. **Context Injection** — Project state, relevant memory, current task
3. **Output Format** — Structured response format (JSON/markdown)
4. **Constraints** — What the agent CAN and CANNOT do

---

## 9. WORKFLOW — END TO END

### Step 1: Founder → Chief of Staff
```
Founder: "I need to build a new agent for Client X.
         They need a customer support bot for their e-commerce store.
         Deadline is 2 weeks."

COS: Checks calendar, confirms no clashes, creates project,
     generates initial brief, routes to Manager.
```

### Step 2: Manager → Development Team
```
Manager: Reads brief, creates task brief for dev team.
         Sends same problem to Dev Agent 1 and Dev Agent 2 simultaneously.
```

### Step 3: Parallel Development
```
Dev Agent 1: Works on approach A (branch: dev-1-approach)
Dev Agent 2: Works on approach B (branch: dev-2-approach)
```

### Step 4: Local Judgment
```
Local Judge: Compares both approaches.
             Evaluates on: correctness, efficiency, maintainability.
             Selects best approach (or hybrid).
             If dispute → Manager resolves with reasoning.
```

### Step 5: Standup (Phase A Self-Reflection)
```
Manager runs standup:
  - Each agent states their task
  - Dependencies identified
  - Timeline confirmed
  - Scribe records everything
```

### Step 6: Verification
```
Verification Agent: "Are we building the RIGHT product?"
  - Validates against client requirements
  - Checks alignment with project goals
  - Produces verification report
  - If fails → back to development with feedback
```

### Step 7: QA
```
QA Agent: "Is the product built RIGHT?"
  - Runs tests, edge cases, security review
  - Produces test report + bug list
  - If bugs found → back to development for fixes
```

### Step 8: Global Judgment
```
Global Judge: Reviews EVERYTHING holistically.
  - All agents must agree
  - Cross-agent consistency check
  - If disagreement → Manager resolves
  - If approved → goes to Founder
```

### Step 9: Founder Review + Preview
```
Founder reviews the complete output.
Operations deploys to staging for preview.
Founder tests in staging.
If satisfied → Operations deploys to production.
```

### Step 10: Post-Deployment (Phase D Self-Reflection)
```
Operations: Monitors production, logs performance.
Scribe: Records deployment lessons.
All agents: Update their understanding from self-reflection logs.
```

---

## 10. CHIEF OF STAFF — DETAILED DESIGN

This is the agent you'll interact with most. It's your gateway to
the entire council.

### Capabilities
- Google Calendar integration (read, create, update, delete events)
- Kanban board management (To Do → In Progress → Done)
- Natural language understanding for task routing
- Daily briefing generation
- Proactive scheduling (finds optimal time slots)
- Conflict detection and resolution suggestions

### Interaction Examples

```
You: "Schedule a meeting with the dev team tomorrow afternoon"
COS: "I found 2-4 PM open. Should I block it?"
     [Creates calendar event, notifies Manager]

You: "What's on my plate today?"
COS: "Morning briefing:
     - 9 AM: Review QA report for Project Alpha
     - 11 AM: Dev team standup (auto-scheduled)
     - 2 PM: Client call (confirmed)
     - 4 PM: Review staging deployment
     Shall I adjust anything?"

You: "I need to push the deadline for Project Beta"
COS: "Moving deadline from June 15 to June 20.
     This frees up June 14-15 but clashes with your
     'Project Gamma planning' on June 18. Want me to
     reschedule that too?"
```

### Kanban Board Structure
```
TO DO          [ADDRESS] IN PROGRESS    │ DONE
───────────────│────────────────│──────────────
[Task 1]       │ [Task 3]       │ [Task 5]
[Task 2]       │ [Task 4]       │ [Task 6]
```

COS manages this board based on:
- Manager's task assignments
- Phase completions
- Your manual updates

---

## 11. SKILL LEARNING SYSTEM

### How It Works

1. **Detection**: Scribe notices repeated task patterns across phases
   or projects (e.g., "QA report always follows the same structure")

2. **Proposal**: Scribe proposes a new skill to Manager:
   ```
   Scribe: "I've noticed QA reports follow the same format
            in 3 consecutive projects. Should I create a
            reusable QA report template skill?"
   ```

3. **Approval**: Manager reviews, approves/modifies, adds to skill library

4. **Integration**: All relevant agents receive the skill in their
   context injection for future tasks

5. **Evolution**: Skills are refined over time based on
   self-reflection lessons

### Skill Library Structure
```
skills/
├── templates/
│   ├── qa-report.md
│   ├── deployment-checklist.md
│   ├── standup-summary.md
│   └── verification-report.md
├── workflows/
│   ├── bug-fix-workflow.yaml
│   ├── feature-dev-workflow.yaml
│   └── client-onboarding-workflow.yaml
└── library/
    └── skill-index.yaml    # Master index of all skills
```

---

## 12. TECHNOLOGY STACK

| Component           | Technology            | Reason
|---------------------|-----------------------|----------------------------------
Orchestration        | Python 3.9+           | You know it, great for orchestration
AI Models           | OpenRouter API        | Multi-model, cost-effective, $20 budget
Calendar            | Google Calendar API   | Your existing calendar
Version Control      | Git                   | Industry standard, solo-friendly
Agent Communication  | JSON messages         | Simple, debuggable
                     | + file system         | Persistent, auditable
Process Management  | Python subprocess     | Simple, local, no Docker needed
Web Dashboard       | Flask or FastAPI      | Lightweight, Python-native
                     | + HTML/CSS/JS         | Kanban board, visual reports
Kanban Board        | Web dashboard         | Visual, interactive
Staging Environment | Local Python server   | Preview before production
Monitoring          | Python scripts        | Custom, lightweight
OS Environment       | WSL2 on Windows 11    | Linux compatibility, native feel

---

## 13. WEB DASHBOARD DESIGN

Since you want CLI for most things but web for visuals:

### Dashboard Pages

1. **Kanban Board** — visual task management
   - Columns: To Do → In Progress → Review → Done
   - Cards show: task name, assigned agent, phase, priority
   - Drag-and-drop to change status

2. **Project Overview** — current project status
   - Phase indicator (Development → Verification → QA → Operations)
   - Agent status (who's working on what)
   - Timeline / deadline tracker

3. **Agent Activity Log** — real-time feed of agent actions
   - Timestamped entries
   - Color-coded by agent role
   - Filterable by phase

4. **Calendar View** — your Google Calendar integrated
   - Shows appointments, standups, deadlines
   - Conflict highlights

5. **Skills Library** — view and manage learned skills

### Tech Stack for Dashboard
```
Backend:  FastAPI (Python, async, modern)
Frontend: HTML + CSS + vanilla JS (keep it simple)
          OR htmx (no heavy JS framework needed)
Data:     Reads directly from the filesystem
          (no database needed — files ARE the database)
```

---

## 14. SECURITY & PRIVACY

- ALL data stays on your local machine
- API calls to OpenRouter are encrypted (HTTPS)
- No client data is sent to third parties
- Git repos are local (push to private remote for backup only)
- API keys stored in config/settings.yaml (gitignored)
- Agent conversations are logged locally only
- Dashboard runs on localhost only (not exposed to internet)

---

## 15. BUILD ORDER (Top-Down)

### Phase 1: Foundation (Week 1) — COMPLETE
  - [x] Set up WSL2 on Windows 11
  - [x] Create project folder structure
  - [x] Configuration system (agents.yaml, settings.yaml, skills.yaml)
  - [x] Basic agent communication (JSON message system via MessageBus)
  - [x] Git repository initialization
  - [x] OpenRouter API setup and test call
  - [x] Agent runner system (spawn agents with prompts)
  - [x] Project manager (create projects, track phases, record decisions)

### Phase 2: Chief of Staff (Week 2) — COMPLETE
  - [x] Google Calendar API integration (calendar_service.py)
  - [x] Kanban board logic (file-based, kanban.py)
  - [x] Natural language interface (intent parsing in chief_of_staff.py)
  - [x] Daily briefing generation
  - [x] Proactive scheduling logic (conflict detection, free slots)
  - [x] Interactive CLI chat mode (main.py interactive_chat)
  - [x] Task routing to Manager via message bus

### Phase 3: Manager Agent (Week 3) — COMPLETE
  - [x] Orchestrator pattern implementation (manager.py)
  - [x] Task assignment system (route_from_cos, route_to_agent)
  - [x] Dispute resolution with WHY-based reasoning (resolve_dispute)
  - [x] Standup meeting runner (run_standup)
  - [x] Phase management (advance_phase, phase tracking)
  - [x] Inbox processing (check_inbox, _process_message)

### Phase 4: Development Pipeline (Week 4) — COMPLETE
  - [x] Dev Agent 1 (Sonnet) and Dev Agent 2 (GPT-4o)
  - [x] Parallel work support (run_parallel_agents in agent_runner)
  - [x] Local Judge comparison logic (local_judge.py)
  - [x] Solution selection and merging
  - [x] Git branch management per agent

### Phase 5: Verification + QA (Week 5) — COMPLETE
  - [x] Verification Agent (verification_agent.py)
  - [x] QA Agent (qa_agent.py)
  - [x] Report generation (structured output)
  - [x] Bug tracking system (via project_manager)

### Phase 6: Global Judge + Operations (Week 6) — COMPLETE
  - [x] Global consensus layer (global_judge.py)
  - [x] Staging deployment (operations_agent.py)
  - [x] Production deployment (with Founder approval gate)
  - [x] Monitoring basics

### Phase 7: Scribe + Self-Reflection (Week 7) — COMPLETE
  - [x] Scribe agent (scribe.py) — logging, memory management
  - [x] Self-reflection phase triggers (write_reflection_log)
  - [x] Skill learning loop (detect_skill_patterns)
  - [x] Master project file management
  - [x] Project report generation

### Phase 8: Web Dashboard (Week 8) — COMPLETE
  - [x] FastAPI backend (dashboard/app.py)
  - [x] Kanban board view (interactive, drag-style)
  - [x] Project overview page
  - [x] Agent activity log
  - [x] System status overview
  - [x] REST API endpoints for all data
  - [x] Auto-refresh every 30 seconds

### Integration Testing — COMPLETE
  - [x] 35/35 end-to-end tests passing (test_e2e.py)
  - [x] Kanban board: add, move, search, delete tasks
  - [x] Message bus: send, receive, broadcast
  - [x] Chief of Staff: intent parsing (7 intents), action handling
  - [x] Project Manager: create, update, decisions, lessons

---

## 16. OPEN QUESTIONS / FUTURE ENHANCEMENTS

- [ ] Do you want email integration (client communication logging)? -- no
- [ ] Do you want the system to generate invoices/reports for clients? -- yes(i will review it before sending them to clients)
- [ ] Should the Operations agent handle client-facing deployment (sending the product to the client)? -- yes. we will discuss it today.
- [ ] Do you want a mobile-friendly version of the dashboard? -- yes and it should run 24/7 on vps
- [ ] Future: add more dev agents beyond 2? -- depending on the problem complexity
- [ ] Future: multi-client parallel processing? -- maybe

---

*This is a living document. It will be updated as the system is built
and lessons are learned from real usage.*
