"""Compatibility entrypoint for the canonical verified workflow."""
from core.agent_facade import AgentFacade

class GlobalJudge(AgentFacade):
    agent_id = "global-judge"

    def review_project(self, project_name):
        return self.evidence(project_name, "global_judge")
