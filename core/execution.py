"""Native bounded execution in disposable copies; this is not an OS sandbox."""
from contextlib import contextmanager
import difflib
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from core.runtime_paths import CouncilError, contained

EXCLUDED = {".git", ".venv", "venv", "node_modules", "__pycache__", "config", "runtime",
            "mailboxes", "memory", "logs", "projects", "workspace", ".codex", ".agents", ".test-temp", ".playwright-cli", "output"}
EXTENSIONS = {".py", ".md", ".txt", ".toml", ".json", ".yaml", ".yml", ".js", ".html", ".css"}


def allowed(relative):
    p = Path(relative)
    return (not any(part.lower() in EXCLUDED or part.lower().startswith(".env") for part in p.parts)
            and p.suffix.lower() in EXTENSIONS
            and not any(word in p.name.lower() for word in ("credential", "secret", "token", "settings")))


def snapshot(source, destination):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if not source.is_dir():
        raise CouncilError("Execution source is missing")
    if destination.exists():
        raise CouncilError("Execution destination already exists")
    destination.mkdir(parents=True)
    for current, dirs, files in os.walk(source, followlinks=False):
        dirs[:] = [d for d in dirs if d.lower() not in EXCLUDED and not _linked(Path(current)/d)
                   and Path(current)/d != destination]
        for name in files:
            path = Path(current)/name
            rel = path.relative_to(source).as_posix()
            if not allowed(rel) or path.is_symlink():
                continue
            path = contained(source, rel)
            if path.stat().st_size > 500000:
                continue
            if sensitive(path.read_text(encoding="utf-8", errors="replace")):
                continue
            target = contained(destination, rel)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)


def sensitive(text):
    # Match real PEM headers without mistaking the scanner's own code for a key.
    return bool(re.search(r"sk-[A-Za-z0-9_-]{16,}|-----BEGIN (?:[A-Z0-9]+ )?PRIVATE KEY-----", text))


def _linked(path):
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


def manifest(root):
    root = Path(root).resolve()
    if not root.is_dir():
        raise CouncilError("Execution directory is missing")
    result = {}
    for path in root.rglob("*"):
        if _linked(path):
            raise CouncilError("Links are not permitted in execution artifacts")
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        if allowed(rel):
            checked = contained(root, rel)
            result[rel] = hashlib.sha256(checked.read_bytes()).hexdigest()
    return result


def artifact_hash(root):
    return manifest_hash(manifest(root))


def manifest_hash(files):
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def kill_tree(process):
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run([str(Path(os.environ["SystemRoot"])/"System32/taskkill.exe"),
                        "/PID", str(process.pid), "/T", "/F"], capture_output=True, timeout=10)
    else:
        import signal
        os.killpg(process.pid, signal.SIGKILL)
    process.wait(timeout=10)


@contextmanager
def _test_prompts(root):
    """Supply just the pinned prompt fixture while the Council tests are running."""
    check = root / "test_prompt_integrity.py"
    if not check.is_file():
        yield
        return
    trusted = Path(__file__).resolve().parents[1]
    if check.read_bytes() != (trusted / check.name).read_bytes():
        raise CouncilError("The prompt integrity test changed")
    from test_prompt_integrity import EXPECTED_AGENTS_CONFIG_SHA256
    data = (trusted / "config/agents.yaml").read_bytes()
    if hashlib.sha256(data).hexdigest() != EXPECTED_AGENTS_CONFIG_SHA256:
        raise CouncilError("The trusted agent configuration changed")
    config = root / "config"
    if config.exists():
        raise CouncilError("Test workspace already contains configuration")
    config.mkdir()
    fixture = config / "agents.yaml"
    try:
        with fixture.open("xb") as output:
            output.write(data)
        yield
        if _linked(config) or _linked(fixture) or not fixture.is_file() or fixture.read_bytes() != data:
            raise CouncilError("Agent configuration changed during tests")
    finally:
        if not _linked(config):
            fixture.unlink(missing_ok=True)
            config.rmdir()


