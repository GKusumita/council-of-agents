"""Durable messages: human receipt and worker acknowledgement are independent."""
import json
from core.state import State, uid, now
from core.runtime_paths import CouncilError, identifier

class Message:
    VALID_TYPES = ["task-assignment", "solution-submission", "dispute", "resolution", "verification-request",
                   "qa-request", "approval", "rejection", "standup-update", "skill-suggestion", "phase-complete",
                   "info-request", "info-response", "blocker", "agent-alert", "escalation"]
    def __init__(self, from_agent, to_agent, msg_type, phase, content, requires_action=False, metadata=None):
        identifier(from_agent); identifier(to_agent)
        if msg_type not in self.VALID_TYPES:
            raise CouncilError("Unknown message type")
        self.id, self.timestamp = uid(), now()
        self.from_agent, self.to_agent, self.type = from_agent, to_agent, msg_type
        self.phase, self.content = phase, content
        self.requires_action, self.metadata = requires_action, metadata or {}

    def to_dict(self):
        return {"id": self.id, "from": self.from_agent, "to": self.to_agent, "type": self.type,
                "phase": self.phase, "content": self.content, "timestamp": self.timestamp,
                "requires_action": self.requires_action, "metadata": self.metadata}

    def to_json(self):
        return json.dumps(self.to_dict())

    @classmethod
    def from_dict(cls, data):
        msg = cls(data["from"], data["to"], data["type"], data["phase"], data["content"],
                  data.get("requires_action", False), data.get("metadata"))
        msg.id, msg.timestamp = data["id"], data["timestamp"]
        return msg

class MessageBox:
    def __init__(self, agent_id, base_dir):
        self.agent_id, self.bus = identifier(agent_id), MessageBus(base_dir)
    def receive(self, mark_read=True):
        return self.bus.get_inbox(self.agent_id, mark_read)
    def peek(self):
        return self.receive(False)
    def unread_count(self):
        return len(self.peek())

class MessageBus:
    def __init__(self, base_dir):
        self.state = State(base_dir)
        self.state.ready()
        self.mailboxes = {}

    @property
    def message_log(self):
        return self.state.items("message")

    def register_agent(self, agent_id):
        self.mailboxes[agent_id] = MessageBox(agent_id, self.state.paths.source)
        return self.mailboxes[agent_id]

    def send(self, from_agent, to_agent, msg_type, phase, content, requires_action=False, metadata=None):
        msg = Message(from_agent, to_agent, msg_type, phase, content, requires_action, metadata)
        data = msg.to_dict()
        name = (content.get("project") or content.get("project_name")) if isinstance(content, dict) else None
        with self.state.transaction() as db:
            p = self.state.project(name, db) if name else None
            data.update(project_id=p["id"] if p else None, processed=False, founder_read=False)
            self.state.put("message", data, db)
            if msg_type in ("blocker", "escalation", "rejection") or (msg_type == "agent-alert" and (phase == "blocker" or content.get("event") == "failed")):
                self.state.put("blocker", dict(id=msg.id, project_id=data["project_id"], status="open",
                               message=content.get("message") or content.get("reason") or msg_type,
                               created_at=now(), message_id=msg.id), db)
            elif msg_type == "approval":
                self.state.put("approval", dict(id=msg.id, project_id=data["project_id"], status="pending", content=content), db)
        return msg

    def broadcast(self, from_agent, to_agents, msg_type, phase, content, requires_action=False, metadata=None):
        return [self.send(from_agent, to, msg_type, phase, content, requires_action, metadata) for to in to_agents]

    def record_event(self, agent_id, phase, event, content=None, requires_action=False):
        return self.send(agent_id, "system", "agent-alert", phase or "general",
                         {"event": event, **(content or {})}, requires_action)

    def get_inbox(self, agent_id, mark_read=True):
        # Historical parameter deliberately does not acknowledge delivery.
        return [Message.from_dict(m) for m in self.message_log if m["to"] == agent_id and not m.get("processed")]

    def mark_seen(self, message_id):
        with self.state.transaction() as db:
            msg = self.state.get("message", message_id, db)
            if not msg:
                raise CouncilError("Message not found")
            msg.update(founder_read=True, seen_at=now())
            return self.state.put("message", msg, db)

    def acknowledge(self, message_id, db):
        msg = self.state.get("message", message_id, db)
        if msg:
            msg.update(processed=True, processed_at=now())
            self.state.put("message", msg, db)

    def get_conversation_history(self, agent1, agent2):
        return [m for m in self.message_log if {m["from"], m["to"]} == {agent1, agent2}]

    def save_log(self):
        return None
