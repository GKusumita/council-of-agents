"""
Council of Agents — Scribe Agent
Secretary & Memory Manager. Records all decisions, maintains project memory,
generates standup summaries, detects skill patterns.
"""

import json
import sys
import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.message_bus import MessageBus, Message
from core.agent_memory_mixin import AgentMemoryMixin


class Scribe(AgentMemoryMixin):
    """
    Scribe — the memory and record-keeping system.
    
    Responsibilities:
    1. Record all decisions from every phase
    2. Maintain the project memory folder structure
    3. Generate standup summaries after team discussions
    4. Write self-reflection logs after each phase
    5. Detect repeated patterns and propose new skills
    6. Keep the master project file updated
    7. Create and update kanban tasks for all assigned work
    """

    def __init__(self, base_dir, config_dir=None, kanban=None):
        self.base_dir = Path(base_dir).resolve()
        self.config_dir = Path(config_dir).resolve() if config_dir else None
        self.message_bus = MessageBus(str(self.base_dir))
        self.message_bus.register_agent("scribe")
        self.kanban = kanban  # KanbanBoard instance for task tracking
        AgentMemoryMixin.init(self, str(self.base_dir), "scribe")

    # ── KANBAN TASK TRACKING ────────────────────────────────────

    def create_work_task(self, title, assigned_to, project_name="general",
                         priority="medium", description=""):
        """
        Create a kanban task for work that has been assigned.
        Called by Manager/CoS when delegating work to agents.
        """
        if not self.kanban:
            return None
        task = self.kanban.add_task(
            title=title,
            column="to-do",
            priority=priority,
            description=description,
            assigned_to=assigned_to,
            project=project_name,
        )
        return task

    def update_task_phase(self, task_id, new_column):
        """
        Move a kanban task to a new column (phase).
        Called when work progresses: to-do → in-progress → review → done
        """
        if not self.kanban or not task_id:
            return None
        return self.kanban.move_task(task_id, new_column)

    def sync_project_tasks(self, project_name, agents, phase="development"):
        """
        Ensure kanban has tasks for all agents working on a project.
        Creates tasks for any agent that doesn't have one yet.
        Returns list of created/existing task IDs.
        """
        if not self.kanban:
            return []
        existing = self.kanban.get_tasks_by_project(project_name)
        existing_agents = {t.get("assigned_to") for t in existing if t.get("column") != "done"}
        created = []
        for agent_id in agents:
            if agent_id not in existing_agents:
                task = self.create_work_task(
                    title=f"{phase}: {project_name}",
                    assigned_to=agent_id,
                    project_name=project_name,
                    priority="high",
                    description=f"Work on {project_name} — {phase} phase",
                )
                if task:
                    created.append(task)
        return created

    # ── DECISION RECORDING ──────────────────────────────────────

    def record_decision(self, project_name, phase, decision, agent, reasoning=""):
        """Record a decision in the project memory."""
        decision_entry = {
            "phase": phase,
            "decision": decision,
            "agent": agent,
            "reasoning": reasoning,
            "timestamp": datetime.datetime.now().isoformat(),
        }

        # Write to phase-specific decisions file
        decisions_dir = (
            self.base_dir / "projects" / "master" / project_name
            / "memory" / phase / "decisions"
        )
        decisions_dir.mkdir(parents=True, exist_ok=True)

        existing = list(decisions_dir.glob("*.json"))
        decision_file = decisions_dir / f"decision-{len(existing) + 1}.json"
        with open(decision_file, "w") as f:
            json.dump(decision_entry, f, indent=2)

        # Update master project file
        self._update_master_file(project_name, "decisions", decision_entry)

        return decision_entry

    def record_phase_transition(self, project_name, from_phase, to_phase, agent="scribe"):
        """Record an explicit lifecycle transition."""
        transition = {
            "from": from_phase,
            "to": to_phase,
            "agent": agent,
            "timestamp": datetime.datetime.now().isoformat(),
        }
        phase_dir = self.base_dir / "projects" / "master" / project_name / "memory" / "global" / "consensus-log"
        phase_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        with open(phase_dir / f"phase-transition-{ts}.json", "w") as f:
            json.dump(transition, f, indent=2)
        return transition

    def record_lesson(self, project_name, phase, lesson, agent):
        """Record a lesson learned (self-reflection)."""
        lesson_entry = {
            "phase": phase,
            "lesson": lesson,
            "agent": agent,
            "timestamp": datetime.datetime.now().isoformat(),
        }

        # Write to phase-specific lessons directory
        lessons_dir = (
            self.base_dir / "projects" / "master" / project_name
            / "memory" / phase / "lessons"
        )
        lessons_dir.mkdir(parents=True, exist_ok=True)

        existing = list(lessons_dir.glob("*.json"))
        lesson_file = lessons_dir / f"lesson-{len(existing) + 1}.json"
        with open(lesson_file, "w") as f:
            json.dump(lesson_entry, f, indent=2)

        # Update master project file
        self._update_master_file(project_name, "lessons_learned", lesson_entry)

        return lesson_entry

    # ── STANDUP SUMMARIES ──────────────────────────────────────

    def generate_standup_summary(self, project_name, standup_data):
        """
        Generate a standup summary from agent updates.
        
        standup_data: dict of {agent_id: {will_do, how, effort_hours, blockers}}
        """
        lines = [
            f"STANDUP SUMMARY — {project_name}",
            f"Generated: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            "=" * 50,
        ]

        total_effort = 0
        all_blockers = []

        for agent_id, update in standup_data.items():
            lines.append(f"\n  {agent_id}:")
            lines.append(f"    WILL DO: {update.get('will_do', 'N/A')}")
            lines.append(f"    HOW: {update.get('how', 'N/A')}")
            lines.append(f"    EFFORT: {update.get('effort_hours', '?')} hours")
            blockers = update.get("blockers", [])
            if blockers:
                lines.append(f"    BLOCKERS: {', '.join(blockers)}")
                all_blockers.extend(blockers)
            total_effort += update.get("effort_hours", 0)

        lines.append(f"\n  TOTAL ESTIMATED EFFORT: {total_effort} hours")
        if all_blockers:
            lines.append(f"  BLOCKERS: {', '.join(set(all_blockers))}")

        summary_text = "\n".join(lines)

        # Store standup summary
        standup_dir = (
            self.base_dir / "projects" / "master" / project_name
            / "memory" / "development" / "standups"
        )
        standup_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        standup_file = standup_dir / f"standup-{ts}.json"
        standup_record = {
            "project": project_name,
            "timestamp": datetime.datetime.now().isoformat(),
            "summary": summary_text,
            "agent_updates": standup_data,
            "total_effort_hours": total_effort,
            "blockers": list(set(all_blockers)),
        }
        with open(standup_file, "w") as f:
            json.dump(standup_record, f, indent=2)

        return standup_record

    # ── SELF-REFLECTION LOGS ───────────────────────────────────

    def write_reflection_log(self, project_name, phase, reflections):
        """
        Write self-reflection log after a phase completes.
        
        reflections: dict of {agent_id: reflection_text}
        """
        log = {
            "project": project_name,
            "phase": phase,
            "timestamp": datetime.datetime.now().isoformat(),
            "reflections": reflections,
        }

        reflection_dir = (
            self.base_dir / "projects" / "master" / project_name
            / "memory" / phase / "lessons"
        )
        reflection_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        reflection_file = reflection_dir / f"reflection-{ts}.json"
        with open(reflection_file, "w") as f:
            json.dump(log, f, indent=2)

        return log

    # ── SKILL DETECTION ────────────────────────────────────────

    def detect_skill_patterns(self, project_name):
        """
        Analyze project memory for repeated patterns that could become skills.
        
        Returns list of proposed skills.
        """
        memory_dir = (
            self.base_dir / "projects" / "master" / project_name / "memory"
        )
        if not memory_dir.exists():
            return []

        proposals = []

        # Check for repeated report structures
        for phase in ["verification", "qa", "operations"]:
            reports_dir = memory_dir / phase
            if reports_dir.exists():
                report_files = []
                for subdir in reports_dir.iterdir():
                    if subdir.is_dir():
                        report_files.extend(subdir.glob("*.json"))
                if len(report_files) >= 2:
                    proposals.append({
                        "type": "report_template",
                        "phase": phase,
                        "detail": f"Multiple {phase} reports detected — consider creating a template",
                        "evidence": len(report_files),
                    })

        # Check for repeated decision patterns
        dev_decisions = memory_dir / "development" / "decisions"
        if dev_decisions.exists():
            decision_files = list(dev_decisions.glob("*.json"))
            if len(decision_files) >= 2:
                proposals.append({
                    "type": "decision_workflow",
                    "phase": "development",
                    "detail": "Multiple dev decisions — consider standardizing decision format",
                    "evidence": len(decision_files),
                })

        # Propose skills to Manager if any found
        if proposals:
            self.message_bus.send(
                from_agent="scribe",
                to_agent="manager",
                msg_type="skill-suggestion",
                phase="skill-learning",
                content={
                    "type": "skill-proposals",
                    "project": project_name,
                    "proposals": proposals,
                },
                requires_action=True,
            )

        return proposals

    # ── MASTER PROJECT FILE ────────────────────────────────────

    def update_master_file(self, project_name, updates):
        """
        Update the master project overview file.
        
        updates: dict of fields to update
        """
        overview_path = (
            self.base_dir / "projects" / "master" / project_name
            / "project-overview.yaml"
        )
        if not overview_path.exists():
            return {"status": "error", "message": "Project overview not found"}

        import yaml
        with open(overview_path) as f:
            overview = yaml.safe_load(f) or {}

        overview.update(updates)
        overview["last_updated"] = datetime.datetime.now().isoformat()

        with open(overview_path, "w") as f:
            yaml.dump(overview, f, default_flow_style=False)

        return {"status": "updated", "fields": list(updates.keys())}

    def get_project_summary(self, project_name):
        """Get a full summary of the project from memory."""
        memory_dir = (
            self.base_dir / "projects" / "master" / project_name / "memory"
        )
        overview_path = (
            self.base_dir / "projects" / "master" / project_name
            / "project-overview.yaml"
        )

        import yaml
        overview = {}
        if overview_path.exists():
            with open(overview_path) as f:
                overview = yaml.safe_load(f)

        summary = {
            "project": project_name,
            "overview": overview,
            "phases": {},
        }

        if memory_dir.exists():
            for phase_dir in memory_dir.iterdir():
                if phase_dir.is_dir():
                    phase_data = {}
                    for subdir in phase_dir.iterdir():
                        if subdir.is_dir():
                            files = list(subdir.glob("*.json"))
                            phase_data[subdir.name] = len(files)
                    summary["phases"][phase_dir.name] = phase_data

        return summary

    def generate_project_report(self, project_name):
        """Generate a comprehensive project report from all memory."""
        summary = self.get_project_summary(project_name)

        lines = [
            f"PROJECT REPORT: {project_name}",
            f"Generated: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            "=" * 60,
        ]

        # Overview
        overview = summary.get("overview", {})
        if overview:
            lines.append(f"\n  Client: {overview.get('client', 'N/A')}")
            lines.append(f"  Phase: {overview.get('phase', 'N/A')}")
            lines.append(f"  Status: {overview.get('status', 'N/A')}")
            lines.append(f"  Deadline: {overview.get('deadline', 'N/A')}")

        # Decisions
        decisions = overview.get("decisions", [])
        lines.append(f"\n  DECISIONS ({len(decisions)}):")
        for d in decisions:
            lines.append(f"    - [{d.get('phase', '?')}] {d.get('decision', '?')} (by {d.get('agent', '?')})")

        # Lessons
        lessons = overview.get("lessons_learned", [])
        lines.append(f"\n  LESSONS LEARNED ({len(lessons)}):")
        for l in lessons:
            lines.append(f"    - [{l.get('phase', '?')}] {l.get('lesson', '?')}")

        # Phase outputs
        lines.append("\n  PHASE OUTPUTS:")
        for phase, subdirs in summary.get("phases", {}).items():
            lines.append(f"    {phase}:")
            for subdir, count in subdirs.items():
                lines.append(f"      {subdir}: {count} file(s)")

        report_text = "\n".join(lines)

        # Store report
        report_dir = (
            self.base_dir / "projects" / "master" / project_name
            / "memory" / "global" / "judge-reports"
        )
        report_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        report_file = report_dir / f"project-report-{ts}.json"
        with open(report_file, "w") as f:
            json.dump({"summary": summary, "report_text": report_text}, f, indent=2)

        return report_text

    # ── INTERNAL ────────────────────────────────────────────────

    def _update_master_file(self, project_name, field, entry):
        """Update a list field in the master project file."""
        overview_path = (
            self.base_dir / "projects" / "master" / project_name
            / "project-overview.yaml"
        )
        if not overview_path.exists():
            return

        import yaml
        with open(overview_path) as f:
            overview = yaml.safe_load(f) or {}

        if field not in overview:
            overview[field] = []
        overview[field].append(entry)

        with open(overview_path, "w") as f:
            yaml.dump(overview, f, default_flow_style=False)
