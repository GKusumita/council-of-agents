"""
Council of Agents — Dev Agent 1
First developer agent. Builds solution approach A (correctness-focused).
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.message_bus import MessageBus, Message
from core.agent_memory_mixin import AgentMemoryMixin



class DevAgent1(AgentMemoryMixin):
    """
    Developer Agent 1 — Correctness-focused approach.
    Prioritizes: correctness, maintainability, documentation.
    """

    def __init__(self, base_dir, config_dir):
        self.base_dir = Path(base_dir).resolve()
        self.config_dir = Path(config_dir).resolve()
        self.message_bus = MessageBus(str(self.base_dir))
        self.message_bus.register_agent("dev-agent-1")
        self.approach_name = "correctness-first"
        AgentMemoryMixin.init(self, str(self.base_dir), "dev-agent-1")

    def handle_task(self, task_brief, context=None):
        """
        Handle a task assignment from the Manager.
        Returns a structured solution proposal.
        """
        response = {
            "agent": "dev-agent-1",
            "approach": self.approach_name,
            "status": "acknowledged",
            "summary": f"Dev1 received task: {task_brief.get('founder_request', 'N/A')[:100]}",
            "plan": [
                "1. Analyze requirements thoroughly",
                "2. Design with correctness as priority",
                "3. Write comprehensive tests",
                "4. Document all trade-offs",
            ],
            "branch_name": f"dev-dev1-{self.approach_name}",
        }

        # Store the solution in project memory
        project_name = (context or {}).get("project", "general")
        self._store_solution(project_name, response)
        self.save_interaction("assistant", json.dumps(response), intent="development", summary=response["summary"])

        return response

    def _store_solution(self, project_name, solution):
        """Store solution approach in project memory."""
        mem_dir = (
            self.base_dir / "projects" / "master" / project_name
            / "memory" / "development" / "approaches"
        )
        mem_dir.mkdir(parents=True, exist_ok=True)
        solution_file = mem_dir / "dev1-approach.json"
        with open(solution_file, "w") as f:
            json.dump(solution, f, indent=2)

    def submit_solution(self, project_name, solution_text, artifacts=None):
        """Submit final solution to the Manager for Local Judge review."""
        submission = {
            "agent": "dev-agent-1",
            "project": project_name,
            "solution": solution_text,
            "artifacts": artifacts or [],
            "approach": self.approach_name,
        }

        # Write to dev1's outbox for Manager to collect
        mem_dir = (
            self.base_dir / "projects" / "master" / project_name
            / "memory" / "development" / "approaches"
        )
        mem_dir.mkdir(parents=True, exist_ok=True)
        with open(mem_dir / "dev1-solution.json", "w") as f:
            json.dump(submission, f, indent=2)

        self.save_interaction("assistant", json.dumps(submission), intent="development", summary=f"Submitted solution for {project_name}")

        # Notify Manager via message bus
        self.message_bus.send(
            from_agent="dev-agent-1",
            to_agent="manager",
            msg_type="solution-submission",
            phase="development",
            content=submission,
            requires_action=True,
        )

        return submission

    def participate_in_standup(self, project_name, context=None):
        """Provide standup update."""
        return {
            "agent": "dev-agent-1",
            "project": project_name,
            "status": "working",
            "will_do": "Continue implementation following correctness-first approach",
            "how": "Write tests first, then implement, then document",
            "effort_hours": 4,
            "blockers": [],
        }

    def handle_refactoring_request(self, project_name, feedback):
        """Handle feedback from Local Judge or Manager for rework."""
        response = {
            "agent": "dev-agent-1",
            "project": project_name,
            "feedback_received": feedback,
            "status": "refactoring",
            "plan": f"Addressing feedback: {feedback[:200]}",
        }
        return response
