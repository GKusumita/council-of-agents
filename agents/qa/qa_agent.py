"""Compatibility entrypoint for the canonical verified workflow."""
from core.agent_facade import AgentFacade

class QAAgent(AgentFacade):
    agent_id = "qa"

    def run_qa(self, project_name, source_code=None):
        return self.evidence(project_name, "qa")
