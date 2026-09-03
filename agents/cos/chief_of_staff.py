"""
Council of Agents — Chief of Staff Agent
Primary interface for the Founder. Handles:
- Natural language task parsing
- Calendar management (delegates to calendar_service.py)
- Kanban board management (delegates to kanban.py)
- Morning briefing generation
- Task routing to Manager for other agents
- Proactive conflict detection
- Conversational chat via LLM
"""

import json
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

# Add core to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.message_bus import Message, MessageBus

# Import memory
from core.memory import AgentMemory

# Import kanban
from core.kanban import KanbanBoard
from core.project_manager import ProjectManager

# Import calendar service only if available
try:
    from core.calendar_service import GoogleCalendar
    _CALENDAR_AVAILABLE = True
except ImportError:
    _CALENDAR_AVAILABLE = False
    GoogleCalendar = None  # type: ignore


class ChiefOfStaff:
    """Chief of Staff agent — the Founder's primary AI interface."""

    def __init__(self, base_dir, config_dir):
        self.base_dir = Path(base_dir).resolve()
        self.config_dir = Path(config_dir).resolve()

        # Initialize subsystems
        self.calendar = None
        self.calendar_error = None

        try:
            settings = self._load_settings()
            cal_cfg = settings.get("calendar", {}).get("google", {})
            creds_path = cal_cfg.get("credentials_path", "")
            token_path = cal_cfg.get("token_path", "")
            cal_id = cal_cfg.get("calendar_id", "primary")
            creds_p = Path(creds_path).expanduser() if creds_path else None
            if creds_p and creds_p.exists() and creds_p.stat().st_size > 10 and _CALENDAR_AVAILABLE:
                self.calendar = GoogleCalendar(
                    credentials_path=creds_path,
                    token_path=token_path,
                    calendar_id=cal_id
                )
            else:
                self.calendar_error = "Google Calendar credentials not configured. Set up Google OAuth to enable calendar features."
        except Exception as e:
            self.calendar_error = f"Calendar init failed: {e}"

        kanban_path = self.base_dir / "projects" / "master"
        self.kanban = KanbanBoard(str(kanban_path))
        self.project_manager = ProjectManager(str(self.base_dir))

        self.message_bus = MessageBus(str(self.base_dir))
        self.active_project = None
        self._last_inbox_poll = 0.0

        try:
            from core.background_workers import start_manager_poller
            start_manager_poller(str(self.base_dir), str(self.config_dir))
        except Exception:
            pass

        # Initialize AgentRunner for conversational responses
        self._agent_runner = None
        try:
            from core.agent_runner import AgentRunner
            self._agent_runner = AgentRunner(str(self.config_dir))
        except Exception:
            pass  # LLM not available; fall back to text-only

        # Initialize memory
        self.memory = AgentMemory(str(self.base_dir))

    def _load_settings(self):
        """Load settings from settings.yaml."""
        import yaml
        settings_path = self.config_dir / "settings.yaml"
        if settings_path.exists():
            with open(settings_path) as f:
                return yaml.safe_load(f)
        return {}

    # ── SYSTEM PROMPT ───────────────────────────────────────────

    def _get_system_prompt(self):
        """Get the system prompt for CoS from config."""
        if self._agent_runner:
            return self._agent_runner.get_system_prompt("chief-of-staff")
        return "You are the Chief of Staff. Help the founder with calendar, tasks, and delegation."

    # ── CONVERSATIONAL CHAT ─────────────────────────────────────

    def _chat_response(self, user_message):
        """
        Use the LLM to generate a conversational response.
        Falls back to a simple message if no LLM is available.
        """
        if not self._agent_runner or not self._agent_runner.client:
            return None  # No LLM available

        # Build context about current state
        all_tasks = self.kanban.get_all_tasks()
        in_progress = [t for t in all_tasks if t.get("column") == "in-progress"]
        to_do = [t for t in all_tasks if t.get("column") == "to-do"]
        review = [t for t in all_tasks if t.get("column") == "review"]

        context_parts = []
        context_parts.append(f"Today's date: {datetime.now(timezone.utc).strftime('%Y-%m-%d')}")

        if self.calendar:
            try:
                events = self.calendar.get_today_events()
                if events and not all("error" in e for e in events):
                    context_parts.append("Today's calendar:")
                    for e in events:
                        if "error" not in e:
                            context_parts.append(f"  - {e['start']} - {e['end']}: {e['summary']}")
                else:
                    context_parts.append("No events on today's calendar.")
            except Exception:
                context_parts.append("Calendar not available.")
        else:
            context_parts.append("Calendar not configured.")

        context_parts.append(f"\nKanban tasks:")
        context_parts.append(f"  In progress: {len(in_progress)}")
        context_parts.append(f"  To do: {len(to_do)}")
        context_parts.append(f"  Review: {len(review)}")

        if to_do:
            context_parts.append("\nTop to-do items:")
            for t in sorted(to_do, key=lambda x: x.get("priority_value", 2), reverse=True)[:5]:
                context_parts.append(f"  - [{t['id'][:8]}] {t['title']}")

        context_parts.append(
            "\nYou are a conversational Chief of Staff. "
            "Be natural, helpful, and concise. "
            "You can chat, advise, and also handle commands like scheduling, "
            "tasks, briefings, and delegating work. "
            "If the user asks to schedule, add tasks, move tasks, or get a briefing, "
            "you can do that directly. "
            "Keep responses warm but professional — like a capable employee, not a menu."
        )

        # Inject memory context so the LLM remembers past exchanges
        mem_context = self.memory.format_context(n=10)
        if mem_context:
            context_parts.append(f"\n{mem_context}")

        context_text = "\n".join(context_parts)

        try:
            response = self._agent_runner.run_agent(
                "chief-of-staff",
                f"{context_text}\n\nUser says: {user_message}",
                max_tokens=1024
            )
            return response
        except Exception:
            return None

    # ── NATURAL LANGUAGE PARSING ───────────────────────────────

    def parse_intent(self, message):
        """
        Parse the Founder's natural language into a structured intent.
        Only returns a structured intent if the message clearly matches
        a known command pattern. Otherwise returns 'general' so the LLM
        handles it conversationally.
        """
        msg_lower = message.lower().strip()

        # Only match very clear command patterns — everything else goes to chat
        if any(kw in msg_lower for kw in ["schedule a meeting", "schedule a call", "book a meeting", "set up a meeting", "set up a call"]):
            return self._parse_schedule_intent(message)

        if any(kw in msg_lower for kw in ["cancel my", "cancel the", "delete my", "remove the"]):
            return self._parse_cancel_intent(message)

        if any(kw in msg_lower for kw in ["add task", "new task", "add to my list"]):
            return self._parse_add_task_intent(message)

        if any(kw in msg_lower for kw in ["mark as done", "move to done", "move to in progress", "start working on task"]):
            return self._parse_move_task_intent(message)

        if any(kw in msg_lower for kw in ["good morning", "morning briefing", "what's my day", "whats my day", "today's plan", "today plan"]):
            return {"intent": "morning_briefing", "raw": message}

        if any(kw in msg_lower for kw in ["what's on", "whats on", "my schedule", "my calendar", "what do i have"]):
            return self._parse_calendar_query_intent(message)

        if any(kw in msg_lower for kw in ["free time", "free slot", "when am i free", "available slots"]):
            return self._parse_free_slots_intent(message)

        if any(kw in msg_lower for kw in ["what projects", "list projects", "show projects", "all projects"]):
            return self._parse_list_projects_intent(message)

        if any(kw in msg_lower for kw in ["delete project", "remove project", "clear project", "clear them", "delete them", "remove them"]):
            return self._parse_delete_project_intent(message)

        if any(kw in msg_lower for kw in ["update project", "rename project", "change project", "edit project"]):
            return self._parse_update_project_intent(message)

        if any(kw in msg_lower for kw in ["create project", "new project", "start project"]):
            return self._parse_create_project_intent(message)

        if any(kw in msg_lower for kw in ["blocker", "stuck", "issue", "problem", "error"]):
            return self._parse_blocker_intent(message)

        if any(kw in msg_lower for kw in ["build a", "develop a", "fix the", "deploy the", "create a feature", "delegate"]):
            return self._parse_work_intent(message)

        # Default: conversational — let the LLM handle it
        return {"intent": "general", "raw": message}

    def _parse_schedule_intent(self, message):
        """Extract scheduling details from message."""
        import re
        result = {"intent": "schedule_meeting", "entities": {}, "raw": message}
        time_match = re.search(r'(\d{1,2})(:\d{2})?\s*(am|pm|AM|PM)?', message)
        if time_match:
            hour = int(time_match.group(1))
            minute = int(time_match.group(2)[1:]) if time_match.group(2) else 0
            ampm = time_match.group(3)
            if ampm and ampm.lower() == "pm" and hour != 12:
                hour += 12
            elif ampm and ampm.lower() == "am" and hour == 12:
                hour = 0
            result["entities"]["time"] = f"{hour:02d}:{minute:02d}"
        date_match = re.search(r'(\d{4}-\d{2}-\d{2})', message)
        if date_match:
            result["entities"]["date"] = date_match.group(1)
        msg_lower = message.lower()
        if "tomorrow" in msg_lower:
            tomorrow = datetime.now(timezone.utc) + timedelta(days=1)
            result["entities"]["date"] = tomorrow.strftime("%Y-%m-%d")
        elif "today" in msg_lower:
            result["entities"]["date"] = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        title_match = re.search(r'(?:for|called|titled|about|re)\s+([^.!?\\n]+)', message, re.I)
        if title_match:
            result["entities"]["title"] = title_match.group(1).strip()
        return result

    def _parse_cancel_intent(self, message):
        return {"intent": "cancel_event", "entities": {}, "raw": message}

    def _parse_calendar_query_intent(self, message):
        msg_lower = message.lower()
        if "today" in msg_lower:
            return {"intent": "calendar_today", "raw": message}
        elif "week" in msg_lower:
            return {"intent": "calendar_week", "raw": message}
        elif "tomorrow" in msg_lower:
            return {"intent": "calendar_tomorrow", "raw": message}
        return {"intent": "calendar_week", "raw": message}

    def _parse_add_task_intent(self, message):
        result = {"intent": "add_task", "entities": {}, "raw": message}
        task_text = message
        for kw in ["add task", "new task", "todo:", "to-do:", "add to my list"]:
            idx = task_text.lower().find(kw)
            if idx != -1:
                task_text = task_text[idx + len(kw):].strip()
        task_text = task_text.lstrip(":- \t")
        result["entities"]["title"] = task_text.strip(" .!?") or task_text.strip()
        return result

    def _parse_move_task_intent(self, message):
        result = {"intent": "move_task", "raw": message}
        msg_lower = message.lower()
        if "done" in msg_lower or "complete" in msg_lower or "finish" in msg_lower:
            result["entities"] = {"target_column": "done"}
        elif "in progress" in msg_lower or "start" in msg_lower:
            result["entities"] = {"target_column": "in-progress"}
        elif "review" in msg_lower:
            result["entities"] = {"target_column": "review"}
        return result

    def _parse_work_intent(self, message):
        return {
            "intent": "delegate_to_manager",
            "entities": {"message": message},
            "raw": message
        }

    def _parse_create_project_intent(self, message):
        """Parse a new project creation request."""
        import re
        result = {"intent": "create_project", "entities": {}, "raw": message}
        name_match = re.search(r'(?:create|start|new) project\s+["\']?([A-Za-z0-9_-]+)["\']?', message, re.I)
        if name_match:
            result["entities"]["project_name"] = name_match.group(1)
        else:
            # fallback: use the last word-ish token after 'project'
            fallback = re.search(r"project\s+([A-Za-z0-9_-]+)", message, re.I)
            if fallback:
                result["entities"]["project_name"] = fallback.group(1)
        result["entities"]["client_name"] = "Founder"
        result["entities"]["requirements"] = message
        return result

    def _parse_free_slots_intent(self, message):
        import re
        result = {"intent": "free_slots", "raw": message}
        date_match = re.search(r'(\d{4}-\d{2}-\d{2})', message)
        if date_match:
            result["entities"] = {"date": date_match.group(1)}
        elif "tomorrow" in message.lower():
            tomorrow = datetime.now(timezone.utc) + timedelta(days=1)
            result["entities"] = {"date": tomorrow.strftime("%Y-%m-%d")}
        else:
            result["entities"] = {"date": datetime.now(timezone.utc).strftime("%Y-%m-%d")}
        return result

    def _parse_list_projects_intent(self, message):
        return {"intent": "list_projects", "raw": message}

    def _parse_delete_project_intent(self, message):
        import re
        result = {"intent": "delete_project", "entities": {}, "raw": message}
        if any(kw in message.lower() for kw in ["all projects", "everything", "them", "all of them"]):
            result["entities"]["all_projects"] = True
            return result
        match = re.search(r'(?:delete|remove|clear)\s+(?:project\s+)?["\']?([A-Za-z0-9_-]+)["\']?', message, re.I)
        if match:
            result["entities"]["project_name"] = match.group(1)
        return result

    def _parse_update_project_intent(self, message):
        import re
        result = {"intent": "update_project", "entities": {}, "raw": message}
        name_match = re.search(r'(?:update|rename|change|edit)\s+(?:project\s+)?["\']?([A-Za-z0-9_-]+)["\']?', message, re.I)
        if name_match:
            result["entities"]["project_name"] = name_match.group(1)
        rename_match = re.search(r'(?:to|as)\s+["\']?([A-Za-z0-9_-]+)["\']?$', message, re.I)
        if rename_match:
            result["entities"]["new_name"] = rename_match.group(1)
        return result

    def _parse_blocker_intent(self, message):
        return {"intent": "report_blocker", "entities": {"message": message}, "raw": message}

    # ── ACTION HANDLERS ────────────────────────────────────────

    def handle_intent(self, intent):
        """Route the parsed intent to the appropriate handler."""
        action = intent.get("intent")

        # For general/conversational intents, use the LLM
        if action == "general":
            return self._handle_general(intent)

        handlers = {
            "schedule_meeting": self._handle_schedule,
            "cancel_event": self._handle_cancel,
            "calendar_today": self._handle_calendar_today,
            "calendar_tomorrow": self._handle_calendar_tomorrow,
            "calendar_week": self._handle_calendar_week,
            "add_task": self._handle_add_task,
            "move_task": self._handle_move_task,
            "morning_briefing": self._handle_morning_briefing,
            "free_slots": self._handle_free_slots,
            "delegate_to_manager": self._handle_delegate,
            "report_blocker": self._handle_report_blocker,
            "create_project": self._handle_create_project,
            "list_projects": self._handle_list_projects,
            "delete_project": self._handle_delete_project,
            "update_project": self._handle_update_project,
        }

        handler = handlers.get(action, self._handle_general)
        return handler(intent)

    def _handle_schedule(self, intent):
        """Schedule a meeting/event."""
        if not self.calendar:
            return {"status": "error", "message": f"Calendar not available. {self.calendar_error or 'Set up Google OAuth credentials first.'}"}
        entities = intent.get("entities", {})
        title = entities.get("title", "Meeting")
        date = entities.get("date", datetime.now(timezone.utc).strftime("%Y-%m-%d"))
        time_str = entities.get("time", "10:00")
        start_time = f"{date}T{time_str}:00+00:00"
        start_dt = datetime.fromisoformat(start_time)
        end_dt = start_dt + timedelta(hours=1)
        conflicts = self.calendar.check_conflicts(start_time, end_dt.isoformat())
        if conflicts:
            conflict_list = "\n".join(
                f"  - {c['summary']} ({c['start']} to {c['end']})"
                for c in conflicts if "error" not in c
            )
            return {
                "status": "conflict",
                "message": f"WARNING: Scheduling conflict detected!\n{conflict_list}\n\nDo you want to schedule anyway? (say 'yes' to confirm)"
            }
        result = self.calendar.create_event(summary=title, start_time=start_time)
        if "error" in result:
            return {"status": "error", "message": f"Could not create event: {result['error']}"}
        return {"status": "success", "message": f"Scheduled '{title}' on {date} at {time_str} UTC", "event": result}

    def _handle_cancel(self, intent):
        """Cancel an event — show upcoming and ask which one."""
        if not self.calendar:
            return {"status": "error", "message": f"Calendar not available. {self.calendar_error or 'Set up Google OAuth credentials first.'}"}
        events = self.calendar.list_events(days_ahead=14)
        if not events or all("error" in e for e in events):
            return {"status": "info", "message": "No upcoming events found."}
        event_list = "\n".join(
            f"  [{e['id'][:8]}] {e['summary']} — {e['start']}"
            for e in events if "error" not in e
        )
        return {
            "status": "needs_input",
            "message": f"Which event do you want to cancel?\n{event_list}\n\n(Type the event ID or 'cancel' to go back)"
        }

    def _handle_calendar_today(self, intent):
        """Show today's schedule."""
        if not self.calendar:
            return {"status": "error", "message": f"Calendar not available. {self.calendar_error or 'Set up Google OAuth credentials first.'}"}
        events = self.calendar.get_today_events()
        if not events or all("error" in e for e in events):
            return {"status": "success", "message": "No events today. Clear day!"}
        lines = ["TODAY'S SCHEDULE", "=" * 40]
        for e in events:
            if "error" in e:
                continue
            lines.append(f"  {e['start']} - {e['end']}  {e['summary']}")
        return {"status": "success", "message": "\n".join(lines)}

    def _handle_calendar_tomorrow(self, intent):
        """Show tomorrow's schedule."""
        if not self.calendar:
            return {"status": "error", "message": f"Calendar not available. {self.calendar_error or 'Set up Google OAuth credentials first.'}"}
        tomorrow = datetime.now(timezone.utc) + timedelta(days=1)
        events = self.calendar.get_week_overview(tomorrow.strftime("%Y-%m-%d"))
        tomorrow_str = tomorrow.strftime("%Y-%m-%d")
        day_events = events.get(tomorrow_str, {}).get("events", [])
        if not day_events:
            return {"status": "success", "message": f"No events tomorrow ({tomorrow_str}). Free day!"}
        lines = [f"TOMORROW'S SCHEDULE ({tomorrow_str})", "=" * 40]
        for e in day_events:
            if "error" in e:
                continue
            lines.append(f"  {e['start']} - {e['end']}  {e['summary']}")
        return {"status": "success", "message": "\n".join(lines)}

    def _handle_calendar_week(self, intent):
        """Show this week's schedule."""
        if not self.calendar:
            return {"status": "error", "message": f"Calendar not available. {self.calendar_error or 'Set up Google OAuth credentials first.'}"}
        overview = self.calendar.get_week_overview()
        lines = ["THIS WEEK'S SCHEDULE", "=" * 40]
        for date_str, day_info in overview.items():
            day_name = day_info["day_name"]
            events = day_info["events"]
            lines.append(f"\n  {day_name}, {date_str}")
            lines.append("  " + "-" * 30)
            if events:
                for e in events:
                    if "error" in e:
                        continue
                    lines.append(f"    {e['start']} - {e['end']}  {e['summary']}")
            else:
                lines.append("    (no events)")
        return {"status": "success", "message": "\n".join(lines)}

    def _handle_add_task(self, intent):
        """Add a task to the kanban board."""
        entities = intent.get("entities", {})
        title = entities.get("title", "Untitled task")
        task = self.kanban.add_task(title=title, column="to-do", priority="medium")
        if "error" in task:
            return {"status": "error", "message": f"Could not add task: {task['error']}"}
        return {"status": "success", "message": f"Task added: '{title}' (ID: {task['id'][:8]})", "task": task}

    def _handle_move_task(self, intent):
        """Move a task to a different column."""
        entities = intent.get("entities", {})
        target = entities.get("target_column", "done")
        all_tasks = self.kanban.get_all_tasks()
        active = [t for t in all_tasks if t.get("column") not in ["done"]]
        if not active:
            return {"status": "info", "message": "No active tasks to move."}
        task_list = "\n".join(
            f"  [{t['id'][:8]}] {t['title']} (currently: {t['column']})"
            for t in active
        )
        return {
            "status": "needs_input",
            "message": f"Which task do you want to move to '{target}'?\n{task_list}\n\n(Type the task ID)"
        }

    def _handle_morning_briefing(self, intent):
        """Generate a morning briefing: calendar + tasks + priorities."""
        lines = ["GOOD MORNING! HERE'S YOUR BRIEFING", "=" * 45]
        if self.calendar:
            events = self.calendar.get_today_events()
        else:
            events = None
        lines.append("\n  TODAY'S SCHEDULE:")
        lines.append("  " + "-" * 30)
        if self.calendar and events and not all("error" in e for e in events):
            for e in events:
                if "error" in e:
                    continue
                lines.append(f"    {e['start']} - {e['end']}  {e['summary']}")
        else:
            lines.append("    No events today.")
        all_tasks = self.kanban.get_all_tasks()
        in_progress = [t for t in all_tasks if t.get("column") == "in-progress"]
        to_do = [t for t in all_tasks if t.get("column") == "to-do"]
        review = [t for t in all_tasks if t.get("column") == "review"]
        lines.append("\n  TASKS IN PROGRESS:")
        lines.append("  " + "-" * 30)
        if in_progress:
            for t in in_progress:
                lines.append(f"    [{t['id'][:8]}] {t['title']} ({t.get('priority', 'medium')})")
        else:
            lines.append("    Nothing in progress.")
        lines.append("\n  TO DO:")
        lines.append("  " + "-" * 30)
        if to_do:
            seen_titles = set()
            for t in sorted(to_do, key=lambda x: x.get("priority_value", 2), reverse=True):
                title_key = t['title'].strip().lower()
                if title_key in seen_titles:
                    continue
                seen_titles.add(title_key)
                lines.append(f"    [{t['id'][:8]}] {t['title']} ({t.get('priority', 'medium')})")
        else:
            lines.append("    No pending tasks.")
        if review:
            lines.append("\n  IN REVIEW:")
            lines.append("  " + "-" * 30)
            for t in review:
                lines.append(f"    [{t['id'][:8]}] {t['title']}")
        overdue = self.kanban.get_overdue_tasks()
        if overdue:
            lines.append("\n  OVERDUE TASKS:")
            lines.append("  " + "-" * 30)
            for t in overdue:
                lines.append(f"    [{t['id'][:8]}] {t['title']} (due: {t.get('due_date', 'unknown')})")
        lines.append("\n" + "=" * 45)
        return {"status": "success", "message": "\n".join(lines)}

    def _handle_free_slots(self, intent):
        """Find free time slots."""
        if not self.calendar:
            return {"status": "error", "message": f"Calendar not available. {self.calendar_error or 'Set up Google OAuth credentials first.'}"}
        entities = intent.get("entities", {})
        date = entities.get("date", datetime.now(timezone.utc).strftime("%Y-%m-%d"))
        slots = self.calendar.find_free_slots(date)
        if not slots or all("error" in s for s in slots):
            return {"status": "info", "message": f"No free slots found on {date}."}
        lines = [f"FREE SLOTS ON {date}", "=" * 40]
        for s in slots:
            if "error" in s:
                continue
            lines.append(f"  {s['start']} to {s['end']} ({s['duration_minutes']:.0f} min)")
        return {"status": "success", "message": "\n".join(lines)}

    def _handle_list_projects(self, intent):
        projects = self.project_manager.list_projects()
        if not projects:
            return {"status": "success", "message": "No projects currently tracked.", "projects": []}
        lines = ["CURRENT PROJECTS", "=" * 30]
        for project in projects:
            lines.append(f"- {project.get('name', 'unnamed')} ({project.get('status', 'unknown')})")
        return {"status": "success", "message": "\n".join(lines), "projects": projects}

    def _handle_delete_project(self, intent):
        entities = intent.get("entities", {})
        if entities.get("all_projects"):
            projects = self.project_manager.list_projects()
            deleted = []
            for project in projects:
                name = project.get("name")
                if not name:
                    continue
                success, _ = self.project_manager.delete_project(name)
                if success:
                    deleted.append(name)
            return {"status": "success", "message": f"Deleted projects: {', '.join(deleted) if deleted else 'none'}", "deleted": deleted}

        project_name = entities.get("project_name")
        if not project_name:
            projects = self.project_manager.list_projects()
            if len(projects) == 1:
                project_name = projects[0].get("name")
            else:
                return {"status": "error", "message": "Please specify which project to delete."}

        success, result = self.project_manager.delete_project(project_name)
        if not success:
            return {"status": "error", "message": result}
        return {"status": "success", "message": result, "project_name": project_name}

    def _handle_update_project(self, intent):
        entities = intent.get("entities", {})
        project_name = entities.get("project_name")
        if not project_name:
            return {"status": "error", "message": "Please specify which project to update."}
        updates = {}
        if entities.get("new_name"):
            updates["name"] = entities["new_name"]
        success, result = self.project_manager.update_project(project_name, **updates)
        if not success:
            return {"status": "error", "message": result}
        return {"status": "success", "message": result, "project_name": updates.get("name", project_name)}

    def _handle_create_project(self, intent):
        """Create a new project record and forward the brief to Manager."""
        entities = intent.get("entities", {})
        raw = intent.get("raw", "")
        project_name = entities.get("project_name")
        if not project_name:
            # try a simple fallback
            import re
            m = re.search(r'project\s+["\']?([A-Za-z0-9_-]+)["\']?', raw, re.I)
            project_name = m.group(1) if m else "untitled-project"
        client_name = entities.get("client_name", "Founder")
        requirements = entities.get("requirements", raw)
        success, result = self.project_manager.create_project(project_name, client_name, requirements)
        if not success:
            return {"status": "error", "message": result}

        # Let Manager know this project exists
        self.message_bus.send(
            from_agent="chief-of-staff",
            to_agent="manager",
            msg_type="task-assignment",
            phase="created",
            content={
                "project_name": project_name,
                "client_name": client_name,
                "requirements": requirements,
                "source": "chief-of-staff",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            },
            requires_action=True,
        )
        return {
            "status": "success",
            "message": f"Project '{project_name}' created and sent to Manager.",
            "project_name": project_name,
            "project_path": str(self.project_manager.get_project_path(project_name)),
            "workspace_path": str(self.project_manager.get_workspace_path(project_name)),
            "message_to_manager": True,
        }

    def _handle_report_blocker(self, intent):
        entities = intent.get("entities", {})
        message = entities.get("message", intent.get("raw", ""))
        severity = entities.get("severity", "high")
        project = entities.get("project_name")
        content = {
            "message": message,
            "severity": severity,
            "project": project,
            "source": "chief-of-staff",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        self.message_bus.send(
            from_agent="manager",
            to_agent="chief-of-staff",
            msg_type="agent-alert",
            phase="blocker",
            content=content,
            requires_action=False,
        )
        return {
            "status": "success",
            "message": "Blocker sent to Chief of Staff for review.",
            "message_id": content["timestamp"],
        }

    def _handle_delegate(self, intent):
        """Delegate a work task to the Manager via message bus."""
        message = intent.get("entities", {}).get("message", intent.get("raw", ""))
        self.message_bus.send(
            from_agent="chief-of-staff",
            to_agent="manager",
            msg_type="task-assignment",
            phase="new-task",
            content={
                "from_founder": message,
                "routed_by": "chief-of-staff",
                "timestamp": datetime.now(timezone.utc).isoformat()
            },
            requires_action=True
        )
        return {
            "status": "success",
            "message": f"Task sent to Manager: \"{message}\"\nThe Manager will coordinate with the development team and report back."
        }

    def _handle_general(self, intent):
        """
        Handle conversational input via LLM.
        Falls back to a helpful text response if LLM is not available.
        """
        raw = intent.get("raw", "")

        # Try LLM first
        llm_response = self._chat_response(raw)
        if llm_response:
            return {"status": "success", "message": llm_response}

        # Fallback: simple conversational text
        return {
            "status": "success",
            "message": f"Hi! I'm your Chief of Staff. I can help with:\n"
                       f"  - Calendar: 'What's on today?', 'Schedule a meeting tomorrow at 2 PM'\n"
                       f"  - Tasks: 'Add task: review QA report', 'Mark task abc123 as done'\n"
                       f"  - Briefing: 'Good morning' for your daily briefing\n"
                       f"  - Work: 'Build a feature for client X' to delegate to the team\n"
                       f"Just talk to me naturally!"
        }

    # ── MAIN PROCESSING LOOP ──────────────────────────────────

    def process_message(self, message):
        """
        Main entry point: parse intent, handle it, return response.
        Clear commands are handled directly; everything else goes to LLM chat.
        """
        intent = self.parse_intent(message)
        result = self.handle_intent(intent)

        # Persist exchange to memory
        response_text = ""
        if isinstance(result, dict):
            response_text = result.get("message", str(result))
        else:
            response_text = str(result)
        intent_name = intent.get("intent", "chat")
        self.memory.append(role="user", message=message, intent=intent_name)
        self.memory.append(role="assistant", message=response_text,
                           intent=intent_name,
                           summary=response_text[:120])
        return result
