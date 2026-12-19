import concurrent.futures
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from core.state import State, uid, valid_evidence
from core.runtime_paths import CouncilError, contained, identifier
from core.project_manager import ProjectManager
from core.kanban import KanbanBoard
from core.message_bus import MessageBus
from core.service import CouncilService
from core.execution import snapshot, artifact_hash, FileTools, run_tests, package
from core.provider import OpenRouter, ProviderError
from core.context import project_context
from core.migration import migrate, verify_restore
from core.local_time import local_datetime

ROOT = Path(__file__).resolve().parents[1]

class Fixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="council-regression-")
        self.root = Path(self.temp.name)
        self.env = patch.dict(os.environ, {"COUNCIL_STATE_ROOT":str(self.root/"state"),
                                         "OPENROUTER_API_KEY":"YOUR_OPENROUTER_API_KEY"})
        self.env.start()
        self.source = self.root/"source"
        (self.source/"config").mkdir(parents=True)
        (self.source/"config/agents.yaml").write_text(
            "agents:\n  dev-agent-1:\n    model: test/model\n    system_prompt: Unchanged prompt\n")
        self.pm = ProjectManager(self.source)
        self.pm.create_project("alpha", "Founder", "Build a tested change")
        self.p = self.pm.get_project("alpha")
        self.state = self.pm.state
        self.board = KanbanBoard(self.source/"projects/master")
        self.service = CouncilService(self.source)

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def job(self):
        return self.service.submit("alpha", "Fix the function", uid())

class TaskTests(Fixture):
    def test_priority_reorders_after_update(self):
        low = self.board.add_task("promote", priority="low")
        self.board.add_task("high", priority="high")
        self.board.update_task(low["id"], priority="critical")
        self.assertEqual(low["id"], self.board.get_column("to-do")[0]["id"])
        self.assertEqual(4, self.board.get_column("to-do")[0]["priority_value"])

    def test_invalid_priority_and_mutation_rejected(self):
        task=self.board.add_task("task")
        for kwargs in ({"priority":"urgent"},{"column":"done"},{"project_id":"fake"},{"job_id":"fake"}):
            with self.assertRaises(CouncilError):
                self.board.update_task(task["id"], **kwargs)

    def test_personal_task_move_and_search(self):
        task=self.board.add_task("Review report")
        self.board.move_task(task["id"], "done")
        self.assertEqual(1, len(self.board.search_tasks("report")))
        self.assertEqual(1, self.board.get_board_summary()["metadata"]["completed_tasks"])

    def test_managed_done_requires_acceptance(self):
        job=self.job()
        with self.assertRaises(CouncilError):
            self.board.move_task(job["id"],"done")

    def test_archives_retain_both_batches_and_empty_is_noop(self):
        for title in ("one","two"):
            self.board.add_task(title,column="done")
            self.board.clear_done()
        before=self.state.items("task")
        self.assertEqual(0,self.board.clear_done()["archived"])
        self.assertEqual(before,self.state.items("task"))
        self.assertEqual(2,len(before))

    def test_parallel_task_creation_loses_nothing(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(lambda i:self.board.add_task(str(i)),range(40)))
        self.assertEqual(40,len(self.board.get_all_tasks()))

    def test_concurrent_decisions_retained(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(lambda i:self.pm.add_decision("alpha","development",str(i),"manager","reason"),range(30)))
        self.assertEqual(30,len(self.pm.get_project("alpha")["decisions"]))

    def test_rename_preserves_all_references(self):
        task=self.board.add_task("work",project="alpha")
        msg=MessageBus(self.source).send("manager","qa","qa-request","qa",{"project":"alpha"})
        self.pm.add_decision("alpha","created","decision","founder","accepted")
        self.pm.update_project("alpha",name="beta")
        self.assertEqual(self.p["id"],self.pm.get_project("beta")["id"])
        self.assertEqual(task["id"],self.board.get_tasks_by_project("beta")[0]["id"])
        self.assertEqual(self.p["id"],self.state.get("message",msg.id)["project_id"])
        self.assertEqual(1,len(self.pm.get_project("beta")["decisions"]))

    def test_illegal_phase_and_direct_status_rejected(self):
        with self.assertRaises(CouncilError): self.pm.update_project_phase("alpha","qa")
        with self.assertRaises(CouncilError): self.pm.update_project("alpha",phase="done")
        self.pm.update_project_phase("alpha","briefed")
        self.pm.update_project_phase("alpha","development")
        with self.assertRaises(CouncilError): self.pm.update_project_phase("alpha","verification")

    def test_delete_archives_does_not_remove_files(self):
        path=self.pm.get_workspace_path("alpha")/"keep.py"
        path.write_text("value=1")
        self.pm.delete_project("alpha")
        self.assertTrue(path.exists())
        self.assertIsNone(self.pm.get_project("alpha"))

