"""Compatibility entrypoint for the canonical verified workflow."""
from core.agent_facade import AgentFacade

class VerificationAgent(AgentFacade):
    agent_id = "verification"

    def verify_project(self, project_name, *args, **kwargs):
        return self.evidence(project_name, "verification")
