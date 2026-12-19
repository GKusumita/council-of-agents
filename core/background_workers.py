"""Runtime-owned job loop. Importing this module never starts a worker."""
import threading
import time
from core.state import State, now, uid
from core.service import CouncilService
from core.workflow import Workflow
from core.council_workflow import CouncilWorkflow
from core.ownership import RuntimeOwner
from core.provider import ProviderError

_RUNTIMES = {}

def get_manager_poller_status(base_dir):
    state = State(base_dir)
    result = state.get("runtime", "worker") or {"state": "stopped"}
    from datetime import datetime, timezone
    stamp = result.get("last_poll_at")
    if stamp and result["state"] != "stopped" and (datetime.now(timezone.utc)-datetime.fromisoformat(stamp)).total_seconds() > 60:
        result = dict(result, state="stale")
    return result

class Runtime:
    def __init__(self, source, provider=None):
        self.service = CouncilService(source)
        self.state = self.service.state
        self.lock = RuntimeOwner(self.state.paths.root)
        self.stop = threading.Event()
        self.owner = uid()
        self.workflow = Workflow(self.state, provider)
        self.council = CouncilWorkflow(self.state, self.workflow.provider)
        self.current = None
        self._last_status = None
        self._last_written = 0

    def status(self, state, error=None):
        marker = (state, error, self.current)
        if marker == self._last_status and time.monotonic() - self._last_written < 15:
            return
        self.state.put("runtime", dict(id="worker", state=state, last_poll_at=now(),
                       last_error=error, owner=self.owner, job_id=self.current))
        self._last_status, self._last_written = marker, time.monotonic()

    def start(self):
        self.lock.acquire()
        # Process-wide ownership proves all previous leases belong to a dead runtime.
        with self.state.transaction() as db:
            db.execute("UPDATE jobs SET lease=0 WHERE state='running'")
        self.thread = threading.Thread(target=self.loop, name="council-worker", daemon=True)
        self.thread.start()
        return self

    def loop(self):
        self.status("running")
        while not self.stop.is_set():
            try:
                self.service.drain_messages()
                job = self.state.claim(self.owner)
                if not job:
                    self.status("running")
                    self.stop.wait(1)
                    continue
                self.current = job["id"]
                self.status("running")
                heartbeat_stop = threading.Event()
                def heartbeat():
                    while not heartbeat_stop.wait(5):
                        if not self.state.heartbeat(job["id"], self.owner):
                            return
                        self.status("running")
                heartbeat_thread = threading.Thread(target=heartbeat, daemon=True)
                heartbeat_thread.start()
                try:
                    workflow = self.council if job["payload"].get("mode") == "council" else self.workflow
                    result = workflow.run(job)
                    self.state.finish(job["id"], self.owner, "review", result)
                except Exception as exc:
                    current = self.state.job(job["id"])
                    if current["state"] == "running":
                        cycle_attempts = job["attempts"] - job["payload"].get("cycle_start_attempt", 0)
                        status = "queued" if isinstance(exc, ProviderError) and exc.transient and cycle_attempts < 3 else "blocked"
                        self.state.finish(job["id"], self.owner, status, {"error": str(exc),
                                          "execution_root": str(self.state.paths.executions/job["id"])})
                finally:
                    heartbeat_stop.set(); heartbeat_thread.join()
                    self.current = None
            except Exception as exc:
                self.status("error", str(exc))
                self.stop.wait(2)
        self.status("stopped")

    def close(self):
        self.stop.set()
        if self.current:
            self.state.cancel(self.current)
        self.thread.join(timeout=105)
        if self.thread.is_alive():
            raise RuntimeError("Worker did not stop; retaining owner lock")
        self.lock.close()

def start_manager_poller(base_dir, config_dir=None, interval=2):
    key = str(State(base_dir).paths.root)
    if key not in _RUNTIMES:
        _RUNTIMES[key] = Runtime(base_dir).start()
    return _RUNTIMES[key]

def stop_manager_poller(base_dir):
    runtime = _RUNTIMES.pop(str(State(base_dir).paths.root), None)
    if runtime:
        runtime.close()
    return runtime is not None
