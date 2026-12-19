"""Compatibility entrypoint for the canonical verified workflow."""
from core.agent_facade import AgentFacade

class LocalJudge(AgentFacade):
    agent_id = "local-judge"

    def compare_solutions(self, project_name, dev1_solution=None, dev2_solution=None):
        return self.evidence(project_name, "judge")
