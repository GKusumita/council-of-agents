import json
import os
from pathlib import Path
import re
import subprocess
import sys
from test_repairs import Fixture
from core.workflow import Workflow
from core.runtime_paths import CouncilError
from core.ownership import RuntimeOwner
from core.state import uid

class FakeProvider:
    def __init__(self,state,stale=False):
        self.state,self.stale=state,stale
    def complete(self,job_id,agent,messages,**kwargs):
        call=self.state.reserve(job_id,agent,"fixture",0.01)
        self.state.settle(call,0.005,{"mock":True})
        if agent == "dev-agent-1":
            return {"actions":[{"tool":"write","path":"calc.py","content":"def add(a,b):\n    return a+b\n"}],
                    "finished":True,"summary":"Correct addition"}
        digest=re.search(r'"artifact_hash": "([a-f0-9]+)"',messages[0]["content"]).group(1)
        return {"passed":True,"artifact_hash":"stale" if self.stale else digest,"findings":[]}

class WorkflowTests(Fixture):
    def source_fixture(self):
        path=self.pm.get_workspace_path("alpha")
        (path/"tests").mkdir()
        (path/"calc.py").write_text("def add(a,b):\n    return a-b\n")
        (path/"tests/test_calc.py").write_text("import unittest\nfrom calc import add\nclass T(unittest.TestCase):\n def test_add(self):\n  self.assertEqual(5,add(2,3))\n")
        return path

    def test_complete_local_workflow_and_revision_budget(self):
        source=self.source_fixture()
        job=self.service.submit("alpha","Fix addition",uid(),source)
        claimed=self.state.claim("owner")
        result=Workflow(self.state,FakeProvider(self.state)).run(claimed)
        self.state.finish(job["id"],"owner","review",result)
        self.assertEqual("review",self.state.job(job["id"])["state"])
        self.assertIn("return a+b",Path(result["patch"]).read_text())
        self.assertIn("return a-b",(source/"calc.py").read_text())
        cost=self.state.job(job["id"])["committed_cost"]
        revised=self.service.revise(job["id"],"Keep tests green")
        self.assertEqual(cost,revised["committed_cost"])
        self.assertEqual(2,revised["budget"])

    def test_stale_review_cannot_complete(self):
        source=self.source_fixture()
        job=self.service.submit("alpha","Fix addition",uid(),source)
        claimed=self.state.claim("owner")
        with self.assertRaisesRegex(CouncilError,"stale review"):
            Workflow(self.state,FakeProvider(self.state,True)).run(claimed)
        self.assertNotEqual("review",self.state.job(job["id"])["state"])

    def test_owner_excludes_second_process(self):
        lock=RuntimeOwner(self.state.paths.root).acquire()
        try:
            code = ("from pathlib import Path;from core.ownership import RuntimeOwner;"
                    "RuntimeOwner(Path(" + repr(str(self.state.paths.root)) + ")).acquire()")
            result=subprocess.run([sys.executable,"-B","-c",code],cwd=Path(__file__).resolve().parents[1],
                                  capture_output=True,text=True,timeout=15)
            self.assertNotEqual(0,result.returncode)
            self.assertIn("Another runtime",result.stderr)
        finally:
            lock.close()
