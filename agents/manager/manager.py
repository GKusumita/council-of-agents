"""
Council of Agents — Manager Agent
Central orchestrator. All inter-agent communication flows through Manager.
Handles: task routing, dispute resolution (WHY-based reasoning),
standup meetings, phase tracking.
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

# Add core to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.message_bus import MessageBus, Message
from core.agent_runner import AgentRunner
from core.project_manager import ProjectManager
from core.agent_memory_mixin import AgentMemoryMixin


class Manager(AgentMemoryMixin):
    """
    Manager agent — the central orchestrator of the Council of Agents.

    Responsibilities:
    1. Receive task assignments from Chief of Staff
    2. Create structured task briefs for agents
    3. Route messages between agents (agents never talk directly)
    4. Run standup meetings after development discussions
    5. Resolve disputes using WHY-based reasoning
    6. Track project phases and ensure phase transitions
    """

    def __init__(self, base_dir, config_dir, scribe=None):
        self.base_dir = Path(base_dir).resolve()
        self.config_dir = Path(config_dir).resolve()
        self.scribe = scribe  # Scribe agent for kanban tracking

        # Initialize subsystems
        self.message_bus = MessageBus(str(self.base_dir))
        self.agent_runner = None
        try:
            self.agent_runner = AgentRunner(str(self.config_dir))
        except Exception:
            pass
        self.project_manager = ProjectManager(str(self.base_dir))
        AgentMemoryMixin.init(self, str(self.base_dir), "manager")

        # Register self in message bus
        self.message_bus.register_agent("manager")

        # Track active conversations
        self.active_tasks = {}  # project_name -> task info

    # ── TASK BRIEF CREATION ─────────────────────────────────────

    def create_task_brief(self, project_name, founder_request, requirements=None):
        """
        Convert a founder request into a structured task brief for agents.

        Returns a dict with the brief and metadata.
        """
        project = self.project_manager.get_project(project_name)
        if not project:
            return {"error": f"Project '{project_name}' not found"}

        # Build context for the LLM to generate a brief
        context = {
            "project": project_name,
            "client": project.get("client", "Unknown"),
            "founder_request": founder_request,
            "requirements": requirements or project.get("requirements", ""),
            "current_phase": project.get("phase", "none"),
            "deadline": project.get("deadline", "Not set"),
        }

        # Use LLM to generate a structured brief if API available
        if self.agent_runner.client:
            brief_text = self.agent_runner.run_agent(
                "manager",
                self._build_brief_prompt(context),
                context=context
            )
        else:
            # Fallback: create a basic brief without LLM
            brief_text = self._create_basic_brief(context)

        brief = {
            "project": project_name,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "founder_request": founder_request,
            "requirements": requirements or project.get("requirements", ""),
            "brief_text": brief_text,
            "context": context,
        }

        # Store the brief
        brief_path = (
            self.base_dir / "projects" / "master" / project_name
            / "memory" / "development" / "approaches" / "task-brief.json"
        )
        brief_path.parent.mkdir(parents=True, exist_ok=True)
        with open(brief_path, "w") as f:
            json.dump(brief, f, indent=2)

        self.save_interaction(
            "assistant",
            json.dumps(brief, ensure_ascii=False),
            intent="task_brief",
            summary=f"Created task brief for {project_name}",
        )

        return brief

    def _build_brief_prompt(self, context):
        """Build the prompt for LLM-generated task brief."""
        return (
            "You are the Manager. Create a clear, actionable task brief "
            "for the development team based on this information:\n\n"
            f"Project: {context['project']}\n"
            f"Client: {context['client']}\n"
            f"Founder's Request: {context['founder_request']}\n"
            f"Requirements: {context['requirements']}\n"
            f"Deadline: {context['deadline']}\n\n"
            "The brief should include:\n"
            "1. Problem statement (what needs to be built)\n"
            "2. Constraints (tech stack, deadline, budget)\n"
            "3. Acceptance criteria (what 'done' looks like)\n"
            "4. Key considerations (edge cases, risks)\n\n"
            "Write the brief in clear, professional language."
        )

    def _create_basic_brief(self, context):
        """Create a basic brief without LLM (fallback)."""
        return (
            f"TASK BRIEF: {context['project']}\n"
            f"{'=' * 50}\n\n"
            f"Problem:\n{context['founder_request']}\n\n"
            f"Requirements:\n{context['requirements']}\n\n"
            f"Constraints:\n"
            f"- Language: Python\n"
            f"- Deadline: {context['deadline']}\n"
            f"- Budget: $20/month API\n\n"
            f"Acceptance Criteria:\n"
            f"- Working code in workspace/{context['project']}/src/\n"
            f"- Tests in workspace/{context['project']}/tests/\n"
            f"- Documentation in workspace/{context['project']}/docs/\n"
        )

    # ── AGENT ROUTING ───────────────────────────────────────────

    def route_to_agent(self, from_agent, to_agent, task_brief, context=None):
        """
        Route a task from one agent to another through the Manager.
        The Manager reads the message, processes it, and forwards.
        """
        # Build the routed message
        routed_content = {
            "original_from": from_agent,
            "routed_by": "manager",
            "task_brief": task_brief,
            "context": context or {},
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

        # Send through message bus
        self.message_bus.send(
            from_agent="manager",
            to_agent=to_agent,
            msg_type="task-assignment",
            phase=context.get("phase", "general") if context else "general",
            content=routed_content,
            requires_action=True,
        )

        return {"status": "routed", "to": to_agent, "from": from_agent}

    def route_from_cos(self, founder_message, project_name=None):
        """
        Route a task from Chief of Staff (on behalf of Founder) to the
        appropriate agents. This is the main entry point for work tasks.
        """
        # Determine which agents should receive this
        target_agents = self._determine_target_agents(founder_message, project_name)

        if not target_agents:
            return {
                "status": "error",
                "message": "Could not determine which agents should handle this task.",
            }

        # Create task brief
        brief = self.create_task_brief(
            project_name or "general",
            founder_message,
        )

        if "error" in brief:
            return brief

        # Route to each target agent
        routed = []
        for agent_id in target_agents:
            result = self.route_to_agent(
                from_agent="chief-of-staff",
                to_agent=agent_id,
                task_brief=brief,
                context={"project": project_name, "phase": "development"},
            )
            routed.append(result)

        # Create kanban tasks via Scribe so Founder can track progress
        kanban_tasks = []
        if self.scribe:
            try:
                kanban_tasks = self.scribe.sync_project_tasks(
                    project_name=project_name or "general",
                    agents=target_agents,
                    phase="development",
                )
            except Exception:
                pass  # Kanban tracking is best-effort

        return {
            "status": "success",
            "message": f"Task routed to {len(routed)} agent(s): {', '.join(target_agents)}",
            "brief": brief,
            "routed": routed,
            "kanban_tasks": kanban_tasks,
        }

    def _determine_target_agents(self, message, project_name=None):
        """
        Determine which agents should handle a task based on the message.
        Uses keyword matching + context.
        """
        msg_lower = message.lower()
        targets = []

        # Development tasks
        if any(kw in msg_lower for kw in [
            "build", "develop", "code", "implement", "create", "feature",
            "fix", "bug", "api", "database", "frontend", "backend",
        ]):
            targets.extend(["dev-agent-1", "dev-agent-2"])

        # Verification tasks
        if any(kw in msg_lower for kw in [
            "verify", "validation", "requirements check", "alignment",
        ]):
            targets.append("verification")

        # QA tasks
        if any(kw in msg_lower for kw in [
            "test", "qa", "quality", "bug check", "edge case",
        ]):
            targets.append("qa")

        # Deployment tasks
        if any(kw in msg_lower for kw in [
            "deploy", "release", "production", "staging",
        ]):
            targets.append("operations")

        # If no specific targets matched, send to dev team by default
        if not targets:
            targets = ["dev-agent-1", "dev-agent-2"]

        return targets

    # ── DISPUTE RESOLUTION (WHY-BASED REASONING) ────────────────

    def resolve_dispute(self, project_name, agent_a, agent_b,
                         position_a, position_b, topic="general"):
        """
        Resolve a dispute between two agents using WHY-based reasoning.

        Process:
        1. Ask each agent WHY they believe their position
        2. Analyze reasoning from both sides
        3. Identify root of disagreement
        4. Propose resolution
        5. If agents still disagree, Manager makes final call
        """
        dispute_context = {
            "project": project_name,
            "topic": topic,
            "agent_a": agent_a,
            "agent_b": agent_b,
            "position_a": position_a,
            "position_b": position_b,
        }

        resolution = {
            "project": project_name,
            "topic": topic,
            "agent_a": agent_a,
            "agent_b": agent_b,
            "position_a": position_a,
            "position_b": position_b,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "status": "pending",
        }

        if self.agent_runner.client:
            # Step 1: Ask Agent A for reasoning
            reasoning_a = self._ask_why(agent_a, position_a, topic, dispute_context)

            # Step 2: Ask Agent B for reasoning
            reasoning_b = self._ask_why(agent_b, position_b, topic, dispute_context)

            # Step 3: Analyze and resolve
            manager_analysis = self._analyze_dispute(
                agent_a, reasoning_a, agent_b, reasoning_b, dispute_context
            )

            resolution.update({
                "reasoning_a": reasoning_a,
                "reasoning_b": reasoning_b,
                "analysis": manager_analysis,
                "status": "resolved",
                "decision": manager_analysis.get("decision", "No clear winner"),
            })
        else:
            # Fallback: document the dispute without LLM resolution
            resolution.update({
                "reasoning_a": "API not configured — manual resolution needed",
                "reasoning_b": "API not configured — manual resolution needed",
                "analysis": {"decision": "deferred", "reason": "No API access"},
                "status": "deferred",
            })

        # Record the dispute and resolution
        self._record_dispute(project_name, resolution)

        return resolution

    def _ask_why(self, agent_id, position, topic, context):
        """Ask an agent WHY they believe their position."""
        prompt = (
            f"There is a dispute on project '{context['project']}' "
            f"about '{topic}'.\n\n"
            f"Your position: {position}\n\n"
            f"Other agent's position: {context.get('position_a', '') if agent_id == context.get('agent_b') else context.get('position_b', '')}\n\n"
            "Explain WHY you believe your position is correct. "
            "Provide your reasoning in 2-3 clear points."
        )

        try:
            response = self.agent_runner.run_agent(
                agent_id, prompt, context=context
            )
            return response
        except Exception as e:
            return f"Could not get reasoning from {agent_id}: {e}"

    def _analyze_dispute(self, agent_a, reasoning_a, agent_b, reasoning_b, context):
        """Analyze both reasonings and propose a resolution."""
        prompt = (
            "You are the Manager. Two agents disagree. Analyze their "
            "reasonings and propose a resolution.\n\n"
            f"Project: {context.get('project', 'Unknown')}\n"
            f"Topic: {context.get('topic', 'general')}\n\n"
            f"Agent {agent_a} says:\n{reasoning_a}\n\n"
            f"Agent {agent_b} says:\n{reasoning_b}\n\n"
            "Analyze:\n"
            "1. What is the ROOT of the disagreement?\n"
            "2. What are the STRENGTHS of each position?\n"
            "3. What is your RECOMMENDED resolution?\n\n"
            "Respond in JSON format:\n"
            '{\n'
            '  "root_cause": "...",\n'
            '  "strengths_a": ["..."],\n'
            '  "strengths_b": ["..."],\n'
            '  "decision": "...",\n'
            '  "reasoning": "..."\n'
            '}'
        )

        try:
            response = self.agent_runner.run_agent(
                "manager", prompt, context=context
            )
            # Try to parse JSON
            try:
                return json.loads(response)
            except json.JSONDecodeError:
                start = response.find("{")
                end = response.rfind("}")
                if start != -1 and end != -1:
                    return json.loads(response[start:end + 1])
                return {"decision": "manager_review", "raw_analysis": response}
        except Exception as e:
            return {"decision": "error", "error": str(e)}

    def _record_dispute(self, project_name, resolution):
        """Record a dispute and its resolution in project memory."""
        disputes_dir = (
            self.base_dir / "projects" / "master" / project_name
            / "memory" / "development" / "disputes"
        )
        disputes_dir.mkdir(parents=True, exist_ok=True)

        dispute_file = disputes_dir / f"dispute-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
        with open(dispute_file, "w") as f:
            json.dump(resolution, f, indent=2)

    # ── STANDUP MEETINGS ────────────────────────────────────────

    def run_standup(self, project_name, agents=None):
        """
        Run a standup meeting after development discussion.
        Each agent states what they will do, how, and estimated effort.
        """
        if agents is None:
            agents = ["dev-agent-1", "dev-agent-2", "local-judge"]

        project = self.project_manager.get_project(project_name)
        if not project:
            return {"error": f"Project '{project_name}' not found"}

        standup_context = {
            "project": project_name,
            "phase": "standup",
            "requirements": project.get("requirements", ""),
            "agents": agents,
        }

        standup_results = {}

        for agent_id in agents:
            prompt = (
                f"Standup meeting for project '{project_name}'.\n\n"
                f"Project requirements: {project.get('requirements', 'N/A')}\n\n"
                "Please state:\n"
                "1. What you WILL DO next\n"
                "2. HOW you plan to do it\n"
                "3. Estimated EFFORT (in hours)\n"
                "4. Any BLOCKERS or dependencies\n\n"
                "Respond in JSON format:\n"
                '{\n'
                '  "will_do": "...",\n'
                '  "how": "...",\n'
                '  "effort_hours": N,\n'
                '  "blockers": ["..."]\n'
                '}'
            )

            try:
                response = self.agent_runner.run_agent(
                    agent_id, prompt, context=standup_context
                )
                try:
                    standup_results[agent_id] = json.loads(response)  # type: ignore[arg-type]
                except json.JSONDecodeError:
                    standup_results[agent_id] = {"raw": response}
            except Exception as e:
                standup_results[agent_id] = {"error": str(e)}

        # Record standup
        standup_record = {
            "project": project_name,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "agents": standup_results,
        }

        standup_dir = (
            self.base_dir / "projects" / "master" / project_name
            / "memory" / "development" / "standups"
        )
        standup_dir.mkdir(parents=True, exist_ok=True)
        standup_file = standup_dir / f"standup-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
        with open(standup_file, "w") as f:
            json.dump(standup_record, f, indent=2)

        return standup_record

    # ── PHASE MANAGEMENT ────────────────────────────────────────

    def advance_phase(self, project_name, current_phase_output=None):
        """
        Advance a project to the next phase.
        Records the current phase output and updates project state.
        """
        project = self.project_manager.get_project(project_name)
        if not project:
            return {"error": f"Project '{project_name}' not found"}

        current_phase = project.get("phase", "none")
        next_phase = self._get_next_phase(current_phase)

        # Record phase output if provided
        if current_phase_output:
            self._record_phase_output(project_name, current_phase, current_phase_output)

        # Update project phase
        self.project_manager.update_project_phase(project_name, next_phase)

        return {
            "status": "advanced",
            "from_phase": current_phase,
            "to_phase": next_phase,
            "project": project_name,
        }

    def _get_next_phase(self, current_phase):
        """Determine the next phase based on current phase."""
        phase_order = [
            "created",
            "briefed",
            "development",
            "verification",
            "qa",
            "operations",
            "review",
            "done",
        ]
        try:
            idx = phase_order.index(current_phase)
            if idx < len(phase_order) - 1:
                return phase_order[idx + 1]
            return current_phase  # Already at last phase
        except ValueError:
            return "development"  # Unknown phase, default to development

    def _record_phase_output(self, project_name, phase, output):
        """Record the output of a completed phase."""
        phase_dir = (
            self.base_dir / "projects" / "master" / project_name
            / "memory" / phase
        )
        phase_dir.mkdir(parents=True, exist_ok=True)

        output_file = phase_dir / f"phase-output-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
        record = {
            "phase": phase,
            "project": project_name,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "output": output,
        }
        with open(output_file, "w") as f:
            json.dump(record, f, indent=2)

    # ── INBOX PROCESSING ────────────────────────────────────────

    def check_inbox(self):
        """
        Check for incoming messages and process them.
        This is the main loop for the Manager when running autonomously.
        """
        messages = self.message_bus.get_inbox("manager")
        responses = []

        for msg in messages:
            response = self._process_message(msg)
            responses.append(response)

        return responses

    def _process_message(self, msg):
        """Process an incoming message and take appropriate action."""
        msg_type = msg.type
        content = msg.content

        if msg_type in ("blocker", "agent-alert", "escalation"):
            alert = {
                "message_id": msg.id,
                "from_agent": msg.from_agent,
                "project": content.get("project"),
                "severity": content.get("severity", "high"),
                "message": content.get("message", ""),
                "original_type": msg_type,
                "timestamp": content.get("timestamp", msg.timestamp),
            }
            self.message_bus.send(
                from_agent="manager",
                to_agent="chief-of-staff",
                msg_type="agent-alert",
                phase="blocker",
                content=alert,
                requires_action=True,
            )
            return {"status": "forwarded", "to": "chief-of-staff", "type": msg_type}

        if msg_type == "task-assignment":
            # Task from CoS — route to appropriate agents
            return self.route_from_cos(
                content.get("from_founder", ""),
                content.get("project"),
            )

        elif msg_type == "solution-submission":
            # Dev agent submitted a solution — forward to Local Judge
            self.message_bus.send(
                from_agent="manager",
                to_agent="local-judge",
                msg_type="solution-submission",
                phase="development",
                content=content,
                requires_action=True,
            )
            return {"status": "forwarded", "to": "local-judge"}

        elif msg_type == "dispute":
            # Agents disagree — run dispute resolution
            return self.resolve_dispute(
                content.get("project", "unknown"),
                content.get("agent_a", ""),
                content.get("agent_b", ""),
                content.get("position_a", ""),
                content.get("position_b", ""),
                content.get("topic", "general"),
            )

        elif msg_type == "standup-update":
            return {"status": "received", "type": msg_type, "from": msg.from_agent}

        elif msg_type == "phase-complete":
            project_name = content.get("project", "unknown")
            return self.advance_phase(project_name, content.get("output"))

        elif msg_type == "info-request":
            return {
                "status": "info-response",
                "message": f"Manager received info request from {msg.from_agent}",
            }

        else:
            return {"status": "unhandled", "type": msg_type}

    # ── STATUS ──────────────────────────────────────────────────

    def get_status(self):
        """Get Manager status overview."""
        inbox = self.message_bus.get_inbox("manager", mark_read=False)
        projects = self.project_manager.list_projects()

        return {
            "agent": "manager",
            "unread_messages": len(inbox),
            "active_projects": len(projects),
            "projects": [
                {"name": p.get("name"), "phase": p.get("phase")}
                for p in projects
            ],
        }
