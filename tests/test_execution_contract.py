"""Execution boundaries, real test evidence, and brand-new Python projects."""
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from core.execution import FileTools, artifact_hash, package, run_tests, sensitive, snapshot
from core.runtime_paths import CouncilError
from core.workflow import Workflow
from test_repairs import Fixture, ROOT


class ExecutionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="execution-test-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.candidate = self.root / "candidate"
        (self.candidate / "tests").mkdir(parents=True)
        self.test_file = self.candidate / "tests/test_sample.py"

    def test_early_successful_exit_is_not_a_passing_suite(self):
        self.test_file.write_text("import os\nos._exit(0)\n")
        result = run_tests(self.candidate)
        self.assertEqual(0, result["exit_code"])
        self.assertFalse(result["passed"])
        self.assertEqual(0, result["tests_run"])

    def test_all_skipped_is_not_a_passing_suite(self):
        self.test_file.write_text(
            "import unittest\nclass T(unittest.TestCase):\n"
            "    def test_skipped(self): self.skipTest('not implemented')\n")
        result = run_tests(self.candidate)
        self.assertEqual(1, result["skipped"])
        self.assertFalse(result["passed"])

    def test_cannot_test_one_candidate_and_deliver_another(self):
        self.test_file.write_text(
            "import unittest\nfrom pathlib import Path\nclass T(unittest.TestCase):\n"
            "    def test_change(self): Path('app.py').write_text('changed = True')\n")
        with self.assertRaisesRegex(CouncilError, "changed during tests"):
            run_tests(self.candidate)

    def test_prompt_integrity_fixture_only_during_council_tests(self):
        check = ROOT / "test_prompt_integrity.py"
        shutil.copyfile(check, self.candidate / check.name)
        self.test_file.write_text(
            "import unittest\nfrom pathlib import Path\n"
            "from test_prompt_integrity import test_agent_configuration_is_unchanged\n"
            "class T(unittest.TestCase):\n"
            "    def test_config(self):\n"
            "        test_agent_configuration_is_unchanged()\n"
            "        self.assertEqual(['agents.yaml'], [p.name for p in Path('config').iterdir()])\n")
        result = run_tests(self.candidate)
        self.assertTrue(result["passed"], result["output"])
        self.assertFalse((self.candidate / "config").exists())
        for filename in ("TEST_PROMPT_INTEGRITY.py", "TESTS/Test_Acceptance.py"):
            with self.assertRaises(CouncilError):
                FileTools(self.candidate).apply({"tool": "write", "path": filename, "content": ""})

    def test_search_cannot_return_content_hidden_from_read(self):
        self.test_file.write_text("findme = 'sk-" + "a" * 21 + "'")
        tools = FileTools(self.candidate)
        with self.assertRaises(CouncilError):
            tools.apply({"tool": "search", "query": "findme"})
        self.assertTrue(sensitive("-----BEGIN " + "RSA PRIVATE KEY-----"))
        for module in ("execution.py", "migration.py"):
            self.assertFalse(sensitive((ROOT / "core" / module).read_text(encoding="utf-8")))

    def test_missing_source_and_unchanged_or_stale_package_fail_closed(self):
        baseline = self.root / "baseline"
        with self.assertRaises(CouncilError):
            snapshot(self.root / "absent", baseline)
        self.assertFalse(baseline.exists())
        snapshot(self.candidate, baseline)
        with self.assertRaisesRegex(CouncilError, "no changes"):
            package(baseline, self.candidate, self.root / "out", {})
        stale = artifact_hash(self.candidate)
        self.test_file.write_text("# changed")
        with self.assertRaisesRegex(CouncilError, "changed after"):
            package(baseline, self.candidate, self.root / "out", {"tests": {"artifact_hash": stale}})

    @unittest.skipUnless(shutil.which("git"), "Git unavailable in isolated test environment")
    def test_empty_package_file_replays_with_implementation(self):
        baseline = self.root / "baseline"
        baseline.mkdir()
        (self.candidate / "tests/__init__.py").touch()
        self.test_file.write_text("# no trailing newline")
        result = package(baseline, self.candidate, self.root / "out", {})
        # On Windows patch.dict(os.environ) can remove empty variables from the
        # native environment while retaining them in Python's environment map.
        subprocess.run(["git", "apply", result["patch"]], cwd=baseline, check=True, env=dict(os.environ))
        self.assertEqual(artifact_hash(self.candidate), artifact_hash(baseline))


