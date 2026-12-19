"""Exercise both clients and the real local handoff without a worker or model calls."""
import io
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, call, patch

import chat
import main
from agents.cos.chief_of_staff import ChiefOfStaff
from core.service import CouncilService


class FounderIntake(unittest.TestCase):
    def setUp(self):
        temp = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {
            "COUNCIL_STATE_ROOT": str(temp / "state"),
            "OPENROUTER_API_KEY": "YOUR_OPENROUTER_API_KEY",
        }))
        source = temp / "source"
        source.mkdir()
        self.cos = ChiefOfStaff(source, source / "config")
        self.service = CouncilService(source)
        self.state = self.service.state
        self.ask = self.cos.process_message

    def test_creation_handoff_survives_rename_and_repeated_poll(self):
        brief = "Build a tool to schedule a meeting.\nHandle error cases and add task reminders."
        result = self.ask(f'Please create a new project called "demo" for client Kushi: {brief}')
        project = self.state.require_project("demo")
        self.assertEqual((project["client"], project["requirements"]), ("Kushi", brief))
        self.assertEqual(result["project_id"], project["id"])
        message = self.state.get("message", result["message_id"])
        self.assertEqual(message["project_id"], project["id"])
        self.assertEqual(len(self.state.items("memory", project["id"])), 2)
        self.assertEqual(self.ask("Create project demo: Duplicate")["status"], "error")
        self.ask("Rename project demo to support")
        self.service.drain_messages()
        self.service.drain_messages()
        job, = self.state.jobs()
        self.assertEqual((job["project_id"], job["payload"]["brief"]), (project["id"], brief))
        self.assertEqual(self.ask("Show project support")["tasks"][0]["job_id"], job["id"])

    def test_delegation_needs_an_existing_project_and_a_brief(self):
        self.assertFalse(self.ask("Create project demo")["message_to_manager"])
        self.assertFalse(self.ask("Create project draft for client Studio")["message_to_manager"])
        self.assertEqual(self.ask("Delegate project missing: Work")["status"], "error")
        for text in ("Delegate project demo", "Fix the bug", "Delegate project demo: ",
                     "Create project", 'Create project "bad name": do something',
                     "Build a bridge between project demo and project other"):
            self.assertEqual(self.ask(text)["status"], "needs_input", text)
        self.assertFalse(self.state.items("message"))
        self.ask("Delegate project demo: Fix the error in my calendar")
        self.ask("Build a dashboard for project demo")
        self.service.drain_messages()
        self.assertCountEqual([j["payload"]["brief"] for j in self.state.jobs()],
                              ["Fix the error in my calendar", "Build a dashboard for project demo"])

    def test_question_uses_only_named_project_context(self):
        project = self.ask("Create project demo: Test the FAQ")
        self.ask("Create project private: Confidential brief")
        self.ask("Add task: Confidential task")
        self.cos._agent_runner = Mock()
        self.cos._agent_runner.run_agent.return_value = "Fixture answer"
        self.ask("What should we check in project demo?")
        call = self.cos._agent_runner.run_agent.call_args
        self.assertEqual(call.kwargs["context"]["project_id"], project["project_id"])
        self.assertIn("Test the FAQ", str(call))
        self.assertNotIn("Confidential", str(call))

    def test_delete_keywords_and_ambiguous_references_do_not_archive(self):
        self.ask("Create project demo")
        for text in ("Clear them", "Remove project", "Delete all projects",
                     "How can I delete project demo?", "Add task: delete project demo"):
            self.ask(text)
        self.assertEqual(self.state.require_project("demo")["name"], "demo")
        self.ask("Archive project demo")
        self.assertIsNone(self.state.project("demo"))

    def test_tasks_move_by_unique_prefix_and_respect_review(self):
        task = self.ask("Add task: review QA report")["task"]
        self.assertEqual(self.ask("List tasks")["tasks"][0]["id"], task["id"])
        self.ask(f"Move task {task['id'][:8]} to in progress")
        self.assertEqual(self.state.get("task", task["id"])["column"], "in-progress")
        self.ask(f"Mark task {task['id']} as done")
        self.assertEqual(self.state.get("task", task["id"])["column"], "done")
        self.ask("Create project demo: Build something")
        self.service.drain_messages()
        job, = self.state.jobs()
        self.assertEqual(self.ask(f"Move task {job['id']} to done")["status"], "error")
        self.assertNotEqual(self.state.get("task", job["id"])["column"], "done")

    def test_project_blocker_and_message_share_id(self):
        created = self.ask("Create project demo")
        result = self.ask("Report blocker for project demo: Need the approved wording")
        blocker = self.state.get("blocker", result["message_id"])
        self.assertEqual(blocker["project_id"], created["project_id"])
        self.assertEqual(blocker["message"], "Need the approved wording")

    def test_calendar_date_is_not_a_time_and_conflicts_remain_unscheduled(self):
        self.cos.calendar = Mock()
        self.cos.calendar.check_conflicts.return_value = [{"summary": "Other", "start": "12", "end": "13"}]
        result = self.ask("Schedule a meeting on 2027-02-08 at 2 PM for Finance")
        self.assertEqual(result["status"], "conflict")
        self.assertIn("T14:00", self.cos.calendar.check_conflicts.call_args.args[0])
        self.cos.calendar.create_event.assert_not_called()


class CLI(unittest.TestCase):
    def test_submit_and_manage_runs(self):
        with patch.object(main, "request", return_value={"id": "123", "requirements": "Default"}) as request, \
                patch("sys.stdout", new=io.StringIO()):
            main.main(["run", "demo", "development", "--operation-id", "key"])
            main.main(["run", "demo", "--brief", "Improve it", "--full", "--council", "--operation-id", "key2"])
            main.main(["job", "123"])
            main.main(["revise", "123", "new", "brief"])
            main.main(["resume", "123"])
        self.assertEqual(request.call_args_list, [
            call("/api/projects/demo"),
            call("/api/jobs", {"project": "123", "brief": "Default", "operation_id": "key"}),
            call("/api/projects/demo"),
            call("/api/jobs", {"project": "123", "brief": "Improve it", "operation_id": "key2",
                               "source": "council", "mode": "council"}),
            call("/api/jobs/123"), call("/api/jobs/123/revise", {"brief": "new brief"}),
            call("/api/jobs/123/resume", {}),
        ])

    def test_chat_followup_uses_http_and_does_not_start_a_worker(self):
        request = Mock(side_effect=[{"status": "needs_input", "target_column": "done"},
                                    {"status": "success", "message": "Moved"}])
        with patch("builtins.input", side_effect=["Move to done", "abcd1234", "quit"]), \
                patch("sys.stdout", new=io.StringIO()):
            chat.run_chat(request)
        request.assert_called_with("/api/chat", {"agent": "chief-of-staff", "message": "move task abcd1234 to done"})

    def test_refuse_nonlocal_runtime(self):
        with patch.dict(os.environ, {"COUNCIL_URL": "https://example.org"}), patch("urllib.request.urlopen") as send:
            with self.assertRaises(ValueError):
                main.request("/api/projects")
            send.assert_not_called()
