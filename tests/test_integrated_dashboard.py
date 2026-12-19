"""Browser-facing project, approval, and download contracts, using only disposable state."""
from io import BytesIO
from pathlib import Path
import zipfile

from fastapi.testclient import TestClient

from agents.judge.global_judge import GlobalJudge
from agents.judge.local_judge import LocalJudge
from core.council_workflow import CouncilWorkflow
from core.runtime_paths import CouncilError
from core.workflow import Workflow
from dashboard.api import create_app
from test_full_council import CouncilProvider
from test_repairs import Fixture
from test_workflow import FakeProvider


class DashboardTests(Fixture):
    def setUp(self):
        super().setUp()
        self.client = self.enterContext(TestClient(create_app(self.source, run_worker=False)))

    def test_submit_review_download_and_detect_drift(self):
        self.assertEqual(200, self.client.get("/assets/council.css").status_code)
        job = self.client.post("/api/jobs", json={"project":"alpha", "brief":"Implement addition",
                                                  "operation_id":"http-full", "mode":"council"}).json()
        url = "/api/jobs/" + job["id"]
        self.assertEqual(409, self.client.get(url+"/download").status_code)
        result = CouncilWorkflow(self.state, CouncilProvider(self.state)).run(self.state.claim("worker"))
        self.state.finish(job["id"], "worker", "review", result)
        self.assertEqual("PASS", GlobalJudge(self.source).review_project("alpha")["overall_result"])
        self.assertEqual("PASS", LocalJudge(self.source).compare_solutions("alpha")["overall_result"])
        with zipfile.ZipFile(BytesIO(self.client.get(url+"/download").content)) as bundle:
            self.assertEqual({"candidate/calc.py", "candidate/tests/test_calc.py", "tests.log",
                              "changes.patch", "acceptance.json", "manifest.json"}, set(bundle.namelist()))
            self.assertEqual(Path(result["patch"]).read_bytes(), bundle.read("changes.patch"))
            self.assertEqual(Path(result["reports"]["tests"]["log"]).read_bytes(), bundle.read("tests.log"))
        log = Path(result["patch"]).parent / "tests.log"
        original = log.read_bytes()
        log.write_bytes(b"invalidated")
        self.assertEqual(409, self.client.post(url+"/accept", json={}).status_code)
        log.write_bytes(original)
        self.assertEqual("done", self.client.post(url+"/accept", json={}).json()["state"])
        self.assertTrue(self.client.get("/api/projects/alpha").json()["decisions"][0]["accepted"])
        self.assertEqual(200, self.client.get(url+"/download").status_code)
        Path(result["patch"]).write_text("changed")
        self.assertEqual(409, self.client.get(url+"/download").status_code)
        self.assertEqual("FAIL", GlobalJudge(self.source).review_project("alpha")["overall_result"])

    def test_standard_review_cannot_be_mistaken_for_a_global_verdict(self):
        from test_workflow import WorkflowTests
        source = WorkflowTests.source_fixture(self)
        job = self.service.submit("alpha","Fix addition","standard-run",source)
        result = Workflow(self.state, FakeProvider(self.state)).run(self.state.claim("worker"))
        self.state.finish(job["id"], "worker", "review", result)
        self.assertEqual("PASS", LocalJudge(self.source).compare_solutions("alpha")["overall_result"])
        self.assertEqual("FAIL", GlobalJudge(self.source).review_project("alpha")["overall_result"])

    def test_invalid_input_never_creates_a_run(self):
        for body in ({"message": []}, {"message":"hello", "agent":"missing"}):
            self.assertEqual(409, self.client.post("/api/chat", json=body).status_code)
        self.assertEqual(409, self.client.post("/api/jobs", json={
            "project":"alpha","brief":"Do something","operation_id":"broken","source":"unknown"
        }).status_code)
        self.assertEqual([], self.state.jobs())

    def test_continuation_is_explicit_project_scoped_and_rechecked_at_execution(self):
        from test_workflow import WorkflowTests
        source = WorkflowTests.source_fixture(self)
        initial = self.service.submit("alpha","Fix addition","first-run",source)
        workflow = Workflow(self.state, FakeProvider(self.state))
        result = workflow.run(self.state.claim("worker"))
        self.state.finish(initial["id"], "worker", "review", result)
        request = dict(project="alpha", operation_id="next-run", brief="Document the fix",
                       base_job_id=initial["id"])
        self.assertEqual(409, self.client.post("/api/jobs", json=request).status_code)
        self.service.accept(initial["id"])
        self.pm.create_project("beta", "Owner", "Unrelated")
        self.assertEqual(409, self.client.post("/api/jobs", json=dict(request,project="beta")).status_code)
        self.assertEqual(409, self.client.post("/api/jobs", json=dict(request,source="council")).status_code)
        followup = self.client.post("/api/jobs", json=request).json()
        self.assertEqual(initial["id"], followup["payload"]["revision_of"])
        self.assertEqual(followup["id"], self.client.post("/api/jobs", json=request).json()["id"])
        _, baseline, candidate = workflow._prepare_workspace(self.state.claim("worker"))
        self.assertIn("return a+b", (baseline / "calc.py").read_text())
        self.assertIn("return a-b", (source / "calc.py").read_text())
        (candidate / "calc.py").write_text("new work")
        self.assertIn("return a+b", (Path(result["candidate"]) / "calc.py").read_text())
        self.state.cancel(followup["id"])
        self.service.submit("alpha","More changes","more",base_job_id=initial["id"])
        (Path(result["candidate"]) / "calc.py").write_text("unverified change")
        with self.assertRaisesRegex(CouncilError, "changed after review"):
            workflow._prepare_workspace(self.state.claim("worker"))
