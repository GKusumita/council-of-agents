"""Compatibility entrypoint for the canonical verified workflow."""
from core.agent_facade import AgentFacade

class DevAgent1(AgentFacade):
    agent_id = "dev-agent-1"
