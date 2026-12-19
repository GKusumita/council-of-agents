"""Application operations shared by HTTP and CLI."""
import json
from pathlib import Path
from core.deliverables import verify_files
from core.state import State, now, uid
from core.runtime_paths import CouncilError


class CouncilService:
    def __init__(self, source):
        self.state = State(source)
        self.state.ready()

    def submit(self, project, brief, operation_id, source=None, check="unittest", *, mode="standard",
               base_job_id=None):
        p = self.state.require_project(project)
        if base_job_id is not None:
            if source is not None or check != "unittest" or not isinstance(base_job_id, str):
                raise CouncilError("Choose a single starting point for this task")
            from core.deliverables import accepted_source
            source, _ = accepted_source(self.state, p["id"], base_job_id)
        if source is not None:
            source = Path(source).resolve()
            if source != self.state.paths.source and not source.is_relative_to(self.state.paths.executions.resolve()):
                raise CouncilError("Source must be this Council or a registered local execution workspace")
        return self.state.submit(p["id"], brief, operation_id, source, check, mode=mode,
                                 revision_of=base_job_id)

    def _review(self, db, job_id, expected=None):
        job = self.state.job(job_id, db)
        approval = self.state.get("approval", job_id, db)
        if (job["state"] != "review" or not approval or approval.get("status") != "pending"
                or approval.get("job_id") != job_id or approval.get("project_id") != job["project_id"]
                or (expected is not None and approval != expected)):
            raise CouncilError("No matching pending approval for this run")
        verify_files(self.state, job)
        if (approval.get("artifact_hash") != job["result"]["artifact_hash"]
                or job["payload"].get("mode", "standard") != job["result"].get("mode", "standard")):
            raise CouncilError("Approval no longer matches the reviewed evidence")
        return job, approval

    def accept(self, job_id, note="", *, expected=None):
        if not isinstance(note, str):
            raise CouncilError("Approval note must be text")
        with self.state.transaction() as db:
            job, approval = self._review(db, job_id, expected)
            db.execute("UPDATE jobs SET state='done' WHERE id=?", (job_id,))
            self.state.sync_job(db, job_id)
            approval.update(status="accepted", actor="founder", resolution=note, at=now())
            self.state.put("approval", approval, db)
            self.state.put("decision", dict(
                id=uid(), project_id=job["project_id"], job_id=job_id, phase="review",
                decision="Accepted the verified deliverable", reasoning=note, agent="founder",
                artifact_hash=approval["artifact_hash"], accepted=True, integrated=False,
                provenance="founder-review", timestamp=approval["at"]), db)
            self.state.event(db, "accepted", job_id, {"integrated": False, "note": note})
            return self.state.job(job_id, db)

    def revise(self, job_id, brief, *, expected=None):
        if not isinstance(brief, str) or not brief.strip():
            raise CouncilError("Revision brief required")
        with self.state.transaction() as db:
            job, approval = self._review(db, job_id, expected)
            if job["committed_cost"] >= job["budget"]:
                raise CouncilError("Task budget exhausted")
            payload = job["payload"]
            payload.setdefault("repair_cycles", job["result"].get("repairs", 0))
            self.state.put("revision", dict(id=uid(), job_id=job_id, project_id=job["project_id"],
                           evidence=job["result"], brief=payload["brief"], request=brief, at=now()), db)
            payload.update(source=job["result"]["candidate"], brief=brief, revision=True,
                           cycle_start_attempt=job["attempts"], phase="briefed")
            payload.pop("checkpoint", None)
            approval.update(status="superseded", resolution=brief, actor="founder", at=now())
            self.state.put("approval", approval, db)
            db.execute("UPDATE jobs SET state='queued',payload=?,result=NULL,owner=NULL,lease=NULL WHERE id=?",
                       (json.dumps(payload), job_id))
            self.state.sync_job(db, job_id)
            self.state.event(db, "revision_requested", job_id, {"brief": brief, "budget_unchanged": True})
            return self.state.job(job_id, db)

    def resume(self, job_id):
        with self.state.transaction() as db:
            job = self.state.job(job_id, db)
            if job["state"] not in ("blocked", "cancelled") or job["metrics"]["cycle_attempts"] >= 3:
                raise CouncilError("Task cannot resume: invalid state or retry limit reached")
            if job["committed_cost"] >= job["budget"]:
                raise CouncilError("Task budget exhausted")
            job["payload"]["phase"] = "briefed"
            db.execute("UPDATE jobs SET state='queued',cancel=0,owner=NULL,lease=NULL,result=NULL,payload=? WHERE id=?",
                       (json.dumps(job["payload"]), job_id))
            self.state.sync_job(db, job_id)
            self.state.event(db, "resumed", job_id, {"budget_unchanged": True})
            return self.state.job(job_id, db)

    def decide_approval(self, approval_id, decision, note):
        if decision not in ("accepted", "rejected") or not isinstance(note, str) or not note.strip():
            raise CouncilError("Approval decision and note required")
        approval = self.state.get("approval", approval_id)
        if not approval or approval.get("status") != "pending":
            raise CouncilError("Pending approval not found")
        if approval.get("job_id"):
            operation = self.accept if decision == "accepted" else self.revise
            return operation(approval["job_id"], note, expected=approval)
        with self.state.transaction() as db:
            if self.state.get("approval", approval_id, db) != approval:
                raise CouncilError("Approval was already resolved")
            approval.update(status=decision, resolution=note, actor="founder", at=now())
            return self.state.put("approval", approval, db)

    def drain_messages(self):
        # Assignment and acknowledgement are one transaction. Unsupported/ambiguous
        # legacy messages become visible blockers, never silently disappear.
        with self.state.transaction() as db:
            for message in self.state.items("message", db=db):
                if message.get("to") != "manager" or message.get("processed"):
                    continue
                key = message["id"]
                db.execute("SAVEPOINT manager_assignment")
                try:
                    content = message.get("content")
                    if message.get("type") != "task-assignment" or not isinstance(content, dict):
                        raise CouncilError("Unsupported Manager message. Review its contents.")
                    # Names may have been changed or reused while the message was waiting.
                    stable = message.get("project_id") or content.get("project_id")
                    ref = stable or content.get("project") or content.get("project_name")
                    if not isinstance(ref, str) or not ref:
                        raise CouncilError("Assignment needs an explicit project")
                    project = self.state.require_project(ref, db)
                    if stable and stable != project["id"]:
                        raise CouncilError("Original project no longer available")
                    brief = content.get("from_founder", content.get("requirements", project.get("requirements")))
                    job = self.state.submit(project["id"], brief, f"message-{key}",
                                            mode=content.get("mode", "standard"), db=db)
                    message.update(project_id=project["id"], job_id=job["id"])
                except CouncilError as error:
                    db.execute("ROLLBACK TO manager_assignment")
                    if not self.state.get("blocker", key, db) and not self.state.get("approval", key, db):
                        self.state.put("blocker", dict(id=key, project_id=message.get("project_id"),
                                       status="open", message=str(error), message_id=key, created_at=now()), db)
                db.execute("RELEASE manager_assignment")
                message.update(processed=True, processed_at=now())
                self.state.put("message", message, db)