class NewProjectTests(Fixture):
    def test_blank_project_to_verified_code_with_full_diff(self):
        job = self.job()
        calls = []

        def complete(job_id, agent, messages, **kwargs):
            calls.append(agent)
            content = messages[0]["content"]
            if agent == "dev-agent-1":
                self.assertIn("tests/test_*.py", content)
                return {"finished": True, "actions": [
                    {"tool": "write", "path": "app.py", "content": "#" + "x" * 45000 + "\nanswer = 42\n"},
                    {"tool": "write", "path": "tests/test_app.py", "content":
                        "import unittest, app\nclass T(unittest.TestCase):\n"
                        "    def test_value(self): self.assertEqual(42, app.answer)\n"}
                ]}
            self.assertIn("def test_value", content)
            digest = re.search(r'"artifact_hash": "([a-f0-9]+)"', content).group(1)
            return {"passed": True, "artifact_hash": digest, "findings": []}

        provider = Mock(complete=complete)
        evidence = Workflow(self.state, provider).run(self.state.claim("owner"))
        self.state.finish(job["id"], "owner", "review", evidence)
        self.assertEqual(["dev-agent-1", "verification", "qa", "local-judge"], calls)
        self.assertEqual(1, evidence["reports"]["tests"]["successes"])
        self.assertEqual(evidence["patch_sha256"], hashlib.sha256(Path(evidence["patch"]).read_bytes()).hexdigest())
        self.assertFalse(any(self.pm.get_workspace_path("alpha").iterdir()))

    def test_unchanged_candidate_never_reaches_reviewer(self):
        self.job()
        provider = Mock()
        provider.complete.return_value = {"actions": [], "finished": True}
        with self.assertRaisesRegex(CouncilError, "repair cycles exhausted"):
            Workflow(self.state, provider).run(self.state.claim("owner"))
        self.assertEqual(["dev-agent-1"] * 3, [call.args[1] for call in provider.complete.call_args_list])

    def test_cannot_resume_using_a_different_project_checkpoint(self):
        self.job()
        job = self.state.claim("owner")
        job["payload"]["checkpoint"] = str(self.pm.get_workspace_path("alpha"))
        with self.assertRaisesRegex(CouncilError, "prior candidate"):
            Workflow(self.state, Mock()).run(job)

    def test_pilot_regression_uses_a_fresh_copy_of_the_original(self):
        source = self.pm.get_workspace_path("alpha")
        (source / "core").mkdir()
        (source / "core/__init__.py").touch()
        (source / "core/kanban.py").write_text(
            "from pathlib import Path\nimport json\n"
            "class KanbanBoard:\n"
            "    def __init__(self, root):\n"
            "        self.archive = Path(root) / 'archive'\n"
            "        self.archive.mkdir()\n"
            "    def add_task(self, title, column):\n"
            "        self.task = {'id': title}\n"
            "        return self.task\n"
            "    def clear_done(self):\n"
            "        (self.archive / 'one.json').write_text(json.dumps([self.task]))\n"
            "    def get_column(self, name): return []\n")

        def complete(job_id, agent, messages, **kwargs):
            content = messages[0]["content"]
            if agent == "qa" and "Write tests/test_archive_regression.py" in content:
                return {"finished": True, "actions": [{"tool": "write",
                        "path": "tests/test_archive_regression.py",
                        "content": "from test_acceptance_archive import ArchiveAcceptance\n"}]}
            if agent == "dev-agent-1":
                return {"finished": True, "actions": [{"tool": "replace", "path": "core/kanban.py",
                        "old": "'one.json'", "new": "(self.task['id'] + '.json')"}]}
            digest = re.search(r'"artifact_hash": "([a-f0-9]+)"', content).group(1)
            return {"passed": True, "artifact_hash": digest, "findings": []}

        self.service.submit("alpha", "Preserve archives", "pilot-test", source, check="pilot")
        evidence = Workflow(self.state, Mock(complete=complete)).run(self.state.claim("owner"))
        self.assertFalse(evidence["baseline_failure"]["passed"])
        self.assertIn("AssertionError", evidence["baseline_failure"]["output"])
        self.assertTrue(evidence["reports"]["tests"]["passed"])
        self.assertIn("'one.json'", (source / "core/kanban.py").read_text())
