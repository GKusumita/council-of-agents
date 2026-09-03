"""
Council of Agents — Message System
Inter-agent communication via JSON messages through the Manager hub.
"""

import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path


class Message:
    """Represents a single inter-agent message."""

    VALID_TYPES = [
        "task-assignment", "solution-submission", "dispute", "resolution",
        "verification-request", "qa-request", "approval", "rejection",
        "standup-update", "skill-suggestion", "phase-complete",
        "info-request", "info-response", "blocker", "agent-alert", "escalation"
    ]

    def __init__(self, from_agent, to_agent, msg_type, phase, content,
                 requires_action=False, metadata=None):
        self.id = str(uuid.uuid4())[:8]
        self.from_agent = from_agent
        self.to_agent = to_agent
        self.type = msg_type
        self.phase = phase
        self.timestamp = datetime.now(timezone.utc).isoformat()
        self.content = content
        self.requires_action = requires_action
        self.metadata = metadata or {}

    def to_dict(self):
        return {
            "id": self.id,
            "from": self.from_agent,
            "to": self.to_agent,
            "type": self.type,
            "phase": self.phase,
            "timestamp": self.timestamp,
            "content": self.content,
            "requires_action": self.requires_action,
            "metadata": self.metadata
        }

    def to_json(self):
        return json.dumps(self.to_dict(), indent=2)

    @classmethod
    def from_dict(cls, data):
        msg = cls(
            from_agent=data["from"],
            to_agent=data["to"],
            msg_type=data["type"],
            phase=data["phase"],
            content=data["content"],
            requires_action=data.get("requires_action", False),
            metadata=data.get("metadata", {})
        )
        msg.id = data.get("id", msg.id)
        msg.timestamp = data.get("timestamp", msg.timestamp)
        return msg


class MessageBox:
    """Inbox/outbox for an agent. Stored as JSON files on disk."""

    def __init__(self, agent_id, base_dir):
        self.agent_id = agent_id
        self.base_dir = Path(base_dir)
        self.inbox_dir = self.base_dir / "mailboxes" / agent_id / "inbox"
        self.outbox_dir = self.base_dir / "mailboxes" / agent_id / "outbox"
        self.inbox_dir.mkdir(parents=True, exist_ok=True)
        self.outbox_dir.mkdir(parents=True, exist_ok=True)

    def send(self, message):
        """Save message to outbox and recipient's inbox."""
        # Save to sender's outbox
        outbox_path = self.outbox_dir / f"{message.id}.json"
        with open(outbox_path, "w") as f:
            f.write(message.to_json())

        # Save to recipient's inbox
        inbox_dir = self.base_dir / "mailboxes" / message.to_agent / "inbox"
        inbox_dir.mkdir(parents=True, exist_ok=True)
        inbox_path = inbox_dir / f"{message.id}.json"
        with open(inbox_path, "w") as f:
            f.write(message.to_json())

        return message.id

    def receive(self, mark_read=True):
        """Read all unread messages from inbox."""
        messages = []
        for msg_file in sorted(self.inbox_dir.glob("*.json")):
            with open(msg_file) as f:
                data = json.load(f)
                msg = Message.from_dict(data)
                messages.append(msg)
            if mark_read:
                # Move to read folder
                read_dir = self.inbox_dir.parent / "read"
                read_dir.mkdir(exist_ok=True)
                msg_file.rename(read_dir / msg_file.name)
        return messages

    def peek(self):
        """Read messages without marking as read."""
        return self.receive(mark_read=False)

    def unread_count(self):
        """Count unread messages."""
        return len(list(self.inbox_dir.glob("*.json")))


class MessageBus:
    """Central message bus — all agents communicate through this."""

    def __init__(self, base_dir):
        self.base_dir = Path(base_dir)
        self.mailboxes = {}
        self.log_path = self.base_dir / "logs" / "message-log.json"
        self.message_log = self._load_log()

    def _load_log(self):
        if self.log_path.exists():
            try:
                with open(self.log_path) as f:
                    return json.load(f)
            except (json.JSONDecodeError, OSError):
                return []
        return []

    def register_agent(self, agent_id):
        """Create mailbox for an agent."""
        self.mailboxes[agent_id] = MessageBox(agent_id, str(self.base_dir))
        return self.mailboxes[agent_id]

    def send(self, from_agent, to_agent, msg_type, phase, content,
             requires_action=False, metadata=None):
        """Send a message from one agent to another."""
        msg = Message(from_agent, to_agent, msg_type, phase, content,
                      requires_action, metadata)

        # If sender has registered mailbox, use it
        if from_agent in self.mailboxes:
            self.mailboxes[from_agent].send(msg)
        else:
            # Direct delivery
            inbox_dir = self.base_dir / "mailboxes" / to_agent / "inbox"
            inbox_dir.mkdir(parents=True, exist_ok=True)
            inbox_path = inbox_dir / f"{msg.id}.json"
            with open(inbox_path, "w") as f:
                f.write(msg.to_json())

        self.message_log.append(msg.to_dict())
        self.save_log()
        return msg

    def broadcast(self, from_agent, to_agents, msg_type, phase, content,
                  requires_action=False, metadata=None):
        """Send a message to multiple agents."""
        sent = []
        for agent in to_agents:
            msg = self.send(from_agent, agent, msg_type, phase, content,
                            requires_action, metadata)
            sent.append(msg)
        return sent

    def get_inbox(self, agent_id, mark_read=True):
        """Get all messages for an agent."""
        if agent_id in self.mailboxes:
            return self.mailboxes[agent_id].receive(mark_read)
        # Fallback
        inbox_dir = self.base_dir / "mailboxes" / agent_id / "inbox"
        messages = []
        if inbox_dir.exists():
            for msg_file in sorted(inbox_dir.glob("*.json")):
                with open(msg_file) as f:
                    data = json.load(f)
                    messages.append(Message.from_dict(data))
        return messages

    def get_conversation_history(self, agent1, agent2):
        """Get all messages between two agents."""
        history = []
        for msg_dict in self.message_log:
            if ((msg_dict["from"] == agent1 and msg_dict["to"] == agent2) or
                (msg_dict["from"] == agent2 and msg_dict["to"] == agent1)):
                history.append(msg_dict)
        return history

    def save_log(self):
        """Persist message log to disk."""
        log_path = self.base_dir / "logs" / "message-log.json"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with open(log_path, "w") as f:
            json.dump(self.message_log, f, indent=2)
