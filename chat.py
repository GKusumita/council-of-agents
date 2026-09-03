"""
Council of Agents — Natural Language CLI
Conversational interface to the Chief of Staff agent.
Replaces the command-based main.py with a chat-style REPL.

Usage:
    python chat.py                    # interactive mode
    python chat.py "schedule a meeting tomorrow at 2 PM"  # single-shot mode
"""

from __future__ import annotations
from typing import Optional

import json
import sys
from pathlib import Path

# Add project root to path
PROJECT_ROOT = Path(__file__).parent
sys.path.insert(0, str(PROJECT_ROOT))

from agents.cos.chief_of_staff import ChiefOfStaff


# ── BANNER AND HELP ───────────────────────────────────────────

BANNER = r"""
  ╔══════════════════════════════════════════════╗
  ║         COUNCIL OF AGENTS — CoS CLI          ║
  ║     Your Chief of Staff is ready to help     ║
  ╚══════════════════════════════════════════════╝

  Just talk naturally. Type 'help' for examples,
  'quit' to exit.
"""

HELP_TEXT = """
Here's what I can do:

  CALENDAR:
    "Schedule a meeting tomorrow at 2 PM for Project Alpha review"
    "What's on my schedule today?"
    "What's my week look like?"
    "When am I free tomorrow?"
    "Cancel my 3 PM meeting"

  TASKS:
    "Add task: review QA report"
    "Move task abc123 to done"
    "What tasks are in progress?"

  WORK:
    "Build a customer support bot for Client X"
    "Fix the login bug on the dashboard"

  GENERAL:
    "Good morning" — full briefing
    "What's my day?" — today's overview
    "Help" — show this message

  You can also type:
    'status' — show system status
    'projects' — list projects
    'help' — show this message
    'quit' / 'exit' — close the CLI
"""


# ── MULTI-TURN STATE ──────────────────────────────────────────

class ConversationState:
    """Tracks multi-turn conversation context."""

    def __init__(self):
        self.last_intent: str | None = None
        self.last_result: dict | None = None
        self.pending_action: str | None = None
        self.context: dict = {}

    def reset(self):
        self.last_intent = None
        self.last_result = None
        self.pending_action = None
        self.context = {}

    def is_follow_up(self, message):
        """Check if this is a follow-up to a pending question."""
        if not self.pending_action:
            return False
        # Short responses like "yes", "no", "1", "the first one" are follow-ups
        follow_up_starters = [
            "yes", "no", "yeah", "nah", "sure", "cancel",
            "ok", "okay", "nope", "yep", "yup",
            "first", "second", "third", "last",
            "the first", "the second", "the third",
            "1", "2", "3", "4", "5",
            "go ahead", "do it", "confirm", "abort",
        ]
        msg_lower = message.lower().strip()
        if msg_lower in follow_up_starters:
            return True
        # Check if it looks like a task ID (short alphanumeric)
        if len(message.strip()) <= 10 and message.strip().isalnum():
            return True
        return False


# ── RESPONSE FORMATTER ────────────────────────────────────────

def format_response(result):
    """Format a CoS result dict into a human-readable response."""
    if isinstance(result, str):
        return result

    status = result.get("status", "info")
    message = result.get("message", "")
    data = result.get("data")

    if status == "error":
        return f"[ERROR] {message}"

    if status == "conflict":
        return f"{message}"

    if status == "needs_input":
        return f"{message}"

    if status == "success":
        # Append any structured data
        if data and isinstance(data, dict):
            extra = []
            for key, val in data.items():
                if key not in ("status", "message", "event", "task") and val:
                    extra.append(f"  {key}: {val}")
            if extra:
                return message + "\n" + "\n".join(extra)
        return message

    return message


# ── FOLLOW-UP HANDLER ─────────────────────────────────────────

def handle_follow_up(cos, state, message):
    """Handle a follow-up response to a pending question."""
    msg_lower = message.lower().strip()
    pending = state.pending_action

    if pending == "cancel_event":
        if msg_lower in ("yes", "yeah", "sure", "confirm", "do it"):
            state.reset()
            return {"status": "info", "message": "Please provide the event ID to cancel, or say 'never mind'."}
        elif msg_lower in ("no", "nah", "cancel", "nope", "never mind"):
            state.reset()
            return {"status": "success", "message": "Cancelled. Nothing was deleted."}
        else:
            # Assume user typed an event ID — try to cancel it
            state.reset()
            return {"status": "info", "message": f"Attempting to cancel event '{message.strip()}'... (this needs the full event ID from your calendar)"}

    if pending == "confirm_schedule":
        if msg_lower in ("yes", "yeah", "sure", "confirm", "do it", "ok", "okay"):
            state.reset()
            return {"status": "info", "message": "Scheduling confirmed. (Full implementation will create the event)"}
        else:
            state.reset()
            return {"status": "success", "message": "Okay, I didn't schedule anything."}

    if pending in ("move_task", "task_action"):
        # User provided a task ID
        state.reset()
        return {"status": "info", "message": f"Looking for task '{message.strip()}'... (will move it when fully wired up)"}

    # Generic ack
    state.reset()
    return {"status": "success", "message": f"Got it: {message}"}