class MessageTests(Fixture):
    def test_human_read_preserves_delivery(self):
        bus=MessageBus(self.source)
        m=bus.send("chief-of-staff","manager","task-assignment","created",{"project":"alpha","requirements":"task"})
        bus.mark_seen(m.id)
        self.assertEqual(1,len(bus.get_inbox("manager")))
        self.assertTrue(self.state.get("message",m.id)["founder_read"])

    def test_receipt_does_not_ack(self):
        bus=MessageBus(self.source)
        bus.send("chief-of-staff","manager","task-assignment","created",{"project":"alpha"})
        bus.get_inbox("manager")
        self.assertEqual(1,len(bus.get_inbox("manager")))

    def test_assignment_and_ack_transaction_no_duplicate(self):
        bus=MessageBus(self.source)
        m=bus.send("chief-of-staff","manager","task-assignment","created",{"project":"alpha","requirements":"task"})
        self.service.drain_messages(); self.service.drain_messages()
        self.assertEqual(1,len(self.state.jobs()))
        self.assertTrue(self.state.get("message",m.id)["processed"])

    def test_ambiguous_assignment_becomes_blocker(self):
        bus=MessageBus(self.source)
        m=bus.send("chief-of-staff","manager","task-assignment","created",{"from_founder":"do something"})
        self.service.drain_messages()
        self.assertEqual("open",self.state.get("blocker",m.id)["status"])
        self.assertFalse(self.state.jobs())

    def test_blocker_outlives_200_events_and_resolves(self):
        bus=MessageBus(self.source)
        m=bus.send("qa","manager","blocker","qa",{"message":"fix me","project":"alpha"})
        for i in range(205):
            bus.record_event("manager","general","completed",{"number":i})
        self.assertEqual("open",self.state.get("blocker",m.id)["status"])
        self.state.resolve_blocker(m.id,"Fixed and checked")
        self.assertEqual("resolved",self.state.get("blocker",m.id)["status"])

class RecoveryTests(Fixture):
    def test_duplicate_submission_returns_same_job(self):
        a=self.service.submit("alpha","task","same")
        b=self.service.submit("alpha","task","same")
        self.assertEqual(a["id"],b["id"])

    def test_one_claim_per_project(self):
        self.job(); self.job()
        self.assertIsNotNone(self.state.claim("owner-one"))
        self.assertIsNone(self.state.claim("owner-two"))

    def test_expired_claim_recovered_and_old_owner_rejected(self):
        job=self.job()
        self.state.claim("old",seconds=-1)
        recovered=self.state.claim("new")
        self.assertEqual(job["id"],recovered["id"])
        with self.assertRaises(CouncilError):
            self.state.finish(job["id"],"old","blocked",{"error":"stale"})

    def test_retry_limit(self):
        job=self.job()
        for _ in range(3): self.state.claim("owner",seconds=-1)
        self.assertIsNone(self.state.claim("owner"))
        self.assertEqual("failed",self.state.job(job["id"])["state"])

    def test_cancel_prevents_calls_and_ack(self):
        job=self.job(); self.state.claim("owner"); self.state.cancel(job["id"])
        with self.assertRaises(CouncilError): self.state.reserve(job["id"],"dev","model",0.1)
        with self.assertRaises(CouncilError): self.state.finish(job["id"],"owner","blocked",{})

    def test_transaction_rolls_back(self):
        with self.assertRaises(RuntimeError):
            with self.state.transaction() as db:
                self.state.put("lesson",dict(id="rollback",project_id=self.p["id"]),db)
                raise RuntimeError()
        self.assertIsNone(self.state.get("lesson","rollback"))

    def test_budget_reservation_is_atomic(self):
        job=self.job()
        def reserve(_):
            try: self.state.reserve(job["id"],"dev","model",0.75); return True
            except CouncilError: return False
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            accepted=list(pool.map(reserve,range(6)))
        self.assertEqual(2,sum(accepted))

    def test_unknown_billing_retains_reservation(self):
        job=self.job()
        call=self.state.reserve(job["id"],"dev","model",1.9)
        self.state.settle(call,None,{"reason":"timeout"})
        with self.assertRaises(CouncilError): self.state.reserve(job["id"],"dev","model",0.2)

    def test_no_success_without_complete_evidence(self):
        job=self.job();self.state.claim("owner")
        for result in ({}, {"artifact_hash":"hash","reports":{}}, {"simulated":True}):
            with self.assertRaises(CouncilError):
                self.state.finish(job["id"],"owner","review",result)

