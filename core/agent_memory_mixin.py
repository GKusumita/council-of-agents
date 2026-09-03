"""
Council of Agents — Agent Memory Mixin
Provides memory capabilities to all agents without requiring a full base class.

Usage in any agent's __init__:
    from core.agent_memory_mixin import AgentMemoryMixin
    AgentMemoryMixin.init(self, base_dir, "agent-id")

Then use:
    self.memory.load_recent(n=10)     # get recent exchanges
    self.memory.format_context(n=10)  # formatted string for LLM injection
    self.memory.append(role, msg, summary=...)  # save an exchange
    self.save_interaction(role, msg, intent=...) # simplified save
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path


class AgentMemoryMixin:
    """
    Mixin that adds self.memory and helper methods to any agent.
    Call AgentMemoryMixin.init(self, base_dir, agent_id) in the agent's __init__.
    """

    @staticmethod
    def init(agent_instance, base_dir, agent_id):
        """Attach memory to an existing agent instance."""
        # Lazy import to avoid circular deps
        from core.memory import AgentMemory

        agent_instance.agent_id = agent_id
        agent_instance.memory = AgentMemory(str(Path(base_dir).resolve()))

    def save_interaction(self, role, message, intent="general", summary=""):
        """Save an interaction to memory. Safe to call — won't crash if memory unavailable."""
        if not hasattr(self, "memory") or self.memory is None:
            return
        if not summary:
            summary = message[:120].strip()
            if len(message) > 120:
                summary += "..."
        try:
            self.memory.append(
                role=role,
                message=message,
                intent=intent,
                summary=summary,
                extra={"agent_id": getattr(self, "agent_id", "unknown")},
            )
        except Exception:
            pass  # Memory writes must never crash the agent

    def get_memory_context(self, n=10):
        """Get formatted memory context string for LLM injection."""
        if not hasattr(self, "memory") or self.memory is None:
            return ""
        try:
            return self.memory.format_context(n=n)
        except Exception:
            return ""

    def load_memory_recent(self, n=20, days=3):
        """Load recent memory entries."""
        if not hasattr(self, "memory") or self.memory is None:
            return []
        try:
            return self.memory.load_recent(n=n, days=days)
        except Exception:
            return []

    def inject_memory_into_llm_context(self, context_parts, n=10):
        """
        Given a list of context strings (for LLM prompt building),
        inject memory context if available.
        """
        mem_ctx = self.get_memory_context(n=n)
        if mem_ctx:
            context_parts.append(f"\n{mem_ctx}")
        return context_parts
