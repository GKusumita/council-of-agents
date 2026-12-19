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

import re
from datetime import datetime, timedelta
from pathlib import Path

from core.context import project_context
from core.local_time import local_now, local_zone
from core.message_bus import MessageBus
from core.runtime_paths import CouncilError

# Import memory
from core.memory import AgentMemory

# Import kanban
from core.kanban import KanbanBoard
from core.project_manager import ProjectManager

PROJECT_NAME = r"""(?:["'](?=[A-Za-z0-9_-]+["']))?([A-Za-z0-9][A-Za-z0-9_-]{0,127})["']?"""
CREATE_PROJECT = r"(?:(?:create|start) (?:a )?(?:new )?|new )project\b"
TASK_ID = r"[0-9a-f]{6,32}"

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
            with open(settings_path, encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
        return {}

    # ── SYSTEM PROMPT ───────────────────────────────────────────

    def _get_system_prompt(self):
        """Get the system prompt for CoS from config."""
        if self._agent_runner:
            return self._agent_runner.get_system_prompt("chief-of-staff")
        return "You are the Chief of Staff. Help the founder with calendar, tasks, and delegation."

    # ── CONVERSATIONAL CHAT ─────────────────────────────────────

    def _chat_response(self, user_message, project_id=None):
        """
        Use the LLM to generate a conversational response.
        Falls back to a simple message if no LLM is available.
        """
        if not self._agent_runner or not self._agent_runner.client:
            return None  # No LLM available
        if project_id:
            context = project_context(self.project_manager.state, project_id, user_message)
            return self._agent_runner.run_agent("chief-of-staff", user_message, context=context, max_tokens=1024)

        # Build context about current state
        all_tasks = self.kanban.get_all_tasks()
        in_progress = [t for t in all_tasks if t.get("column") == "in-progress"]
        to_do = [t for t in all_tasks if t.get("column") == "to-do"]
        review = [t for t in all_tasks if t.get("column") == "review"]

        context_parts = []
        context_parts.append(f"Today's date: {local_now().strftime('%Y-%m-%d')}")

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

        return self._agent_runner.run_agent(
            "chief-of-staff",
            f"{context_text}\n\nUser says: {user_message}",
            max_tokens=1024
        )

    # ── NATURAL LANGUAGE PARSING ───────────────────────────────

    def parse_intent(self, message):
        """
        Parse the Founder's natural language into a structured intent.
        Only returns a structured intent if the message clearly matches
        a known command pattern. Otherwise returns 'general' so the LLM
        handles it conversationally.
        """
        command = re.sub(r"^(?:(?:can|could|would) you\s+)?(?:please\s+)?", "", message.strip(), flags=re.I)
        msg_lower = command.lower()

        # Match the command first. Keywords inside a brief or task title are data.
        if re.match(CREATE_PROJECT, msg_lower):
            return self._parse_create_project_intent(command)
        if re.match(r"(?:delegate|build|develop|fix|deploy|create a feature|send to (?:the )?manager)\b", msg_lower):
            return self._parse_work_intent(command)
        if re.match(r"(?:add (?:a )?task|new task|add to my list)\b|to-?do:", msg_lower):
            return self._parse_add_task_intent(command)
        if re.match(r"(?:mark (?:task|as)|move (?:task|to)|start working on task)\b", msg_lower):
            return self._parse_move_task_intent(command)
        if re.fullmatch(r"(?:(?:list|show)(?: my| all)? |what )?tasks(?: are in progress)?[.?!]?", msg_lower):
            return {"intent": "list_tasks", "raw": command}
        if re.match(r"(?:delete|remove|clear|archive)\s+(?:project\b|them\b|all projects\b)", msg_lower):
            return self._parse_delete_project_intent(command)
        if re.match(r"(?:update|rename|change|edit) project\b", msg_lower):
            return self._parse_update_project_intent(command)
        if re.match(r"(?:(?:report|log) (?:a )?)?(?:blocker|issue|problem|error|stuck)\b", msg_lower):
            return self._parse_blocker_intent(command)
        detail = re.fullmatch(
            rf"(?:show project|project status|status (?:of |for )?project|project)\s+{PROJECT_NAME}(?: status)?[.?!]?",
            command, re.I)
        if detail:
            return {"intent": "show_project", "entities": {"project_name": detail[1]}, "raw": command}
        if msg_lower == "projects" or any(kw in msg_lower for kw in ["what projects", "list projects", "show projects", "all projects"]):
            return self._parse_list_projects_intent(command)
        if re.match(r"(?:schedule|book|set up) a (?:meeting|call)\b", msg_lower):
            return self._parse_schedule_intent(command)
        if re.match(r"(?:cancel|delete|remove) (?:my|the)\b", msg_lower):
            return self._parse_cancel_intent(command)

        if any(kw in msg_lower for kw in ["good morning", "morning briefing", "what's my day", "whats my day", "today's plan", "today plan"]):
            return {"intent": "morning_briefing", "raw": message}

        if any(kw in msg_lower for kw in ["what's on", "whats on", "my schedule", "my calendar", "what do i have"]):
            return self._parse_calendar_query_intent(message)

        if any(kw in msg_lower for kw in ["free time", "free slot", "when am i free", "available slots"]):
            return self._parse_free_slots_intent(message)

        # Default: conversational — let the LLM handle it
        return {"intent": "general", "raw": message}

    def _parse_schedule_intent(self, message):
        """Extract scheduling details from message."""
        result = {"intent": "schedule_meeting", "entities": {}, "raw": message}
        time_match = re.search(r'(?<![\w-])(\d{1,2})(:\d{2})?\s*(am|pm)?(?![\w-])', message, re.I)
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
            tomorrow = local_now() + timedelta(days=1)
            result["entities"]["date"] = tomorrow.strftime("%Y-%m-%d")
        elif "today" in msg_lower:
            result["entities"]["date"] = local_now().strftime("%Y-%m-%d")
        title_match = re.search(r'\b(?:for|called|titled|about|re)\s+([^.!?\n]+)', message, re.I)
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
        title = re.sub(r"^(?:add (?:a )?task|new task|add to my list|to-?do:)[:\s-]*", "", message, flags=re.I)
        return {"intent": "add_task", "entities": {"title": title}, "raw": message}

    def _parse_move_task_intent(self, message):
        match = re.fullmatch(
            rf"(?:mark|move)(?: task)?(?: ({TASK_ID}))? (?:as |to )?(done|complete|in[- ]progress|review|to[- ]do)[.!]?",
            message.lower())
        if match:
            column = match[2].replace(" ", "-").replace("complete", "done")
            entities = {"target_column": column, "task_id": match[1]}
        else:
            start = re.fullmatch(rf"start working on task(?: ({TASK_ID}))?[.!]?", message.lower())
            entities = {"target_column": "in-progress", "task_id": start[1]} if start else {}
        return {"intent": "move_task", "entities": entities, "raw": message}

    def _parse_work_intent(self, message):
        prefix = re.fullmatch(
            rf"(?:delegate(?: to (?:the )?manager)?|send to (?:the )?manager)\s+"
            rf"(?:(?:for|on|to) )?(?:project )?{PROJECT_NAME}\s*[:–—]\s*(.*)",
            message, re.I | re.S)
        if prefix:
            entities = {"project_name": prefix[1], "message": prefix[2].strip()}
        elif re.fullmatch(rf"(?:delegate|send to (?:the )?manager)(?: (?:to|for))? project {PROJECT_NAME}[.!]?", message, re.I):
            entities = {}
        else:
            entities = {"project_name": self._project_reference(message), "message": message}
        return {"intent": "delegate_to_manager", "entities": entities, "raw": message}

    @staticmethod
    def _project_reference(message):
        names = re.findall(rf"\bproject\s+{PROJECT_NAME}(?=\s|[,!?;:]|\.?$)", message, re.I)
        return names[0] if len(names) == 1 else None

    def _parse_create_project_intent(self, message):
        """Parse a new project creation request."""
        result = {"intent": "create_project", "entities": {}, "raw": message}
        match = re.fullmatch(
            rf"{CREATE_PROJECT}\s+(?:(?:named|called)\s+)?{PROJECT_NAME}(?=\s|[:–—]|\.?$)(.*)",
            message, re.I | re.S)
        if not match or match[1].lower() in ("named", "called", "for"):
            return result
        rest = match[2].strip()
        client = re.fullmatch(r"for client ([^:\n]+)(?::\s*(.*))?", rest, re.I | re.S)
        if not client:
            client = re.fullmatch(r"for ([^:\n]+):\s*(.*)", rest, re.I | re.S)
        rest = re.sub(r"^(?:[:–—]|- )\s*", "", rest)
        result["entities"] = {
            "project_name": match[1],
            "client_name": client[1].strip(" \"'") if client else "Founder",
            "requirements": (client[2] or "").strip() if client else ("" if rest == "." else rest),
        }
        return result

    def _parse_free_slots_intent(self, message):
        result = {"intent": "free_slots", "raw": message}
        date_match = re.search(r'(\d{4}-\d{2}-\d{2})', message)
        if date_match:
            result["entities"] = {"date": date_match.group(1)}
        elif "tomorrow" in message.lower():
            tomorrow = local_now() + timedelta(days=1)
            result["entities"] = {"date": tomorrow.strftime("%Y-%m-%d")}
        else:
            result["entities"] = {"date": local_now().strftime("%Y-%m-%d")}
        return result

    def _parse_list_projects_intent(self, message):
        return {"intent": "list_projects", "raw": message}

    def _parse_delete_project_intent(self, message):
        result = {"intent": "delete_project", "entities": {}, "raw": message}
        match = re.fullmatch(rf"(?:delete|remove|clear|archive)\s+project\s+{PROJECT_NAME}[.!]?", message, re.I)
        if match:
            result["entities"]["project_name"] = match.group(1)
        return result

    def _parse_update_project_intent(self, message):
        result = {"intent": "update_project", "entities": {}, "raw": message}
        rename = re.fullmatch(
            rf"(?:update|rename|change|edit) project {PROJECT_NAME} (?:to|as) {PROJECT_NAME}[.!]?", message, re.I)
        if rename:
            result["entities"] = {"project_name": rename[1], "new_name": rename[2]}
        return result

    def _parse_blocker_intent(self, message):
        match = re.search(rf"\bproject\s+{PROJECT_NAME}\s*:\s*(.+)", message, re.I | re.S)
        entities = {"project_name": match[1], "message": match[2]} if match else {"message": message}
        return {"intent": "report_blocker", "entities": entities, "raw": message}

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
            "list_tasks": self._handle_list_tasks,
            "morning_briefing": self._handle_morning_briefing,
            "free_slots": self._handle_free_slots,
            "delegate_to_manager": self._handle_delegate,
            "report_blocker": self._handle_report_blocker,
            "create_project": self._handle_create_project,
            "list_projects": self._handle_list_projects,
            "show_project": self._handle_show_project,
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
        date = entities.get("date", local_now().strftime("%Y-%m-%d"))
        time_str = entities.get("time")
        if not time_str:
            return {"status": "needs_input", "message": "Include a time, for example 'schedule a meeting tomorrow at 2 PM'."}
        try:
            start_dt = datetime.fromisoformat(f"{date}T{time_str}:00").replace(tzinfo=local_zone())
        except ValueError:
            return {"status": "error", "message": "Please check the meeting date and time."}
        start_time = start_dt.isoformat()
        end_dt = start_dt + timedelta(hours=1)
        conflicts = self.calendar.check_conflicts(start_time, end_dt.isoformat())
        if conflicts:
            if any("error" in c for c in conflicts):
                return {"status": "error", "message": "Could not check calendar availability. Nothing was scheduled."}
            conflict_list = "\n".join(
                f"  - {c['summary']} ({c['start']} to {c['end']})"
                for c in conflicts if "error" not in c
            )
            return {
                "status": "conflict",
                "message": f"Scheduling conflict detected\n{conflict_list}\n\nNothing was scheduled. Please choose another time."
            }
        result = self.calendar.create_event(summary=title, start_time=start_time)
        if "error" in result:
            return {"status": "error", "message": f"Could not create event: {result['error']}"}
        return {"status": "success", "message": f"Scheduled '{title}' on {date} at {time_str} {local_zone()}", "event": result}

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
            "status": "info",
            "message": f"Upcoming events\n{event_list}\n\nUse Google Calendar to cancel an event. No changes made."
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
        tomorrow = local_now() + timedelta(days=1)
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
        target = entities.get("target_column")
        if not target:
            return {"status": "needs_input", "message": "Use 'move task <ID> to done' or 'move task <ID> to in progress'."}
        all_tasks = self.kanban.get_all_tasks()
        prefix = entities.get("task_id")
        if prefix:
            matches = [t for t in all_tasks if t["id"].lower().startswith(prefix.lower())]
            if not matches:
                return {"status": "error", "message": "Task not found. Use 'list tasks' to check its ID."}
            if len(matches) != 1:
                return {"status": "needs_input", "message": "More than one task matches. Use a longer ID.",
                        "target_column": target}
            task = self.kanban.move_task(matches[0]["id"], target)
            return {"status": "success", "message": f"Moved '{task['title']}' to {target}.",
                    "task": task, "project_id": task.get("project_id")}
        active = [t for t in all_tasks if t.get("column") != target]
        if not active:
            return {"status": "info", "message": "No active tasks to move."}
        task_list = "\n".join(
            f"  [{t['id'][:8]}] {t['title']} (currently: {t['column']})"
            for t in active
        )
        return {
            "status": "needs_input", "target_column": target,
            "message": f"Which task do you want to move to '{target}'?\n{task_list}\n\nUse 'move task <ID> to {target}'."
        }

    def _handle_list_tasks(self, intent):
        if "in progress" in intent["raw"].lower():
            tasks = self.kanban.get_column("in-progress")
        else:
            tasks = self.kanban.get_all_tasks()
        lines = [f"[{t['id'][:8]}] {t['title']} ({t['column']})" for t in tasks]
        return {"status": "success", "message": "\n".join(lines) or "No matching tasks.", "tasks": tasks}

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
        elif not self.calendar or events:
            lines.append("    Calendar unavailable.")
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
        date = entities.get("date", local_now().strftime("%Y-%m-%d"))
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

    def _handle_show_project(self, intent):
        project = self.project_manager.state.require_project(intent["entities"]["project_name"])
        tasks = self.kanban.get_tasks_by_project(project["id"])
        lines = [f"{project['name']} ({project['status']})", project.get("requirements") or "No brief yet."]
        lines.extend(f"[{t['id'][:8]}] {t['title']} ({t.get('run_state') or t['column']})" for t in tasks)
        return {"status": "success", "message": "\n".join(lines), "project": project,
                "project_id": project["id"], "tasks": tasks}

    def _handle_delete_project(self, intent):
        project_name = intent.get("entities", {}).get("project_name")
        if not project_name:
            return {"status": "needs_input", "message": "Use 'archive project <name>' for one specific project."}
        success, result = self.project_manager.delete_project(project_name)
        return {"status": "success" if success else "error", "message": result, "project_name": project_name}

    def _handle_update_project(self, intent):
        entities = intent.get("entities", {})
        project_name, new_name = entities.get("project_name"), entities.get("new_name")
        if not project_name or not new_name:
            return {"status": "needs_input", "message": "Use 'rename project <name> to <new name>'."}
        success, result = self.project_manager.update_project(project_name, name=new_name)
        return {"status": "success" if success else "error", "message": result, "project_name": new_name}

    def _assign(self, project, brief, phase):
        """Keep the immutable ID even if the project is renamed before delivery."""
        assignment = self.message_bus.send(
            from_agent="chief-of-staff", to_agent="manager",
            msg_type="task-assignment", phase=phase, requires_action=True,
            content={"project": project["id"], "project_name": project["name"],
                     "client_name": project["client"], "requirements": project["requirements"],
                     "from_founder": brief, "source": "chief-of-staff"},
        )
        return {"message_to_manager": True, "message_id": assignment.id}

    def _handle_create_project(self, intent):
        entities = intent.get("entities", {})
        project_name = entities.get("project_name")
        if not project_name:
            return {"status": "needs_input", "message": "Use 'create project <name>: <brief>'."}
        requirements = entities.get("requirements", "").strip()
        success, result = self.project_manager.create_project(project_name, entities.get("client_name", "Founder"), requirements)
        if not success:
            return {"status": "error", "message": result}
        project = self.project_manager.state.require_project(project_name)
        response = {
            "status": "success", "project_name": project_name, "project_id": project["id"],
            "project_path": str(self.project_manager.get_project_path(project["id"])),
            "workspace_path": str(self.project_manager.get_workspace_path(project["id"])),
            "message_to_manager": False,
            "message": f"Project '{project_name}' created. Send work with 'delegate project {project_name}: <brief>'.",
        }
        if requirements:
            response.update(self._assign(project, requirements, "created"))
            response["message"] = f"Project '{project_name}' created. Brief sent to the Manager with a US$2 task limit."
        return response

    def _handle_report_blocker(self, intent):
        entities = intent.get("entities", {})
        name = entities.get("project_name")
        project_id = self.project_manager.state.require_project(name)["id"] if name else None
        message = self.message_bus.send(
            from_agent="founder", to_agent="chief-of-staff", msg_type="blocker", phase="blocker",
            content={"message": entities.get("message", intent.get("raw", "")),
                     "severity": entities.get("severity", "high"), "project": project_id},
        )
        return {"status": "success", "message": "Blocker recorded for review.",
                "message_id": message.id, "project_id": project_id}

    def _handle_delegate(self, intent):
        entities = intent.get("entities", {})
        name, brief = entities.get("project_name"), entities.get("message", "").strip()
        if not name or not brief:
            return {"status": "needs_input",
                    "message": "Specify one project and a task with 'delegate project <name>: <brief>'. No work queued."}
        project = self.project_manager.state.require_project(name)
        return {
            "status": "success", "project_id": project["id"], "project_name": project["name"],
            "message": f"Sent the '{project['name']}' task to the Manager with a US$2 task limit.",
            **self._assign(project, brief, "new-task"),
        }

    def _handle_general(self, intent):
        """
        Handle conversational input via LLM.
        Falls back to a helpful text response if LLM is not available.
        """
        raw = intent.get("raw", "")

        # Try LLM first
        name = self._project_reference(raw)
        project = self.project_manager.state.project(name) if name else None
        project_id = project["id"] if project else None
        llm_response = self._chat_response(raw, project_id)
        if llm_response:
            return {"status": "success", "message": llm_response, "project_id": project_id}

        # Fallback: simple conversational text
        return {
            "status": "success",
            "message": f"Hi! I'm your Chief of Staff. I can help with:\n"
                       f"  - Calendar: 'What's on today?', 'Schedule a meeting tomorrow at 2 PM'\n"
                       f"  - Tasks: 'Add task: review QA report', 'Mark task abc123 as done'\n"
                       f"  - Briefing: 'Good morning' for your daily briefing\n"
                       f"  - Work: 'Delegate project demo: Build an FAQ tool with tests'\n"
                       f"Just talk to me naturally!"
        }

    # ── MAIN PROCESSING LOOP ──────────────────────────────────

    def process_message(self, message):
        """
        Main entry point: parse intent, handle it, return response.
        Clear commands are handled directly; everything else goes to LLM chat.
        """
        if not isinstance(message, str) or not message.strip():
            return {"status": "error", "message": "A message is required."}
        intent = self.parse_intent(message)
        try:
            result = self.handle_intent(intent)
        except CouncilError as exc:
            return {"status": "error", "message": str(exc)}

        scope = {"project_id": result.get("project_id")}
        response_text = result.get("message", "")
        self.memory.append(role="user", message=message, intent=intent["intent"], extra=scope)
        self.memory.append(role="assistant", message=response_text, intent=intent["intent"],
                           summary=response_text[:120], extra=scope)
        return result
