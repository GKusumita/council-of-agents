"""
Council of Agents — Main CLI Interface
Entry point for interacting with the council.
"""

import json
import os
import sys
from pathlib import Path

# Add core to path
sys.path.insert(0, str(Path(__file__).parent))

from core.message_bus import MessageBus
from core.agent_runner import AgentRunner
from core.project_manager import ProjectManager
from core.background_workers import start_manager_poller, stop_manager_poller


class CouncilCLI:
    """Command-line interface for the Council of Agents."""

    def __init__(self):
        # main.py is in council-of-agents/, so parent IS the base dir
        self.base_dir = Path(__file__).parent
        if not self.base_dir.is_absolute():
            self.base_dir = self.base_dir.resolve()
        self.config_dir = self.base_dir / "config"

        # Initialize components
        self.message_bus = MessageBus(str(self.base_dir))
        self.agent_runner = AgentRunner(str(self.config_dir))
        self.project_manager = ProjectManager(str(self.base_dir))

        # Initialize kanban and scribe
        from core.kanban import KanbanBoard
        from agents.scribe.scribe import Scribe
        kanban_path = str(self.base_dir / "projects" / "master")
        self.kanban = KanbanBoard(kanban_path)
        self.scribe = Scribe(str(self.base_dir), str(self.config_dir), kanban=self.kanban)

        # Register all agents
        self._register_agents()

        # Keep Manager inbox draining in the background so queued messages do not stall.
        self._poller = start_manager_poller(str(self.base_dir), str(self.config_dir))

    def _register_agents(self):
        """Register all agents in the message bus."""
        agent_ids = [
            "chief-of-staff", "manager", "dev-agent-1", "dev-agent-2",
            "local-judge", "verification", "qa", "operations",
            "global-judge", "scribe"
        ]
        for agent_id in agent_ids:
            self.message_bus.register_agent(agent_id)

    def status(self):
        """Show system status."""
        print("\n=== COUNCIL OF AGENTS — STATUS ===\n")

        # API connection
        ok, msg = self.agent_runner.test_connection()
        status = "CONNECTED" if ok else "NOT CONNECTED"
        print(f"  API: {status} ({msg})")

        # Projects
        projects = self.project_manager.list_projects()
        print(f"  Projects: {len(projects)}")
        for p in projects:
            name = p.get("name", "?")
            phase = p.get("phase", "?")
            print(f"    - {name} (phase: {phase})")

        # Agent configs
        agents_cfg = self.agent_runner.agents_config.get("agents", {})
        print(f"  Agents configured: {len(agents_cfg)}")
        for agent_id, cfg in agents_cfg.items():
            model = cfg.get("model", "default")
            print(f"    - {agent_id}: {model}")

        # Mailboxes
        mailboxes_dir = self.base_dir / "mailboxes"
        if mailboxes_dir.exists():
            total_messages = 0
            for agent_dir in mailboxes_dir.iterdir():
                if agent_dir.is_dir():
                    inbox = agent_dir / "inbox"
                    if inbox.exists():
                        count = len(list(inbox.glob("*.json")))
                        total_messages += count
            print(f"  Unread messages: {total_messages}")

        print()

    def test(self):
        """Run a test — verify API and agent communication."""
        print("\n=== COUNCIL OF AGENTS — TEST ===\n")

        # Test 1: API Connection
        print("Test 1: API Connection")
        ok, msg = self.agent_runner.test_connection()
        if ok:
            print(f"  PASS — Connected to OpenRouter ({msg})")
        else:
            print(f"  FAIL — {msg}")
            return

        # Test 2: Agent Response
        print("\nTest 2: Agent Response (Manager)")
        response = self.agent_runner.run_agent(
            "manager",
            "Say hello and confirm you are the Manager agent.",
            context={"test": True}
        )
        if response and "ERROR" not in response:
            print(f"  PASS — Manager responded: {response[:100]}...")
        else:
            print(f"  FAIL — {response}")

        # Test 3: Message Bus
        print("\nTest 3: Message Bus")
        msg = self.message_bus.send(
            from_agent="chief-of-staff",
            to_agent="manager",
            msg_type="info-request",
            phase="test",
            content={"message": "Test message from CoS to Manager"}
        )
        inbox = self.message_bus.get_inbox("manager", mark_read=False)
        if len(inbox) > 0:
            print(f"  PASS — Message delivered to Manager inbox")
        else:
            print(f"  FAIL — Message not found in Manager inbox")

        # Test 4: Project Creation
        print("\nTest 4: Project Creation")
        success, result = self.project_manager.create_project(
            "test-project",
            "Test Client",
            "This is a test project for system verification.",
            deadline="2026-12-31"
        )
        if success:
            print(f"  PASS — {result}")
        else:
            print(f"  INFO — {result}")

        print("\n=== TEST COMPLETE ===\n")

    def create_project(self, name, client, requirements, deadline=None):
        """Create a new project."""
        success, result = self.project_manager.create_project(
            name, client, requirements, deadline
        )
        if success:
            print(f"[OK] {result}")
        else:
            print(f"[FAIL] {result}")

    def list_projects(self):
        """List all projects."""
        projects = self.project_manager.list_projects()
        if not projects:
            print("No projects found.")
            return

        print("\n=== PROJECTS ===\n")
        for p in projects:
            name = p.get("name", "?")
            client = p.get("client", "?")
            phase = p.get("phase", "?")
            status = p.get("status", "?")
            print(f"  {name}")
            print(f"    Client: {client}")
            print(f"    Phase: {phase}")
            print(f"    Status: {status}")
            print()

    def chat(self, agent_id, message):
        """Chat with a specific agent directly."""
        response = self.agent_runner.run_agent(agent_id, message)
        print(f"\n[{agent_id}]: {response}\n")

    def run_phase(self, project_name, phase):
        """Run a specific phase of the pipeline for a project."""
        project = self.project_manager.get_project(project_name)
        if not project:
            print(f"[FAIL] Project '{project_name}' not found")
            return

        print(f"\n=== Running {phase} phase for '{project_name}' ===\n")

        if phase == "development":
            self._run_development_phase(project_name, project)
        elif phase == "verification":
            self._run_verification_phase(project_name, project)
        elif phase == "qa":
            self._run_qa_phase(project_name, project)
        elif phase == "global-judgment":
            self._run_global_judgment_phase(project_name, project)
        else:
            print(f"Unknown phase: {phase}")

    def _run_development_phase(self, project_name, project):
        """Run the development phase — parallel dev agents + local judge."""
        requirements = project.get("requirements", "")

        # Step 1: Manager creates task brief
        print("Step 1: Manager creating task brief...")
        brief = self.agent_runner.run_agent(
            "manager",
            f"Create a development task brief for this project:\n\n"
            f"Project: {project_name}\n"
            f"Client: {project.get('client', 'Unknown')}\n"
            f"Requirements: {requirements}\n\n"
            f"Output a clear, actionable task brief for the dev team."
        )
        print(f"  Brief created: {brief[:200]}...")

        # Step 2: Run dev agents in parallel
        print("\nStep 2: Running dev agents in parallel...")
        dev_context = {
            "project": project_name,
            "client": project.get("client", ""),
            "brief": brief
        }

        results = self.agent_runner.run_parallel_agents(
            ["dev-agent-1", "dev-agent-2"],
            f"Based on this task brief, design and implement a solution:\n\n{brief}\n\n"
            f"Write your solution as a concise technical proposal with code structure.",
            context=dev_context
        )

        for agent_id, response in results.items():
            print(f"  {agent_id}: {response[:150]}...")

        # Step 2.5: Create kanban tasks for assigned agents via Scribe
        dev_agents = ["dev-agent-1", "dev-agent-2"]
        kanban_tasks = self.scribe.sync_project_tasks(
            project_name, dev_agents, phase="development"
        )
        if kanban_tasks:
            print(f"  Kanban: created {len(kanban_tasks)} task(s) for tracking")

        # Step 3: Local Judge compares
        print("\nStep 3: Local Judge comparing solutions...")
        judge_input = (
            "Compare these two solutions and select the best one:\n\n"
            f"Dev Agent 1 Solution:\n{results.get('dev-agent-1', 'N/A')}\n\n"
            f"Dev Agent 2 Solution:\n{results.get('dev-agent-2', 'N/A')}\n\n"
            "Select the best approach and explain your reasoning."
        )
        judge_result = self.agent_runner.run_agent(
            "local-judge", judge_input, context=dev_context
        )
        print(f"  Judge decision: {judge_result[:200]}...")

        # Step 4: Record decision
        self.project_manager.add_decision(
            project_name, "development",
            "Local Judge selected best approach",
            "local-judge", judge_result
        )

        # Step 5: Update phase
        self.project_manager.update_project_phase(project_name, "verification")

        # Step 6: Move dev tasks to done on kanban
        for agent_id in ["dev-agent-1", "dev-agent-2"]:
            tasks = self.kanban.get_tasks_by_agent(agent_id)
            for t in tasks:
                if t.get("project") == project_name and t.get("column") != "done":
                    self.kanban.move_task(t["id"], "done")
                    self.scribe.record_decision(
                        project_name, "development",
                        f"Task done: {t['title']}", "scribe"
                    )

        print(f"\nDevelopment phase complete for '{project_name}'")

    def _run_verification_phase(self, project_name, project):
        """Run verification phase."""
        print("Running verification...")
        # Create kanban task for verification
        v_task = self.scribe.create_work_task(
            title=f"Verify: {project_name}",
            assigned_to="verification",
            project_name=project_name,
            priority="high",
            description=f"Verify {project_name} meets requirements"
        )
        result = self.agent_runner.run_agent(
            "verification",
            f"Verify this project meets requirements:\n\n"
            f"Project: {project_name}\n"
            f"Requirements: {project.get('requirements', '')}\n\n"
            f"Check if the development output aligns with the original requirements."
        )
        print(f"  Verification result: {result[:200]}...")
        if v_task:
            self.kanban.move_task(v_task["id"], "done")
        self.project_manager.update_project_phase(project_name, "qa")

    def _run_qa_phase(self, project_name, project):
        """Run QA phase."""
        print("Running QA...")
        # Create kanban task for QA
        qa_task = self.scribe.create_work_task(
            title=f"QA: {project_name}",
            assigned_to="qa",
            project_name=project_name,
            priority="high",
            description=f"Quality assurance for {project_name}"
        )
        result = self.agent_runner.run_agent(
            "qa",
            f"Perform quality assurance for project '{project_name}'.\n\n"
            f"Requirements: {project.get('requirements', '')}\n\n"
            f"Write tests, check edge cases, and produce a QA report."
        )
        print(f"  QA result: {result[:200]}...")
        if qa_task:
            self.kanban.move_task(qa_task["id"], "done")
        self.project_manager.update_project_phase(project_name, "operations")

    def _run_global_judgment_phase(self, project_name, project):
        """Run global judgment phase."""
        print("Running global judgment...")
        result = self.agent_runner.run_agent(
            "global-judge",
            f"Perform final global judgment for project '{project_name}'.\n\n"
            f"Review all phase outputs and confirm the product is ready for "
            f"Founder review. Check cross-agent consistency."
        )
        print(f"  Global judgment: {result[:200]}...")
        self.project_manager.update_project_phase(project_name, "review")


