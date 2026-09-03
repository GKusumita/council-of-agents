Council of Agents Spec v1

    1. Purpose

    Build a reliable founder-facing agent system that supports:
    - daily founder operations
    - project creation and tracking
    - task sync
    - inter-agent coordination
    - project and message visibility
    - client-facing readiness

    The system must feel like a real operating layer, not just a chat wrapper.

    2. Scope

    In scope:
    - founder request intake through CoS
    - project creation and lifecycle tracking
    - message-based coordination between agents
    - kanban/task synchronization
    - dashboard visibility
    - memory-aware reasoning for key agents
    - judge/verification/QA gates
    - cost-aware model routing

    Out of scope for this version:
    - fully autonomous client communication
    - replacing all manual oversight
    - redesigning the entire codebase
    - advanced analytics beyond operational visibility

    3. Core architecture

    The system uses separate canonical stores by domain.

    3.1 Canonical ownership
    - ProjectManager
      Owns:
      - project records
      - project folders
      - project overview files
      - project lifecycle state

    - MessageBus
      Owns:
      - agent-to-agent messages
      - message log
      - coordination visibility

    - Scribe
      Owns:
      - task synchronization
      - kanban alignment
      - task movement and task creation

    3.2 Read model
    - Dashboard reads from the canonical stores
    - Dashboard must not become a hidden source of truth
    - No duplicate state should be treated as authoritative

    4. Communication model

    Use a hybrid routing pattern.

    4.1 Routing rules
    - Direct calls are allowed for simple execution
    - MessageBus is used for coordination, visibility, and multi-agent workflows
    - Every meaningful inter-agent exchange must be recorded in MessageBus
    - Complex workflows should prefer MessageBus-mediated coordination

    4.2 Principle
    - Direct execution may happen
    - Visibility must not be lost
    - Coordination and auditability always win over convenience when the task is complex

    5. Lifecycle model

    Project lifecycle is exact and mandatory.

    States:
    created
    → briefed
    → development
    → verification
    → qa
    → operations
    → review
    → done

    5.1 Lifecycle rules
    - Each project must exist in one of these states
    - State transitions must be explicit
    - Each transition must update the project record
    - Agents may not invent custom lifecycle states
    - Lifecycle state is part of the canonical project record

    6. Artifact requirements

    Structured artifacts are mandatory for all agents.

    6.1 General rule
    If an action matters, it must be written to the correct canonical location.

    6.2 Required artifact behavior
    - No silent success
    - No untracked output
    - No “it only happened in chat”
    - Every important result must be persisted
    - Writes must go to the owning domain store

    6.3 Minimum artifact expectations
    - Project actions → ProjectManager artifacts
    - Message actions → MessageBus log
    - Task actions → Scribe / kanban artifacts
    - Review actions → judge artifacts
    - QA and verification → structured reports

    7. Memory policy

    Memory is active for reasoning agents.

    7.1 Agents that must load recent memory and project context
    - CoS
    - Manager
    - Judges
    - Verification
    - QA

    7.2 Memory inputs
    - recent founder preferences
    - latest project overview
    - recent decisions
    - relevant constraints

    7.3 Memory outputs
    - decisions made
    - key project context
    - durable constraints
    - important lessons

    7.4 Principle
    Memory is not just storage. It must influence reasoning.

    8. Dashboard requirements

    The dashboard must reflect the founder’s mental model.

    8.1 Default hierarchy
    1. Projects
    2. Messages
    3. Kanban drill-down

    8.2 Home view must show
    - active projects
    - project name
    - client
    - phase
    - status
    - recent messages
    - blocked items
    - outstanding decisions

    8.3 UI principle
    - Projects are the primary object
    - Kanban is a drill-down
    - Messages are visible, not buried

    9. Judge system

    Local and global judges remain separate.

    9.1 Local judge
    - produces a local decision artifact
    - compares implementation options for the current stage
    - records rationale and criteria

    9.2 Global judge
    - performs final review independently
    - reads the correct local artifacts
    - does not rely on a shared decision registry
    - fails closed if expected artifacts are missing

    9.3 Judge requirements
    - structured output
    - explicit rationale
    - clear file/path contract
    - auditability

    10. Verification and QA

    Verification and QA are mandatory quality gates.

    10.1 Verification agent
    - checks whether requirements are met
    - records pass/fail coverage
    - logs gaps and blockers
    - writes a structured verification report

    10.2 QA agent
    - checks edge cases
    - assesses testability
    - identifies regressions and risk
    - can block progression if coverage is insufficient

    11. Failure policy

    The system must fail closed for critical operations.

    11.1 Examples of critical failures
    - project creation fails
    - message log write fails
    - required judge artifact missing
    - task sync fails
    - lifecycle transition cannot be completed

    11.2 Required behavior
    - block progression
    - surface the error clearly
    - do not pretend success
    - manual override only if explicitly supported

    12. Model policy

    Budget constraint:
    - $20/month

    12.1 Routing goal
    - reduce cost now
    - preserve quality for high-leverage reasoning
    - use cheaper models for procedural or low-risk work
    - reserve stronger models for orchestration, judgment, and complex reasoning

    12.2 Principle
    Model selection is a cost/performance decision, not a status symbol.

    13. Component responsibilities

    13.1 Chief of Staff
    Responsibilities:
    - parse founder intent
    - route calendar/task/project/delegation requests
    - create real project records before delegation
    - write conversation context to memory
    - maintain founder-facing clarity

    13.2 Manager
    Responsibilities:
    - coordinate execution work
    - break down project briefs
    - manage downstream agent activity
    - enforce project context clarity
    - keep task execution aligned with the project

    13.3 Dev agents
    Responsibilities:
    - produce implementation options or code directions
    - provide distinct technical perspectives
    - keep output structured for comparison

    13.4 Scribe
    Responsibilities:
    - synchronize tasks
    - update kanban
    - keep task state aligned with project state
    - surface synchronization failures clearly

    13.5 Judges
    Responsibilities:
    - compare options
    - select best approach for the current stage
    - write structured review artifacts
    - prevent weak work from progressing

    13.6 Verification
    Responsibilities:
    - confirm requirements are satisfied
    - record coverage and gaps
    - block incomplete work

    13.7 QA
    Responsibilities:
    - identify edge cases and regressions
    - assess test depth
    - block weak releases

    13.8 Operations
    Responsibilities:
    - deployment and runtime support
    - monitoring and release readiness
    - operational lessons and rollback concerns

    14. Acceptance criteria

    The system is production-ready when all of the following are true:

    - project creation always creates a real project record
    - MessageBus always records agent-to-agent communication
    - Scribe keeps kanban/task state synchronized
    - dashboard shows projects first
    - lifecycle follows the exact state sequence
    - memory is loaded for reasoning agents
    - judges write structured artifacts
    - verification and QA can block progression
    - required writes fail closed
    - direct execution and MessageBus coexist cleanly

    15. Production readiness definition

    This version is production-ready if it can support:
    - founder daily use
    - client-facing workflows
    - reliable project creation
    - visible message tracking
    - strict lifecycle state
    - structured output from agents
    - dependable review and quality gates

    16. Implementation flexibility

    This is a medium-strict spec.

    Fixed:
    - domain ownership
    - lifecycle
    - artifact discipline
    - visibility rules
    - failure policy
    - dashboard priority

    Flexible:
    - exact model slugs
    - internal routing heuristics
    - minor implementation details
    - naming conventions inside each domain, as long as ownership stays correct

    17. Final principle

    The system should behave like one coherent operating system for the founder:
    - projects always exist when discussed
    - messages are always visible
    - tasks stay synchronized
    - reviews are auditable
    - lifecycle is explicit
    - failures are obvious
    - cost stays controlled