class BoundaryTests(Fixture):
    def test_identifiers_reject_traversal_windows_names(self):
        for bad in ("..","../outside","C:/windows","con","LPT1","abc.","a:b"):
            with self.assertRaises(CouncilError): identifier(bad)
            with self.assertRaises(CouncilError): self.pm.delete_project(bad)

    def test_file_boundaries(self):
        for bad in ("../outside.py","C:/outside.py","/outside.py","safe/../../bad.py","a:b.py","con.py"):
            with self.assertRaises(CouncilError): contained(self.root,bad)

    def test_tool_rejects_credentials_and_shell(self):
        tools=FileTools(self.source)
        for path in ("config/settings.yaml",".env","google-token.json"):
            with self.assertRaises(CouncilError): tools.apply({"tool":"read","path":path})
        with self.assertRaises(CouncilError): tools.apply({"tool":"shell","command":"echo hello"})

    def test_snapshot_excludes_credentials(self):
        (self.source/".env").write_text("fake")
        (self.source/"safe.py").write_text("x=1")
        snapshot(self.source,self.root/"copy")
        self.assertFalse((self.root/"copy/.env").exists())
        self.assertFalse((self.root/"copy/config").exists())
        self.assertTrue((self.root/"copy/safe.py").exists())

    def test_missing_tests_fail_closed(self):
        path=self.root/"candidate";(path/"tests").mkdir(parents=True)
        result=run_tests(path)
        self.assertFalse(result["passed"])

    def test_real_tests_and_clean_child_environment(self):
        path=self.root/"candidate";(path/"tests").mkdir(parents=True)
        (path/"tests/test_env.py").write_text("import os,unittest\nclass T(unittest.TestCase):\n def test_env(self):\n  self.assertNotIn('PRIVATE_TEST_SECRET',os.environ)\n")
        with patch.dict(os.environ,{"PRIVATE_TEST_SECRET":"not-for-child"}):
            result=run_tests(path)
        self.assertTrue(result["passed"],result["output"])

    def test_timeout_stops_process(self):
        path=self.root/"candidate";(path/"tests").mkdir(parents=True)
        (path/"tests/test_slow.py").write_text("import time\ntime.sleep(30)\n")
        with self.assertRaisesRegex(CouncilError,"timed out"): run_tests(path,timeout=0.3)

    def test_acceptance_rejects_stale_artifact(self):
        job=self.job();self.state.claim("owner")
        candidate=self.state.paths.executions/"candidate";candidate.mkdir()
        (candidate/"x.py").write_text("x=1")
        digest=artifact_hash(candidate)
        evidence=dict(artifact_hash=digest,candidate=str(candidate),
                      reports={r:dict(passed=True,artifact_hash=digest) for r in ("tests","qa","verification","judge")})
        self.state.finish(job["id"],"owner","review",evidence)
        (candidate/"x.py").write_text("x=2")
        with self.assertRaises(CouncilError): self.service.accept(job["id"])

    def test_project_context_does_not_leak(self):
        self.pm.create_project("beta","Other","private")
        self.pm.add_decision("beta","created","DO NOT LEAK","founder","")
        self.pm.add_decision("alpha","created","proposal","manager","")
        context=project_context(self.state,self.p["id"],"brief")
        self.assertNotIn("DO NOT LEAK",json.dumps(context))
        self.assertFalse(context["records"][0]["accepted"])

    def test_ist_midnight_and_due_date(self):
        local=local_datetime("2026-09-21T20:00:00+00:00")
        self.assertEqual("2026-09-22",local.date().isoformat())
        self.assertEqual(14,local_datetime("2026-09-21T14:00:00").hour)
        self.assertEqual(8,local_datetime("2026-09-21T14:00:00").astimezone(timezone.utc).hour)

