"""Compatibility entrypoint for the canonical verified workflow."""
from core.agent_facade import AgentFacade

class DevAgent2(AgentFacade):
    agent_id = "dev-agent-2"
