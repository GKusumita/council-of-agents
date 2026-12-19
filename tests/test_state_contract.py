"""Disposable job, board, review and shared-budget regression cases."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
import os
from pathlib import Path
from unittest.mock import patch

from core.execution import artifact_hash, package
from core.local_time import local_zone
from core.message_bus import MessageBus
from core.runtime_paths import CouncilError
from core.state import valid_evidence
from test_repairs import Fixture


class LifecycleTests(Fixture):
    def candidate(self, job):
        folder = self.state.paths.executions / job["id"] / "1" / "candidate"
        folder.mkdir(parents=True)
        (folder / "example.py").write_text("answer = 42\n")
        digest = artifact_hash(folder)
        reports = {r: {"passed": True, "artifact_hash": digest, "findings": []}
                   for r in ("tests", "verification", "qa", "judge")}
        baseline = folder.parent / "baseline"
        baseline.mkdir()
        test_log = folder.parent / "candidate-tests.log"
        test_log.write_text("Test fixture")
        reports["tests"].update(log=str(test_log), output="Test fixture")
        return package(baseline, folder, folder.parent / "deliverable", reports)

    def review(self, job):
        self.state.claim("worker")
        evidence = self.candidate(job)
        for phase in ("development", "verification", "qa", "operations"):
            self.state.progress(job["id"], "worker", phase, evidence["candidate"])
        self.state.finish(job["id"], "worker", "review", evidence)

    def test_operation_id_rejects_conflicting_inputs(self):
        self.pm.create_project("beta", "Owner", "Unrelated task")
        a = self.state.submit("alpha", "task", "once", mode="council")
        again = self.state.submit(self.p["id"], "task", "once", mode="council")
        self.assertEqual(a["id"], again["id"])
        for name, brief, mode in [("beta", "task", "council"), ("alpha", "other", "council"),
                                  ("alpha", "task", "standard"), ("alpha", "task", "unknown")]:
            with self.assertRaises(CouncilError):
                self.state.submit(name, brief, "once", mode=mode)
        self.assertEqual(1, len(self.state.jobs()))

    def test_submission_rolls_back_with_caller_transaction(self):
        with self.assertRaisesRegex(RuntimeError, "restore"):
            with self.state.transaction() as db:
                self.state.submit("alpha", "task", "once", db=db)
                raise RuntimeError("restore")
        self.assertEqual([], self.state.jobs())
        self.assertEqual([], self.board.get_all_tasks())
        self.assertEqual("created", self.pm.get_project("alpha")["phase"])

    def test_only_a_recorded_repair_can_restart_development(self):
        job_id = self.job()["id"]
        self.state.claim("worker")
        with self.assertRaises(CouncilError):
            self.state.progress(job_id, "worker", "qa")
        self.state.progress(job_id, "worker", "development")
        self.state.progress(job_id, "worker", "verification")
        with self.assertRaises(CouncilError):
            self.state.progress(job_id, "worker", "development")
        self.state.consume_repair(job_id, "worker")
        self.state.progress(job_id, "worker", "development")
        self.assertEqual("development", self.pm.get_project("alpha")["phase"])

    def test_council_review_requires_matching_mode_and_all_six_checks(self):
        job = self.state.submit("alpha", "change", "council", mode="council")
        self.state.claim("worker")
        evidence = self.candidate(job)
        for phase in ("development", "verification", "qa", "operations"):
            self.state.progress(job["id"], "worker", phase, evidence["candidate"])
        with self.assertRaises(CouncilError):
            self.state.finish(job["id"], "worker", "review", evidence)
        evidence["mode"] = "council"
        for role in ("operations", "global_judge"):
            self.assertFalse(valid_evidence(evidence))
            report = dict(evidence["reports"]["judge"], simulated=True)
            evidence["reports"][role] = report
            self.assertFalse(valid_evidence(evidence))
            report.update(simulated=False, artifact_hash="other")
            self.assertFalse(valid_evidence(evidence))
            report["artifact_hash"] = evidence["artifact_hash"]
        (Path(evidence["patch"]).parent / "acceptance.json").write_text(json.dumps(evidence), encoding="utf-8")
        self.state.finish(job["id"], "worker", "review", evidence)
        self.assertEqual("review", self.pm.get_project("alpha")["status"])
        self.assertEqual("pending", self.state.get("approval", job["id"])["status"])

    def test_review_rejects_stale_candidate_before_creating_approval(self):
        job = self.job()
        self.state.claim("worker")
        evidence = self.candidate(job)
        for phase in ("development", "verification", "qa", "operations"):
            self.state.progress(job["id"], "worker", phase, evidence["candidate"])
        evidence["candidate"] = str(self.state.paths.executions / "nonexistent")
        with self.assertRaises(CouncilError):
            self.state.finish(job["id"], "worker", "review", evidence)
        self.assertIsNone(self.state.get("approval", job["id"]))

    def test_missing_patch_prevents_review_transition(self):
        job = self.job()
        self.state.claim("worker")
        evidence = self.candidate(job)
        for phase in ("development", "verification", "qa", "operations"):
            self.state.progress(job["id"], "worker", phase, evidence["candidate"])
        Path(evidence["patch"]).unlink()
        with self.assertRaises(CouncilError):
            self.state.finish(job["id"], "worker", "review", evidence)
        self.assertIsNone(self.state.get("approval", job["id"]))

    def test_changed_patch_and_mismatched_approval_prevent_revision_and_acceptance(self):
        job = self.job()
        self.review(job)
        key = job["id"]
        patch_file = Path(self.state.job(key)["result"]["patch"])
        data = patch_file.read_bytes()
        patch_file.write_bytes(data + b"changed")
        for change in ("patch", "approval"):
            if change == "approval":
                patch_file.write_bytes(data)
                approval = self.state.get("approval", key)
                approval["artifact_hash"] = "unrelated"
                self.state.put("approval", approval)
            with self.assertRaises(CouncilError):
                self.service.revise(key, "try again")
            with self.assertRaises(CouncilError):
                self.service.accept(key)
            self.assertEqual("review", self.state.job(key)["state"])
            self.assertEqual([], self.state.items("revision"))

    def test_acceptance_note_recorded_as_scoped_founder_decision(self):
        job = self.job()
        self.review(job)
        self.service.decide_approval(job["id"], "accepted", "Matches the brief")
        self.assertEqual("Matches the brief", self.state.get("approval", job["id"])["resolution"])
        decision, = self.pm.get_project("alpha")["decisions"]
        self.assertEqual("founder", decision["agent"])
        self.assertTrue(decision["accepted"])
        self.assertFalse(decision["integrated"])
        self.assertEqual("Matches the brief", decision["reasoning"])
        self.assertEqual(self.state.job(job["id"])["result"]["artifact_hash"], decision["artifact_hash"])

    def test_cancelled_review_leaves_no_card_or_pending_approval(self):
        job = self.job()
        self.review(job)
        self.state.cancel(job["id"])
        self.assertEqual("cancelled", self.state.get("approval", job["id"])["status"])
        self.assertEqual("cancelled", self.pm.get_project("alpha")["status"])
        self.assertEqual([], self.board.get_all_tasks())
        with self.assertRaises(CouncilError):
            self.service.accept(job["id"])
        resumed = self.service.resume(job["id"])
        self.assertEqual("queued", resumed["state"])
        self.assertEqual(job["id"], self.board.get_column("to-do")[0]["id"])

    def test_revise_resets_board_and_keeps_original_operation_id(self):
        job = self.state.submit("alpha", "first task", "original")
        self.review(job)
        revised = self.service.revise(job["id"], "new requirements")
        self.assertEqual("superseded", self.state.get("approval", job["id"])["status"])
        self.assertEqual("queued", self.pm.get_project("alpha")["status"])
        self.assertEqual("new requirements", self.board.get_column("to-do")[0]["description"])
        self.assertEqual(0, revised["metrics"]["cycle_attempts"])
        self.assertEqual(job["id"], self.state.submit("alpha", "first task", "original")["id"])

    def test_accepting_old_task_preserves_a_running_task_and_project_phase(self):
        first = self.job()
        self.review(first)
        active = self.job()
        self.state.claim("worker")
        self.state.progress(active["id"], "worker", "development")
        self.service.accept(first["id"])
        project = self.pm.get_project("alpha")
        self.assertEqual(active["id"], project["current_job_id"])
        self.assertEqual("development", project["phase"])
        self.assertEqual("done", self.state.get("task", first["id"])["run_state"])
        self.assertEqual(active["id"], self.board.get_column("in-progress")[0]["id"])
        with self.assertRaises(CouncilError):
            self.board.move_task(first["id"], "review")

    def test_blocked_task_cancel_resolves_blocker_and_preserves_history(self):
        job_id = self.job()["id"]
        self.state.claim("worker")
        self.state.finish(job_id, "worker", "blocked", {"error": "Missing prerequisite"})
        self.assertEqual("blocked", self.pm.get_project("alpha")["status"])
        self.assertEqual("open", self.state.get("blocker", job_id)["status"])
        self.state.cancel(job_id)
        self.assertEqual("resolved", self.state.get("blocker", job_id)["status"])
        self.assertEqual("Missing prerequisite", self.state.job(job_id)["result"]["error"])

    def test_expired_owner_cannot_charge_or_renew_and_failures_are_visible(self):
        job_id = self.job()["id"]
        for _ in range(3):
            self.state.claim("worker", seconds=-1)
            self.assertFalse(self.state.heartbeat(job_id, "worker"))
            with self.assertRaises(CouncilError):
                self.state.reserve(job_id, "dev", "mock", 0.1)
        self.assertIsNone(self.state.claim("worker"))
        self.assertEqual("failed", self.state.get("task", job_id)["run_state"])
        self.assertEqual("failed", self.pm.get_project("alpha")["status"])
        self.assertIn("exhausted", self.state.job(job_id)["result"]["error"])

    def test_retry_outcome_cannot_bypass_three_attempt_limit(self):
        job_id = self.job()["id"]
        for _ in range(3):
            self.state.claim("worker")
            self.state.finish(job_id, "worker", "queued", {"error": "Transient outage"})
        self.assertIsNone(self.state.claim("worker"))
        self.assertEqual("failed", self.state.job(job_id)["state"])


class MonthlyBudgetTests(Fixture):
    def test_cap_is_atomic_across_jobs_and_conversations(self):
        from core.agent_runner import AgentRunner
        runner = AgentRunner(self.source / "config")
        identifiers = [self.job()["id"] for _ in range(10)] + [runner._conversation_job() for _ in range(2)]

        def reserve(job_id):
            try:
                return self.state.reserve(job_id, "agent", "mock", 2)
            except CouncilError as error:
                self.assertIn("Monthly", str(error))
                return None

        with ThreadPoolExecutor(max_workers=4) as pool:
            calls = [value for value in pool.map(reserve, identifiers) if value]
        self.assertEqual(10, len(calls))
        self.assertEqual(20, self.state.monthly_usage()["committed_cost"])
        self.state.settle(calls[0], None)
        self.assertEqual(20, self.state.monthly_usage()["committed_cost"])
        self.state.settle(calls[0], 0.50)
        self.assertEqual(18.5, self.state.monthly_usage()["committed_cost"])
        with self.assertRaises(CouncilError):
            self.state.settle(calls[0], 0)
        self.state.reserve(self.job()["id"], "dev", "mock", 1.5)
        self.assertEqual(20, self.state.monthly_usage()["committed_cost"])

    @patch.dict(os.environ, {"COUNCIL_TIMEZONE": "Asia/Kolkata"})
    def test_month_rollover_uses_call_time_despite_later_settlement(self):
        old = datetime(2026, 12, 31, 23, 59, tzinfo=local_zone())
        new = datetime(2027, 1, 1, 0, 1, tzinfo=local_zone())
        job_id = self.job()["id"]
        with patch("core.state.local_now", return_value=old):
            call = self.state.reserve(job_id, "agent", "mock", 1.2)
        with patch("core.state.local_now", return_value=new):
            self.state.settle(call, 0.8, {"at": new.isoformat(), "duration_seconds": 3})
            self.state.reserve(job_id, "agent", "mock", 0.5)
            self.assertEqual({"month": "2027-01", "committed_cost": 0.5, "budget": 20.0},
                             self.state.monthly_usage())
            self.assertEqual(0.8, self.state.monthly_usage(at=old)["committed_cost"])
        details = json.loads(self.state.job(job_id)["calls"][0]["details"])
        self.assertEqual(old, datetime.fromisoformat(details["at"]))
        self.assertEqual(3, details["duration_seconds"])

    def test_legacy_settlements_use_job_time_if_call_time_was_lost(self):
        job_id = self.job()["id"]
        call = self.state.reserve(job_id, "agent", "mock", 1)
        with self.state.transaction() as db:
            db.execute("UPDATE calls SET actual=0.5, details='{}' WHERE id=?", (call,))
            db.execute("UPDATE jobs SET created='2023-06-15T10:00:00Z' WHERE id=?", (job_id,))
        self.assertEqual(0.0, self.state.monthly_usage(at=datetime(2023, 7, 15))["committed_cost"])
        self.assertEqual(0.5, self.state.monthly_usage(at=datetime(2023, 6, 15))["committed_cost"])


class ManagerDeliveryTests(Fixture):
    def test_rename_and_name_reuse_route_to_original_project(self):
        message = MessageBus(self.source).send(
            "chief-of-staff", "manager", "task-assignment", "created",
            {"project": "alpha", "requirements": "Change", "mode": "council"})
        self.pm.update_project("alpha", name="renamed")
        self.pm.create_project("alpha", "New", "Unrelated")
        self.service.drain_messages()
        self.service.drain_messages()
        job, = self.state.jobs()
        self.assertEqual(self.p["id"], job["project_id"])
        self.assertEqual(job["id"], self.state.get("message", message.id)["job_id"])
        self.assertEqual("council", job["payload"]["mode"])
        self.assertEqual("created", self.pm.get_project("alpha")["phase"])

    def test_invalid_assignments_do_not_overwrite_alerts_or_stop_the_queue(self):
        bus = MessageBus(self.source)
        alert = bus.send("qa", "manager", "blocker", "qa", {"project": "alpha", "message": "Tests failed"})
        invalid = [bus.send("qa", "manager", "task-assignment", "created", content)
                   for content in ("bad input", {"project": "alpha", "requirements": ["bad"]},
                                   {"project": "alpha", "mode": "unknown"})]
        bus.send("chief-of-staff", "manager", "task-assignment", "created",
                 {"project": "alpha", "requirements": "valid"})
        self.service.drain_messages()
        self.assertEqual("Tests failed", self.state.get("blocker", alert.id)["message"])
        self.assertTrue(all(self.state.get("blocker", m.id) for m in invalid))
        self.assertEqual(["valid"], [job["payload"]["brief"] for job in self.state.jobs()])
        self.assertEqual([], bus.get_inbox("manager"))