class ProviderTests(Fixture):
    def provider(self, response):
        calls=[]
        def transport(route,payload=None):
            calls.append((route,payload))
            if route == "models": return {"data":[{"id":"test/model","pricing":{"prompt":"0.000001","completion":"0.000001"}}]}
            if isinstance(response,Exception): raise response
            return response
        provider=OpenRouter(self.source,transport)
        provider.key="test-fixture-only"
        return provider,calls

    def test_usage_accounting_and_original_prompt(self):
        provider,calls=self.provider({"choices":[{"finish_reason":"stop","message":{"content":"ok"}}],"usage":{"cost":0.001}})
        job=self.job()
        self.assertEqual("ok",provider.complete(job["id"],"dev-agent-1",[{"role":"user","content":"hello"}]))
        self.assertEqual("Unchanged prompt",calls[-1][1]["messages"][0]["content"])
        self.assertAlmostEqual(0.001,self.state.job(job["id"])["committed_cost"])

    def test_malformed_json_is_typed_failure(self):
        provider,_=self.provider({"choices":[{"message":{"content":"not json"}}],"usage":{"cost":0.001}})
        with self.assertRaises(ProviderError): provider.complete(self.job()["id"],"dev-agent-1",[],structured=True)

    def test_unknown_pricing_does_not_call_provider(self):
        provider,calls=self.provider({})
        provider.prices_at=time.time(); provider.prices={}
        with self.assertRaises(ProviderError): provider.complete(self.job()["id"],"dev-agent-1",[])
        self.assertEqual([],calls)

    def test_transient_error_has_no_hidden_retry(self):
        provider,calls=self.provider(ProviderError("timeout",True))
        job=self.job()
        with self.assertRaises(ProviderError): provider.complete(job["id"],"dev-agent-1",[])
        self.assertEqual(1,sum(route=="chat/completions" for route,_ in calls))
        self.assertGreater(self.state.job(job["id"])["committed_cost"],0)

class MigrationTests(unittest.TestCase):
    def test_import_backup_restore_and_idempotence(self):
        with tempfile.TemporaryDirectory(prefix="council-migrate-") as temp, patch.dict(os.environ,{"COUNCIL_STATE_ROOT":str(Path(temp)/"state")}):
            root=Path(temp)/"source";p=root/"projects/master/demo";p.mkdir(parents=True)
            (p/"project-overview.yaml").write_text("name: demo\nphase: done\n")
            (p.parent/"kanban.json").write_text(json.dumps({"columns":{"to-do":[{"id":"original","title":"old","project":"demo"}]}}))
            first=migrate(root);second=migrate(root)
            self.assertEqual(first["imported"],second["imported"])
            self.assertTrue(first["restore_verified"])
            self.assertTrue((p/"project-overview.yaml").exists())
            self.assertEqual("original",KanbanBoard(p.parent).get_all_tasks()[0]["id"])
            self.assertEqual("created",ProjectManager(root).get_project("demo")["phase"])

    def test_corrupt_restore_fails(self):
        with tempfile.TemporaryDirectory() as temp:
            bad=Path(temp)/"bad.sqlite";bad.write_text("not a database")
            with self.assertRaises(sqlite3.DatabaseError): verify_restore(bad)

class HTTPTests(Fixture):
    def test_routes_read_receipts_and_method(self):
        from fastapi.testclient import TestClient
        from dashboard.api import create_app
        with TestClient(create_app(self.source,run_worker=False)) as client:
            self.assertEqual(405,client.get("/api/kanban/move?task_id=x&column=done").status_code)
            task=client.post("/api/kanban/add",json={"title":"<img src=x onerror=alert(1)>"}).json()
            self.assertEqual(200,client.post("/api/kanban/move",json={"task_id":task["id"],"column":"done"}).status_code)
            self.assertEqual(409,client.post("/api/kanban/move",json={"task_id":task["id"],"column":"invalid"}).status_code)
            self.assertEqual(403,client.post("/api/kanban/add",json={"title":"cross"},headers={"Origin":"https://other.example"}).status_code)
            self.assertEqual(200,client.get("/").status_code)
            m=MessageBus(self.source).send("chief-of-staff","manager","task-assignment","created",{"project":"alpha"})
            client.post("/api/messages/"+m.id+"/mark-read")
            self.assertEqual(1,len(MessageBus(self.source).get_inbox("manager")))

    def test_import_does_not_start_worker(self):
        from dashboard.api import create_app
        app=create_app(self.source,run_worker=False)
        self.assertIsNone(self.state.get("runtime","worker"))

class IntegrityTests(unittest.TestCase):
    def test_agent_configuration_unchanged(self):
        from test_prompt_integrity import test_agent_configuration_is_unchanged
        test_agent_configuration_is_unchanged()
