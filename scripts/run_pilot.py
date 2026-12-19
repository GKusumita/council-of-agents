"""Run the approved isolated archive pilot, including one revision, under one $2 ledger."""
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.background_workers import Runtime
from core.execution import snapshot
from core.project_manager import ProjectManager
from core.service import CouncilService


def main():
    service = CouncilService(ROOT)
    state = service.state
    name = "council-self-improvement"
    ProjectManager(ROOT).create_project(name, "Founder", "Verified archive preservation pilot")
    source = state.paths.executions/"archive-pilot-source-v2"
    if not source.exists():
        snapshot(ROOT/"runtime/repair-baseline", source)
    job = service.submit(name, "Fix core/kanban.py clear_done(): repeated same-day clears must preserve every archived task. Keep the existing JSON board API. Add a failing regression before fixing it, then deliver tested changes.",
                         "archive-preservation-pilot-v1", source, "pilot")
    runtime = Runtime(ROOT).start()
    try:
        while True:
            job = state.job(job["id"])
            if job["state"] == "review" and not job["payload"].get("revision"):
                job = service.revise(job["id"], "Preserve repeated same-day archive behavior. Revision: clearing an empty board must leave all existing archive files byte-for-byte unchanged. Verify and deliver the cumulative patch.")
            elif job["state"] not in ("running", "queued"):
                break
            time.sleep(2)
    finally:
        runtime.close()
    report = state.paths.root/"pilot-report.json"
    report.write_text(json.dumps(state.job(job["id"]), indent=2), encoding="utf-8")
    print(json.dumps({"state":job["state"], "job_id":job["id"], "committed_cost":job["committed_cost"], "report":str(report), "result":job["result"]}, indent=2))


if __name__ == "__main__":
    main()
