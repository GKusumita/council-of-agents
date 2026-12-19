"""Package and independently apply-check the completed pilot without integration."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from core.state import State, valid_evidence
from core.execution import artifact_hash, package, snapshot, run_tests

def main():
    state=State(ROOT)
    jobs=[j for j in state.jobs() if j["operation_id"]=="archive-preservation-pilot-v1"]
    job=jobs[0]
    result=job["result"]
    if job["state"]!="review" or not job["payload"].get("revision") or not valid_evidence(result):
        raise SystemExit("Pilot is incomplete")
    if artifact_hash(result["candidate"]) != result["artifact_hash"]:
        raise SystemExit("Candidate changed")
    target=ROOT/"runtime/self-improvement"
    baseline=state.paths.executions/"archive-pilot-source-v2"
    exported=package(baseline,result["candidate"],target,result["reports"])
    exported.update(baseline_failure=result["baseline_failure"],repairs=result["repairs"],
                    job_id=job["id"],cost=job["committed_cost"],integrated=False)
    with tempfile.TemporaryDirectory(prefix="council-patch-check-") as temp:
        copy=Path(temp)/"source"
        snapshot(baseline,copy)
        subprocess.run(["git","apply","--check",exported["patch"]],cwd=copy,check=True,capture_output=True)
        subprocess.run(["git","apply",exported["patch"]],cwd=copy,check=True,capture_output=True)
        if artifact_hash(copy)!=result["artifact_hash"]:
            raise RuntimeError("Applied patch does not recreate candidate")
        tested=run_tests(copy)
        if not tested["passed"]:
            raise RuntimeError("Applied patch fails tests")
        (target/"patch-replay-tests.log").write_text(tested["output"],encoding="utf-8")
        exported["patch_replay_verified"]=True
    (target/"acceptance.json").write_text(json.dumps(exported,indent=2),encoding="utf-8")
    (target/"cost-ledger.json").write_text(json.dumps(job["calls"],indent=2),encoding="utf-8")
    (target/"baseline-failure.log").write_text(result["baseline_failure"]["output"],encoding="utf-8")
    # Packaging may be repaired without changing the reviewed candidate. Publish
    # only after replay proves that the patch recreates exactly that candidate.
    canonical=package(baseline,result["candidate"],Path(result["patch"]).parent,result["reports"])
    canonical.update({k:v for k,v in exported.items() if k not in ("patch","candidate","manifest","reports")})
    (Path(canonical["patch"]).parent/"acceptance.json").write_text(json.dumps(canonical,indent=2),encoding="utf-8")
    with state.transaction() as db:
        current=state.job(job["id"],db)
        if current["state"]!="review" or current["result"]["artifact_hash"]!=canonical["artifact_hash"]:
            raise RuntimeError("Run changed during export")
        db.execute("UPDATE jobs SET result=? WHERE id=?",(json.dumps(canonical),job["id"]))
        state.event(db,"artifact_repackaged",job["id"],{"patch_replay_verified":True,"candidate_unchanged":True})
        blocker=state.get("blocker",job["id"],db)
        if blocker and blocker.get("status")=="open":
            from core.state import now
            blocker.update(status="resolved",resolution="Verified pilot and revision recovered successfully; patch replay passed",resolved_at=now())
            state.put("blocker",blocker,db)
        state.put("approval",dict(id=job["id"],job_id=job["id"],project_id=job["project_id"],status="pending",
                  artifact_hash=canonical["artifact_hash"]),db)
    print(json.dumps({"directory":str(target),"cost":job["committed_cost"],"patch_replay_verified":True}))

if __name__=="__main__":
    main()