# ── INTERACTIVE CLI ───────────────────────────────────────────

def run_chat(cos):
    """Run the interactive chat REPL."""
    state = ConversationState()

    print(BANNER)

    while True:
        try:
            user_input = input("\nYou > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n\nGoodbye! Your Chief of Staff is always here when you need it.\n")
            break

        if not user_input:
            continue

        # Global commands
        cmd = user_input.lower()
        if cmd in ("quit", "exit", "bye", "goodbye"):
            print("\nGoodbye! Your Chief of Staff is always here when you need it.\n")
            break

        if cmd == "help":
            print(HELP_TEXT)
            continue

        if cmd == "status":
            print("\n=== SYSTEM STATUS ===")
            print(f"  Base dir: {cos.base_dir}")
            print(f"  Config dir: {cos.config_dir}")

            projects = cos.base_dir / "projects" / "master"
            if projects.exists():
                project_dirs = [d.name for d in projects.iterdir() if d.is_dir()]
                print(f"  Projects: {len(project_dirs)}")
                for p in project_dirs:
                    print(f"    - {p}")
            else:
                print("  Projects: 0")

            tasks = cos.kanban.get_all_tasks()
            print(f"  Total tasks: {len(tasks)}")
            for col in cos.kanban.COLUMNS:
                col_tasks = [t for t in tasks if t.get("column") == col]
                if col_tasks:
                    print(f"    {col}: {len(col_tasks)}")

            mb = cos.base_dir / "mailboxes"
            if mb.exists():
                total = 0
                for d in mb.iterdir():
                    inbox = d / "inbox"
                    if inbox.exists():
                        total += len(list(inbox.glob("*.json")))
                print(f"  Unread messages: {total}")
            print()
            continue

        if cmd == "projects":
            projects = cos.project_manager.list_projects() if hasattr(cos, 'project_manager') else []
            if not projects:
                # Fallback: scan directory
                projects_dir = cos.base_dir / "projects" / "master"
                if projects_dir.exists():
                    names = [d.name for d in projects_dir.iterdir() if d.is_dir()]
                    if names:
                        print("\nProjects:")
                        for n in names:
                            print(f"  - {n}")
                        print()
                    else:
                        print("\nNo projects yet.\n")
                else:
                    print("\nNo projects yet.\n")
            else:
                print("\nProjects:")
                for p in projects:
                    print(f"  - {p.get('name', '?')}: {p.get('phase', '?')}")
                print()
            continue

        # Check for follow-up responses
        if state.is_follow_up(user_input):
            result = handle_follow_up(cos, state, user_input)
            print(format_response(result))
            continue

        # Process through Chief of Staff
        result = cos.process_message(user_input)

        # Track state for multi-turn
        if isinstance(result, dict):
            status = result.get("status")
            if status == "needs_input":
                # Determine pending action from the last intent
                state.last_result = result
                if "cancel" in user_input.lower():
                    state.pending_action = "cancel_event"
                elif "move" in user_input.lower() or "mark" in user_input.lower():
                    state.pending_action = "move_task"
                else:
                    state.pending_action = "general"
            elif status == "conflict":
                state.pending_action = "confirm_schedule"
                state.last_result = result
            else:
                state.reset()

        print(format_response(result))


# ── MAIN ─────────────────────────────────────────────────────

def main():
    config_dir = PROJECT_ROOT / "config"

    # Initialize Chief of Staff
    try:
        cos = ChiefOfStaff(
            base_dir=str(PROJECT_ROOT),
            config_dir=str(config_dir)
        )
    except Exception as e:
        print(f"ERROR: Could not initialize Chief of Staff: {e}")
        sys.exit(1)

    # Single-shot mode
    if len(sys.argv) > 1:
        message = " ".join(sys.argv[1:])
        result = cos.process_message(message)
        print(format_response(result))
        return

    # Interactive mode
    run_chat(cos)


if __name__ == "__main__":
    main()
