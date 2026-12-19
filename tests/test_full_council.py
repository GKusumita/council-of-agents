"""Offline full-council integration tests with real file copies, SQLite and unittest subprocesses."""
import json
from pathlib import Path
import threading
import time

from core.background_workers import Runtime
from core.council_workflow import CouncilWorkflow
from core.execution import artifact_hash
from core.provider import ProviderError
from core.state import valid_evidence
from test_repairs import Fixture


TEST = """import unittest
from calc import add
class Addition(unittest.TestCase):
    def test_add(self):
        self.assertEqual(5, add(2, 3))
"""


class CouncilProvider:
    """Use a different implementation per developer and judge only observed artifacts."""
    def __init__(self, state, *, stale=False, reject=0, fail_second=False):
        self.state = state
        self.stale = stale
        self.reject = reject
        self.fail_second = fail_second
        self.both_started = threading.Barrier(2, timeout=10)
        self.packets = []

    def complete(self, job_id, agent, messages, **kwargs):
        packet = json.loads(messages[0]["content"].splitlines()[-1])
        self.packets.append((agent, packet))
        call = self.state.reserve(job_id, agent, "fixture", 0.01)
        self.state.settle(call, 0.005, {"mock": True})
        if agent in ("dev-agent-1", "dev-agent-2"):
            self.both_started.wait()
            body = "a + b" if agent == "dev-agent-1" else "sum((a, b))"
            if self.fail_second and agent == "dev-agent-2":
                body = "a - b"
            if packet["brief"]["revision"]:
                edits = {"README.md": f"Use add(a, b) for {body}.\n"}
            else:
                tests = TEST
                repairs = self.state.job(job_id)["payload"].get("repair_cycles", 0)
                for n in range(1, repairs + 1):
                    tests += f"    def test_negative_{n}(self): self.assertEqual(0, add(-{n}, {n}))\n"
                edits = {"calc.py": f"def add(a, b):\n    return {body}\n", "tests/test_calc.py": tests}
            return {"actions": [{"tool": "write", "path": k, "content": v} for k, v in edits.items()],
                    "finished": True, "summary": body}
        if agent == "local-judge":
            selected = packet["options"]["dev-agent-2"]
            digest = "0" * 64 if self.stale else selected["artifact_hash"]
            return {"passed": True, "winner": "dev-agent-2", "artifact_hash": digest,
                    "rationale": "Both pass. Prefer the implementation using sum.", "findings": []}
        accepted = True
        if agent == "global-judge" and self.reject > 0:
            accepted = False
            self.reject -= 1
        return {"passed": accepted, "artifact_hash": packet["artifact_hash"],
                "rationale": "Verified" if accepted else "Missing edge case",
                "findings": [] if accepted else ["Check negative inputs"]}


class CouncilTests(Fixture):
    def submit(self):
        return self.service.submit("alpha", "Implement add(a, b)", "full-run", mode="council")

    def review(self, workflow):
        job = self.state.claim("owner")
        result = workflow.run(job)
        self.state.finish(job["id"], "owner", "review", result)
        return result

    def test_independent_competition_review_and_cumulative_revision(self):
        job = self.submit()
        model = CouncilProvider(self.state)
        workflow = CouncilWorkflow(self.state, model)
        evidence = self.review(workflow)
        self.assertTrue(valid_evidence(evidence))
        self.assertEqual("dev-agent-2", evidence["winner"])
        options = {a["agent"]: a["artifact_hash"] for a in evidence["alternatives"]}
        self.assertNotEqual(options["dev-agent-1"], options["dev-agent-2"])
        self.assertEqual(options["dev-agent-2"], artifact_hash(evidence["candidate"]))
        self.assertEqual(1, evidence["reports"]["tests"]["successes"])
        packets = dict(model.packets)
        self.assertEqual(packets["dev-agent-1"]["brief"], packets["dev-agent-2"]["brief"])
        self.assertEqual({"judge", "verification", "qa", "operations"},
                         set(packets["global-judge"]["prior_reports"]))
        self.assertNotIn("prior_reports", packets["qa"])
        self.assertEqual("pending", self.state.get("approval", job["id"])["status"])
        lesson, = self.pm.get_project("alpha")["lessons_learned"]
        self.assertFalse(lesson["accepted"])
        self.assertEqual(evidence["reports"]["judge"]["rationale"], lesson["lesson"])
        self.assertEqual("review", self.pm.get_project("alpha")["phase"])
        self.assertEqual(7, self.state.job(job["id"])["metrics"]["calls"])
        self.service.revise(job["id"], "Document add() usage")
        revised = self.review(workflow)
        diff = Path(revised["patch"]).read_text(encoding="utf-8")
        self.assertIn("README.md", diff)
        self.assertIn("return sum((a, b))", diff)
        self.assertNotIn("README.md", evidence["manifest"])
        accepted = self.service.accept(job["id"], "Reviewed both code and usage")
        self.assertEqual("done", accepted["state"])
        self.assertEqual(14, accepted["metrics"]["calls"])
        self.assertAlmostEqual(0.07, accepted["committed_cost"])
        self.assertEqual(2, accepted["budget"])
        self.assertFalse(any(self.pm.get_workspace_path("alpha").iterdir()))

    def test_local_choice_must_match_tested_hash(self):
        job = self.submit()
        model = CouncilProvider(self.state, stale=True)
        with self.assertRaisesRegex(ProviderError, "stale local judge"):
            CouncilWorkflow(self.state, model).run(self.state.claim("owner"))
        self.assertNotIn("verification", dict(model.packets))
        self.assertIsNone(self.state.get("approval", job["id"]))

    def test_local_choice_cannot_select_a_failing_implementation(self):
        self.submit()
        model = CouncilProvider(self.state, fail_second=True)
        with self.assertRaisesRegex(ProviderError, "eligible"):
            CouncilWorkflow(self.state, model).run(self.state.claim("owner"))
        self.assertEqual(["dev-agent-1"], dict(model.packets)["local-judge"]["eligible"])
        self.assertNotIn("global-judge", dict(model.packets))

    def test_global_judge_rejection_gets_bounded_repair_and_fresh_reviews(self):
        job = self.submit()
        model = CouncilProvider(self.state, reject=1)
        result = self.review(CouncilWorkflow(self.state, model))
        self.assertEqual(1, result["repairs"])
        self.assertEqual(2, result["reports"]["tests"]["successes"])
        self.assertEqual(14, self.state.job(job["id"])["metrics"]["calls"])
        feedback = dict(model.packets)["dev-agent-1"]["history"][0]["feedback"]
        self.assertIn("Check negative inputs", feedback["global_judge"]["findings"])

    def test_worker_blocks_after_two_unsuccessful_repairs(self):
        job = self.submit()
        model = CouncilProvider(self.state, reject=3)
        # Only this fixture's temporary database and deterministic provider are used.
        runtime = Runtime(self.source, provider=model).start()
        try:
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                current = self.state.job(job["id"])
                if current["state"] not in ("running", "queued"):
                    break
                time.sleep(0.1)
            self.assertEqual("blocked", current["state"], current.get("result"))
            self.assertIn("repair cycles exhausted", current["result"]["error"])
            self.assertEqual("open", self.state.get("blocker", job["id"])["status"])
            self.assertEqual(2, current["payload"]["repair_cycles"])
            self.assertIsNone(self.state.get("approval", job["id"]))
            self.assertEqual(1, len(self.state.jobs()))
        finally:
            runtime.close()