def interactive_chat():
    """Interactive chat mode with the Chief of Staff."""
    base_dir = Path(__file__).parent.resolve()
    config_dir = base_dir / "config"

    sys.path.insert(0, str(base_dir))
    from agents.cos.chief_of_staff import ChiefOfStaff

    cos = ChiefOfStaff(str(base_dir), str(config_dir))

    print("\n" + "=" * 50)
    print("  COUNCIL OF AGENTS — Chief of Staff")
    print("  Type 'help' for commands, 'quit' to exit")
    print("=" * 50 + "\n")

    # Show morning briefing on start
    briefing = cos.process_message("good morning")
    if briefing.get("status") == "success":
        print(briefing["message"])
        print()

    while True:
        try:
            user_input = input("You > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye!")
            break

        if not user_input:
            continue

        if user_input.lower() in ("quit", "exit", "q"):
            print("Goodbye!")
            break

        if user_input.lower() == "help":
            print("\nI can help you with:")
            print("  - Schedule meetings:  'Schedule a meeting tomorrow at 2 PM'")
            print("  - Check calendar:    'What's on my schedule today?'")
            print("  - Weekly view:       'What's my week look like?'")
            print("  - Add tasks:         'Add task: review QA report'")
            print("  - Move tasks:        'Mark task abc123 as done'")
            print("  - Morning briefing:  'Good morning'")
            print("  - Free slots:        'When am I free tomorrow?'")
            print("  - Delegate work:     'Build a feature for client X'")
            print("  - System status:     'status'")
            print("  - Quit:              'quit' or 'exit'")
            print()
            continue

        if user_input.lower() == "status":
            projects = cos.kanban.get_board_summary()
            print(f"\n  Board: {projects.get('metadata', {})}")
            for col in ["to-do", "in-progress", "review", "done"]:
                info = projects.get(col, {})
                print(f"    {col}: {info.get('count', 0)} tasks")
            print()
            continue

        result = cos.process_message(user_input)
        status = result.get("status", "")
        message = result.get("message", "No response")

        if status == "error":
            print(f"\n  [ERROR] {message}\n")
        elif status == "needs_input":
            print(f"\n  {message}")
            try:
                followup = input("  > ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                continue
            # Handle follow-up (e.g., task ID for move, event ID for cancel)
            if "cancel" in user_input.lower():
                if followup.lower() != "cancel":
                    # Try to delete the event
                    if cos.calendar:
                        result = cos.calendar.delete_event(followup)
                        if "error" in result:
                            print(f"  Could not delete: {result['error']}\n")
                        else:
                            print(f"  Event deleted.\n")
                    else:
                        print("  Calendar not available.\n")
            else:
                # Try as task move
                task_result = cos.kanban.move_task(followup, "done")
                if "error" in task_result:
                    print(f"  Could not move task: {task_result['error']}\n")
                else:
                    print(f"  Task moved to done: {task_result.get('title', followup)}\n")
        else:
            print(f"\n  {message}\n")


def main():
    """Main CLI entry point."""
    cli = CouncilCLI()

    if len(sys.argv) < 2:
        # Default: launch interactive chat mode
        interactive_chat()
        return

    command = sys.argv[1]

    if command == "status":
        cli.status()

    elif command == "test":
        cli.test()

    elif command == "create":
        if len(sys.argv) < 5:
            print("Usage: python main.py create <name> <client> <requirements>")
            return
        name = sys.argv[2]
        client = sys.argv[3]
        requirements = " ".join(sys.argv[4:])
        deadline = sys.argv[5] if len(sys.argv) > 5 else None
        cli.create_project(name, client, requirements, deadline)

    elif command == "projects":
        cli.list_projects()

    elif command == "chat":
        if len(sys.argv) < 4:
            print("Usage: python main.py chat <agent> <message>")
            return
        agent = sys.argv[2]
        message = " ".join(sys.argv[3:])
        cli.chat(agent, message)

    elif command == "run":
        if len(sys.argv) < 4:
            print("Usage: python main.py run <project> <phase>")
            return
        project = sys.argv[2]
        phase = sys.argv[3]
        cli.run_phase(project, phase)

    elif command == "interactive" or command == "shell":
        interactive_chat()

    elif command == "dashboard":
        # Launch web dashboard
        import subprocess
        dashboard_path = Path(__file__).parent / "dashboard" / "app.py"
        port = sys.argv[2] if len(sys.argv) > 2 else "8080"
        print(f"\n  Starting dashboard on http://localhost:{port}")
        print("  Press Ctrl+C to stop\n")
        subprocess.run([sys.executable, str(dashboard_path), port])

    elif command == "help":
        print("\nCouncil of Agents — CLI")
        print("\nUsage:")
        print("  python main.py                  — Interactive chat mode (default)")
        print("  python main.py interactive      — Interactive chat with Chief of Staff")
        print("  python main.py status           — Show system status")
        print("  python main.py test             — Run system tests")
        print("  python main.py create <name> <client> <requirements> [deadline]")
        print("  python main.py projects          — List all projects")
        print("  python main.py chat <agent> <message>   — Chat with an agent")
        print("  python main.py run <project> <phase>    — Run a pipeline phase")
        print("  python main.py dashboard [port] — Launch web dashboard")
        print("\nPhases: development, verification, qa, global-judgment")
        print("Agents: chief-of-staff, manager, dev-agent-1, dev-agent-2,")
        print("        local-judge, verification, qa, operations,")
        print("        global-judge, scribe")
        print()


if __name__ == "__main__":
    main()
