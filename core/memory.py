"""Transactional conversation memory with explicit project scope."""
from pathlib import Path
from datetime import datetime, timezone, timedelta
from core.state import State, uid, now

class AgentMemory:
    def __init__(self, base_dir, max_entries_per_file=500):
        self.state = State(base_dir)
        self.state.ready()
        self.base_dir = Path(base_dir).resolve()
        self.memory_dir = self.state.paths.root
    def append(self, role, message, intent="chat", summary="", extra=None):
        extra = extra or {}
        project = extra.get("project_id")
        if project:
            project = self.state.require_project(project)["id"]
        entry = dict(id=uid(), ts=now(), role=role, message=message, intent=intent,
                     summary=summary or message[:120], project_id=project, provenance="conversation",
                     agent_id=extra.get("agent_id", "chief-of-staff"), accepted=False)
        self.state.put("memory", entry)
        return entry
    def load_recent(self, n=20, days=3, project_id=None):
        cutoff = datetime.now(timezone.utc)-timedelta(days=days)
        items = [m for m in self.state.items("memory") if m.get("project_id") == project_id
                 and datetime.fromisoformat(m["ts"]) >= cutoff]
        return sorted(items, key=lambda m:m["ts"])[-n:]
    def load_summary(self, days=7, project_id=None):
        return [m["summary"] for m in self.load_recent(100, days, project_id)]
    def format_context(self, n=10, project_id=None):
        import json
        return json.dumps(self.load_recent(n=n, project_id=project_id), ensure_ascii=False)[:12000]
    def count_entries(self, days=30):
        return len(self.load_recent(100000, days))
    def prune(self, keep_days=90):
        # Audit memory is retained until an explicit retention/export workflow is used.
        return {"retained": True}

def get_cos_memory(base_dir):
    return AgentMemory(base_dir)
