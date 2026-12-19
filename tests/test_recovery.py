import json
import os
from pathlib import Path
import subprocess
import sys
import time
from unittest.mock import patch
from test_repairs import Fixture
import test_workflow
from core.context import project_context
from core.execution import snapshot
from core.runtime_paths import contained, CouncilError
from core.workflow import Workflow

class RecoveryTests(Fixture):
    def test_repair_limit_survives_retry(self):
        job=self.job()
        self.state.claim("owner")
        self.state.consume_repair(job["id"],"owner")
        self.state.finish(job["id"],"owner","queued",{"error":"temporary failure"})
        self.state.claim("next-owner")
        self.state.consume_repair(job["id"],"next-owner")
        with self.assertRaisesRegex(CouncilError,"repair cycles exhausted"):
            self.state.consume_repair(job["id"],"next-owner")

    def test_multiturn_calls_share_one_budget_and_failure_is_not_answered(self):
        from core.agent_runner import AgentRunner
        runner=AgentRunner(self.source/"config")
        runner.client=True
        def complete(job_id,agent,*args,**kwargs):
            call=self.state.reserve(job_id,agent,"fixture",0.8)
            self.state.settle(call,0.8)
            return "ok"
        with patch.object(runner.provider,"complete",side_effect=complete):
            with self.assertRaisesRegex(CouncilError,"budget exhausted"):
                runner.multi_turn_conversation("dev-agent-1",["one","two","three"])
        jobs=self.state.jobs()
        self.assertEqual(1,len(jobs))
        self.assertEqual(1.6,jobs[0]["committed_cost"])
        self.assertEqual("failed",jobs[0]["state"])

    def test_approval_resolution_persists_beyond_activity_window(self):
        self.state.put("approval",dict(id="approval",status="pending",content="request"))
        for n in range(201):
            with self.state.transaction() as db:
                self.state.event(db,"noise",str(n),{})
        self.service.decide_approval("approval","rejected","Not required")
        self.assertEqual("rejected",self.state.get("approval","approval")["status"])

    def test_python_dunder_filename_is_allowed(self):
        (self.source/"__init__.py").write_text("# package\n")
        target=self.root/"copy"
        snapshot(self.source,target)
        self.assertTrue((target/"__init__.py").exists())

    def test_backslash_cannot_bypass_acceptance_protection(self):
        from core.execution import FileTools
        with self.assertRaises(CouncilError):
            FileTools(self.source).apply({"tool":"write","path":"tests\\test_acceptance_archive.py","content":""})

    def test_unicode_context_stays_bounded(self):
        data=project_context(self.state,self.p["id"],"漢"*10000)
        self.assertLessEqual(len(json.dumps(data).encode()),12000)

    def test_resume_preserves_cancelled_checkpoint_and_cost(self):
        job=self.job()
        claimed=self.state.claim("owner")
        self.state.progress(job["id"],"owner","development",str(self.state.paths.executions/"candidate"))
        call=self.state.reserve(job["id"],"dev","test",0.3)
        self.state.cancel(job["id"])
        resumed=self.service.resume(job["id"])
        self.assertEqual(0.3,resumed["committed_cost"])
        self.assertIn("checkpoint",resumed["payload"])
        self.assertEqual(0,resumed["cancel"])

    def test_junction_escape_rejected(self):
        if os.name != "nt":
            self.skipTest("Windows junction check")
        outside=self.root/"outside"
        outside.mkdir()
        link=self.source/"escape"
        subprocess.run(["cmd","/c","mklink","/J",str(link),str(outside)],check=True,capture_output=True)
        try:
            with self.assertRaises(CouncilError):
                contained(self.source,"escape/target.py")
        finally:
            link.rmdir()

    def test_test_runner_terminates_descendants(self):
        if os.name != "nt":
            self.skipTest("Windows Job Object check")
        from core.execution import run_tests
        candidate=self.root/"candidate"
        (candidate/"tests").mkdir(parents=True)
        (candidate/"tests/test_child.py").write_text(
            "import subprocess,sys,time,unittest\nfrom pathlib import Path\n"
            "class T(unittest.TestCase):\n def test_child(self):\n"
            "  p=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'])\n"
            "  Path('child.pid').write_text(str(p.pid))\n  time.sleep(60)\n")
        with self.assertRaisesRegex(CouncilError,"timed out"):
            run_tests(candidate,timeout=2)
        pid=int((candidate/"child.pid").read_text())
        import ctypes
        from ctypes import wintypes
        kernel=ctypes.WinDLL("kernel32",use_last_error=True)
        kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]
        kernel.OpenProcess.restype=wintypes.HANDLE
        kernel.GetExitCodeProcess.argtypes=[wintypes.HANDLE,ctypes.POINTER(wintypes.DWORD)]
        kernel.CloseHandle.argtypes=[wintypes.HANDLE]
        handle=kernel.OpenProcess(0x1000,False,pid)
        if handle:
            code=wintypes.DWORD()
            kernel.GetExitCodeProcess(handle,ctypes.byref(code))
            kernel.CloseHandle(handle)
            self.assertNotEqual(259,code.value,"Descendant is still running")

class CumulativePatchTests(Fixture):
    source_fixture = test_workflow.WorkflowTests.source_fixture
    def test_revision_patch_retains_initial_change(self):
        source=self.source_fixture()
        job=self.service.submit("alpha","Fix addition","cumulative",source)
        result=Workflow(self.state,test_workflow.FakeProvider(self.state)).run(self.state.claim("owner"))
        self.state.finish(job["id"],"owner","review",result)
        self.service.revise(job["id"],"Verify again")
        revised=Workflow(self.state,test_workflow.FakeProvider(self.state)).run(self.state.claim("owner"))
        text=Path(revised["patch"]).read_text()
        self.assertIn("-    return a-b",text)
        self.assertIn("+    return a+b",text)