# Exit code alone is insufficient. A test module may exit during discovery, and
# unittest considers suites with no tests or only skips successful.
_RUN_SUITE = """
import json, pathlib, sys, unittest
report = pathlib.Path(sys.argv.pop())
sys.path.insert(0, '.')
if not pathlib.Path('tests').is_dir():
    sys.exit('Create Python unittest cases under tests/test_*.py.')
class Result(unittest.TextTestResult):
    successes = 0
    def addSuccess(self, test):
        self.successes += 1
        super().addSuccess(test)
suite = unittest.defaultTestLoader.discover('tests')
result = unittest.TextTestRunner(verbosity=2, resultclass=Result).run(suite)
report.write_text(json.dumps(dict(tests_run=result.testsRun, successes=result.successes,
                                  skipped=len(result.skipped))), encoding='utf-8')
if not result.successes and result.wasSuccessful():
    sys.exit('At least one non-skipped unittest must pass.')
sys.exit(0 if result.wasSuccessful() else 1)
"""


def run_tests(root, cancelled=lambda: False, timeout=120):
    root = Path(root).resolve()
    digest = artifact_hash(root)
    if cancelled():
        raise CouncilError("Task cancelled")
    with _test_prompts(root), tempfile.TemporaryDirectory(dir=root.parent) as directory:
        result = _execute_tests(root, cancelled, timeout, Path(directory) / "counts.json")
    if artifact_hash(root) != digest:
        raise CouncilError("Candidate changed during tests. Write test output to a temporary directory.")
    result["artifact_hash"] = digest
    return result


def _execute_tests(root, cancelled, timeout, summary):
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "COMSPEC") if k in os.environ}
    temp = root / ".test-temp"
    temp.mkdir(exist_ok=True)
    env.update(TEMP=str(temp), TMP=str(temp), HOME=str(temp), USERPROFILE=str(temp),
               PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1", OPENROUTER_API_KEY="YOUR_OPENROUTER_API_KEY")
    log = root.parent / (root.name + "-tests.log")
    started = time.monotonic()
    job_object = None
    if os.name == "nt":
        from core.process_tree import WindowsJob
        job_object = WindowsJob()
    with log.open("wb") as output:
        process = subprocess.Popen([sys.executable, "-I", "-B", "-c", _RUN_SUITE, str(summary)], cwd=root, env=env,
                    stdout=output, stderr=subprocess.STDOUT, start_new_session=os.name != "nt",
                    creationflags=(subprocess.CREATE_NO_WINDOW | 0x4) if os.name == "nt" else 0)
        try:
            if job_object:
                job_object.assign_and_resume(process)
            while process.poll() is None:
                if cancelled():
                    raise CouncilError("Task cancelled")
                if time.monotonic()-started > timeout:
                    raise CouncilError("Test command timed out")
                time.sleep(0.1)
        finally:
            if job_object:
                job_object.close()
            kill_tree(process)
    counts = {"tests_run": 0, "successes": 0, "skipped": 0}
    if summary.is_file():
        data = json.loads(summary.read_text(encoding="utf-8"))
        counts = {k: int(data[k]) for k in counts}
    elif process.returncode == 0:
        with log.open("a", encoding="utf-8") as output:
            output.write("\nTest process exited without completing the unittest suite.\n")
    with log.open("rb") as output:
        output.seek(max(0, log.stat().st_size - 14000))
        tail = output.read().decode("utf-8", errors="replace")
    if sensitive(tail):
        raise CouncilError("Credential-shaped content excluded from test output")
    return {"passed": process.returncode == 0 and counts["successes"] > 0,
            "exit_code": process.returncode, **counts,
            "duration_seconds": time.monotonic()-started, "log": str(log),
            "output": tail}


class FileTools:
    def __init__(self, root, cancelled=lambda: False):
        self.root, self.cancelled = Path(root).resolve(), cancelled

    def path(self, name, write=False):
        if not isinstance(name, str):
            raise CouncilError("A file path is required")
        name = name.replace("\\", "/")
        path = contained(self.root, name)
        resolved = path.relative_to(self.root).as_posix()
        if not allowed(name) or not allowed(resolved):
            raise CouncilError("File is outside the tool allowlist")
        if name.casefold() != resolved.casefold() or _linked(self.root / name):
            raise CouncilError("File aliases are not permitted")
        if write and (resolved.casefold().startswith("tests/test_acceptance")
                      or resolved.casefold() == "test_prompt_integrity.py"):
            raise CouncilError("Acceptance evidence and prompts are immutable")
        return path

    @staticmethod
    def _read(path):
        if not path.is_file():
            raise CouncilError("File not found in the execution workspace")
        text = path.read_text(encoding="utf-8")
        if sensitive(text):
            raise CouncilError("Credential-shaped content excluded")
        return text

    def apply(self, action, tests_only=False):
        if self.cancelled():
            raise CouncilError("Task cancelled")
        if not isinstance(action, dict):
            raise CouncilError("Malformed tool action")
        kind = action.get("tool")
        if kind == "list":
            return list(manifest(self.root))
        if kind == "read":
            return self._read(self.path(action.get("path")))[:30000]
        if kind == "search":
            query = action.get("query")
            if not isinstance(query, str) or not query:
                raise CouncilError("A search query is required")
            matches = {}
            remaining = 30000
            for name in manifest(self.root):
                text = self._read(self.path(name))
                index = text.find(query)
                if index >= 0:
                    start = max(0, index - 1000)
                    matches[name] = text[start:start + min(remaining, 10000)]
                    remaining -= len(matches[name])
                    if not remaining:
                        break
            return matches
        if kind in ("write", "replace"):
            path = self.path(action.get("path"), write=True)
            if tests_only and (path.parent != self.root / "tests" or not path.match("test_*.py")):
                raise CouncilError("Write a regression test before modifying implementation")
            text = action.get("content")
            if kind == "replace":
                old, new = action.get("old"), action.get("new")
                current = self._read(path)
                if not isinstance(old,str) or not old or not isinstance(new,str) or current.count(old) != 1:
                    raise CouncilError("Replacement must match exactly one existing fragment")
                text = current.replace(old,new,1)
            if not isinstance(text, str) or len(text.encode()) > 100000:
                raise CouncilError("Invalid file content")
            if sensitive(text):
                raise CouncilError("Credential-shaped content rejected")
            path.parent.mkdir(parents=True, exist_ok=True)
            # An existing sibling link must never redirect a staging write.
            staging = tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False)
            temporary = Path(staging.name)
            try:
                with staging:
                    staging.write(text)
                temporary.replace(path)
            finally:
                temporary.unlink(missing_ok=True)
            return {"written": action["path"]}
        if kind == "test":
            return run_tests(self.root, self.cancelled)
        raise CouncilError("Unknown tool; arbitrary shell execution is unavailable")


