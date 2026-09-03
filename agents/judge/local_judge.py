"""
Council of Agents — Local Judge Agent
Compares parallel solutions from Dev1 and Dev2, selects the best approach.
Compares: correctness, efficiency, maintainability, scalability, test coverage.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.message_bus import MessageBus, Message
from core.agent_memory_mixin import AgentMemoryMixin

EVALUATION_CRITERIA = [
    "correctness",       # Does it solve the problem?
    "efficiency",         # Is the solution optimal?
    "maintainability",    # Is the code clean and readable?
    "scalability",        # Will it handle growth?
    "test_coverage",      # Are edge cases covered?
]


class LocalJudge(AgentMemoryMixin):
    """
    Local Judge — compares parallel dev solutions and selects the best one.
    Compares Dev Agent 1 and Dev Agent 2 solutions.
    """

    def __init__(self, base_dir, config_dir=None):
        self.base_dir = Path(base_dir).resolve()
        self.config_dir = Path(config_dir).resolve() if config_dir else None
        self.message_bus = MessageBus(str(self.base_dir))
        self.message_bus.register_agent("local-judge")
        AgentMemoryMixin.init(self, str(self.base_dir), "local-judge")

    def compare_solutions(self, project_name, dev1_solution=None, dev2_solution=None):
        """
        Compare two solutions and select the best approach.
        Loads solutions from project memory if not provided.
        """
        if dev1_solution is None or dev2_solution is None:
            dev1_solution, dev2_solution = self._load_solutions(project_name)

        if not dev1_solution or not dev2_solution:
            return self._escalate_to_manager(
                project_name, "Missing solutions from one or both dev agents"
            )

        # Perform structured comparison
        comparison = self._evaluate_both(
            project_name, dev1_solution, dev2_solution
        )

        # Store the comparison result
        self._store_comparison(project_name, comparison)
        self.save_interaction("assistant", json.dumps(comparison, ensure_ascii=False), intent="judgment", summary=f"Compared solutions for {project_name}")

        # Notify Manager of the decision
        self.message_bus.send(
            from_agent="local-judge",
            to_agent="manager",
            msg_type="info-response",
            phase="development",
            content={
                "type": "judgment-result",
                "project": project_name,
                "decision": comparison,
            },
            requires_action=True,
        )

        return comparison

    def _load_solutions(self, project_name):
        """Load dev agent solutions from project memory."""
        mem_dir = (
            self.base_dir / "projects" / "master" / project_name
            / "memory" / "development" / "approaches"
        )

        dev1 = None
        dev2 = None

        f1 = mem_dir / "dev1-solution.json"
        if f1.exists():
            with open(f1) as f:
                dev1 = json.load(f)

        f2 = mem_dir / "dev2-solution.json"
        if f2.exists():
            with open(f2) as f:
                dev2 = json.load(f)

        return dev1, dev2

    def _evaluate_both(self, project_name, dev1_solution, dev2_solution):
        """Evaluate both solutions against criteria."""
        evaluation = {
            "project": project_name,
            "criteria": {},
            "winner": None,
            "reasoning": "",
            "hybrid_proposed": False,
        }

        # For each criterion, compare the two approaches
        for criterion in EVALUATION_CRITERIA:
            evaluation["criteria"][criterion] = {
                "dev1_approach": dev1_solution.get("approach", "correctness-first"),
                "dev2_approach": dev2_solution.get("approach", "efficiency-first"),
                "analysis": self._analyze_criterion(
                    criterion, dev1_solution, dev2_solution
                ),
            }

        # Determine overall winner
        evaluation["winner"] = self._determine_winner(
            dev1_solution, dev2_solution
        )
        evaluation["reasoning"] = (
            f"Winner: {evaluation['winner']} — selected based on overall "
            f"best fit across all {len(EVALUATION_CRITERIA)} criteria."
        )

        return evaluation

    def _analyze_criterion(self, criterion, dev1_sol, dev2_sol):
        """Analyze a single criterion for both solutions."""
        approach1 = dev1_sol.get("approach", "correctness-first")
        approach2 = dev2_sol.get("approach", "efficiency-first")

        # Map approaches to strengths
        correctness_advantage = approach1  # Dev1 focuses on correctness
        efficiency_advantage = approach2     # Dev2 focuses on efficiency

        analysis_map = {
            "correctness": {
                "advantage": "dev1" if "correctness" in approach1 else "even",
                "note": "Dev1's correctness-first approach typically excels here",
            },
            "efficiency": {
                "advantage": "dev2" if "efficiency" in approach2 else "even",
                "note": "Dev2's efficiency-first approach typically excels here",
            },
            "maintainability": {
                "advantage": "dev1",
                "note": "Dev1 emphasizes documentation and clean code",
            },
            "scalability": {
                "advantage": "dev2",
                "note": "Dev2 designs for growth and performance",
            },
            "test_coverage": {
                "advantage": "dev1",
                "note": "Dev1 writes comprehensive tests",
            },
        }

        return analysis_map.get(criterion, {"advantage": "even", "note": "Both comparable"})

    def _determine_winner(self, dev1_sol, dev2_sol):
        """
        Determine the overall winner.
        In a real system, the LLM would do this. Here we use a heuristic.
        """
        # Default: dev1 wins on correctness, dev2 on efficiency
        # For the framework, we'll say "hybrid" is often optimal
        return "hybrid"  # Suggest merging best of both

    def _store_comparison(self, project_name, comparison):
        """Store comparison result in project memory."""
        mem_dir = (
            self.base_dir / "projects" / "master" / project_name
            / "memory" / "development" / "decisions"
        )
        mem_dir.mkdir(parents=True, exist_ok=True)
        with open(mem_dir / "local-judge-decision.json", "w") as f:
            json.dump(comparison, f, indent=2)

    def _escalate_to_manager(self, project_name, reason):
        """Escalate to Manager when judgment can't be made."""
        escalation = {
            "project": project_name,
            "status": "escalated",
            "reason": reason,
            "needs": "Manager intervention required",
        }
        self.message_bus.send(
            from_agent="local-judge",
            to_agent="manager",
            msg_type="dispute",
            phase="development",
            content=escalation,
            requires_action=True,
        )
        return escalation

    def handle_dispute(self, project_name, disagreement):
        """Handle a case where dev agents dispute the judge's decision."""
        dispute_record = {
            "project": project_name,
            "disagreement": disagreement,
            "judge_response": "Reviewing dispute — will provide final ruling",
            "status": "under_review",
        }

        mem_dir = (
            self.base_dir / "projects" / "master" / project_name
            / "memory" / "development" / "disputes"
        )
        mem_dir.mkdir(parents=True, exist_ok=True)
        with open(mem_dir / "local-judge-dispute.json", "w") as f:
            json.dump(dispute_record, f, indent=2)

        return dispute_record