def _diff_lines(root, rel, files):
    if rel not in files:
        return []
    data = contained(root, rel).read_bytes()
    if hashlib.sha256(data).hexdigest() != files[rel]:
        raise CouncilError("File changed during packaging")
    text = data.decode("utf-8")
    if sensitive(text):
        raise CouncilError("Credential-shaped content excluded from review")
    return text.splitlines(True)


def package(baseline, candidate, target, reports):
    target = Path(target)
    before, after = manifest(baseline), manifest(candidate)
    if before == after:
        raise CouncilError("The candidate contains no changes")
    digest = manifest_hash(after)
    if any(r.get("artifact_hash") != digest for r in reports.values()):
        raise CouncilError("Candidate changed after testing or review")
    patch = []
    for rel in sorted(set(before) | set(after)):
        if before.get(rel) == after.get(rel):
            continue
        old = _diff_lines(baseline, rel, before)
        new = _diff_lines(candidate, rel, after)
        # Explicit boundaries and modes preserve zero-byte files such as __init__.py.
        patch.append(f"diff --git a/{rel} b/{rel}\n")
        if rel not in before or rel not in after:
            mode = "new" if rel in after else "deleted"
            patch.append(f"{mode} file mode 100644\n")
        for line in difflib.unified_diff(old, new, fromfile="a/"+rel if rel in before else "/dev/null",
                                         tofile="b/"+rel if rel in after else "/dev/null"):
            patch.append(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n")
    if artifact_hash(candidate) != digest:
        raise CouncilError("Candidate changed during packaging")
    target.mkdir(parents=True, exist_ok=True)
    patch_bytes = "".join(patch).encode("utf-8")
    (target/"changes.patch").write_bytes(patch_bytes)
    result = {"artifact_hash": digest, "manifest": after, "reports": reports,
              "patch_sha256": hashlib.sha256(patch_bytes).hexdigest(),
              "candidate": str(candidate), "patch": str(target/"changes.patch"), "simulated": False}
    test_log = reports.get("tests", {}).get("log")
    if test_log and Path(test_log).is_file():
        shutil.copy2(test_log, target/"tests.log")
        result["tests_sha256"] = hashlib.sha256((target/"tests.log").read_bytes()).hexdigest()
    (target/"manifest.json").write_text(json.dumps(after, indent=2), encoding="utf-8")
    (target/"acceptance.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result
