"""Transactional canonical state. Each operation uses its own SQLite connection."""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sqlite3
import time
import uuid

from core.local_time import local_datetime, local_now
from core.runtime_paths import RuntimePaths, CouncilError, identifier

MONTHLY_BUDGET = 20.0
RUN_PHASES = ("briefed", "development", "verification", "qa", "operations")


def now():
    return datetime.now(timezone.utc).isoformat()


def uid():
    return uuid.uuid4().hex


class ClosingConnection(sqlite3.Connection):
    def __exit__(self, *args):
        try:
            return super().__exit__(*args)
        finally:
            self.close()


class State:
    def __init__(self, source):
        self.paths = RuntimePaths(source)
        self.paths.create()
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript('''
                CREATE TABLE IF NOT EXISTS records (
                    kind TEXT NOT NULL, id TEXT NOT NULL, project_id TEXT,
                    data TEXT NOT NULL, PRIMARY KEY(kind,id));
                CREATE INDEX IF NOT EXISTS project_records ON records(kind,project_id);
                CREATE TABLE IF NOT EXISTS events (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL,
                    kind TEXT NOT NULL, entity TEXT, data TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, operation_id TEXT UNIQUE NOT NULL,
                    project_id TEXT NOT NULL, state TEXT NOT NULL, payload TEXT NOT NULL,
                    result TEXT, owner TEXT, lease REAL, attempts INTEGER NOT NULL DEFAULT 0,
                    cancel INTEGER NOT NULL DEFAULT 0, created TEXT NOT NULL,
                    budget REAL NOT NULL DEFAULT 2 CHECK(budget>0 AND budget<=2));
                CREATE TABLE IF NOT EXISTS calls (
                    id TEXT PRIMARY KEY, job_id TEXT NOT NULL REFERENCES jobs(id),
                    agent TEXT NOT NULL, model TEXT NOT NULL, reserved REAL NOT NULL,
                    actual REAL, state TEXT NOT NULL, details TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            ''')

    def connect(self):
        db = sqlite3.connect(self.paths.database, timeout=30, factory=ClosingConnection)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        return db

    @contextmanager
    def transaction(self):
        db = self.connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def ready(self):
        with self.connect() as db:
            row = db.execute("SELECT value FROM meta WHERE key='legacy_import'").fetchone()
            migrated = row and json.loads(row[0]).get("restore_verified") is True
        legacy = self.paths.source / "projects/master"
        if not migrated and (any(legacy.glob("*/project-overview.yaml")) or (legacy / "kanban.json").exists()):
            raise CouncilError("Legacy state requires migration: run scripts/migrate_state.py before starting Council")

    def event(self, db, kind, entity, data):
        db.execute("INSERT INTO events(at,kind,entity,data) VALUES(?,?,?,?)",
                   (now(), kind, entity, json.dumps(data)))

    def get(self, kind, key, db=None):
        if db is None:
            with self.connect() as connection:
                return self.get(kind, key, connection)
        row = db.execute("SELECT data FROM records WHERE kind=? AND id=?", (kind, key)).fetchone()
        return json.loads(row[0]) if row else None

    def items(self, kind, project_id=None, db=None):
        if db is None:
            with self.connect() as connection:
                return self.items(kind, project_id, connection)
        sql, args = "SELECT data FROM records WHERE kind=?", [kind]
        if project_id is not None:
            sql += " AND project_id=?"
            args.append(project_id)
        return [json.loads(r[0]) for r in db.execute(sql + " ORDER BY rowid", args)]

    def put(self, kind, data, db=None):
        if db is None:
            with self.transaction() as connection:
                return self.put(kind, data, connection)
        db.execute("INSERT INTO records VALUES(?,?,?,?) ON CONFLICT(kind,id) DO UPDATE SET project_id=excluded.project_id,data=excluded.data",
                   (kind, data["id"], data.get("project_id"), json.dumps(data)))
        self.event(db, kind, data["id"], {"updated": True})
        return data

    def project(self, name, db=None):
        identifier(name)
        matches = [p for p in self.items("project", db=db)
                   if name in (p["id"], p["name"]) and not p.get("deleted")]
        return matches[0] if matches else None

    def require_project(self, name, db=None):
        project = self.project(name, db)
        if project is None:
            raise CouncilError("Project not found")
        return project

    def submit(self, project, brief, operation_id, source=None, check="unittest", revision_of=None,
               *, mode="standard", db=None):
        if db is None:
            with self.transaction() as connection:
                return self.submit(project, brief, operation_id, source, check, revision_of,
                                   mode=mode, db=connection)
        if not isinstance(brief, str) or not brief.strip():
            raise CouncilError("A task brief is required")
        if not isinstance(operation_id, str):
            raise CouncilError("An operation ID is required")
        identifier(operation_id)
        if check not in ("unittest", "pilot"):
            raise CouncilError("Unknown check template")
        if mode not in ("standard", "council"):
            raise CouncilError("Unknown workflow mode")
        if mode == "council" and check != "unittest":
            raise CouncilError("Full Council requires the standard project test contract")
        p = self.require_project(project, db)
        payload = {"brief": brief, "source": str(source) if source else None,
                   "check": check, "revision_of": revision_of, "mode": mode}
        prior = db.execute("SELECT * FROM jobs WHERE operation_id=?", (operation_id,)).fetchone()
        if prior:
            # A retry after a revision must still match the original request.
            submitted = db.execute("SELECT data FROM events WHERE kind='submitted' AND entity=? "
                                   "ORDER BY seq LIMIT 1", (prior["id"],)).fetchone()
            original = json.loads(submitted["data"] if submitted else prior["payload"])
            original.setdefault("mode", "standard")
            if prior["project_id"] != p["id"] or any(original.get(k) != v for k, v in payload.items()):
                raise CouncilError("Operation ID already used for a different request")
            return self.job(prior["id"], db)
        job_id = uid()
        db.execute("INSERT INTO jobs(id,operation_id,project_id,state,payload,created) VALUES(?,?,?,?,?,?)",
                   (job_id, operation_id, p["id"], "queued", json.dumps(payload), now()))
        self.sync_job(db, job_id)
        self.event(db, "submitted", job_id, payload)
        return self.job(job_id, db)

    def sync_job(self, db, job_id):
        """Publish a job transition to the board and project in the same transaction."""
        row = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if not row or row["project_id"] == "conversation":
            raise CouncilError("Project task not found")
        project = self.require_project(row["project_id"], db)
        brief = json.loads(row["payload"])["brief"]
        status = row["state"]
        column = {"queued": "to-do", "review": "review", "done": "done"}.get(status, "in-progress")
        task = self.get("task", job_id, db) or dict(
            id=job_id, job_id=job_id, project_id=row["project_id"], priority="high",
            assigned_to="manager", created_at=row["created"])
        if task.get("column") != column:
            task["moved_at"] = now()
        task.update(column=column, run_state=status, title=brief[:160], description=brief, updated_at=now())
        if status == "cancelled":
            task["archived"] = now()
        elif status == "queued":
            task.pop("archived", None)
        self.put("task", task, db)

        # Accepting or cancelling one task must never hide other work in the same project.
        active = db.execute("""
            SELECT id, state, payload FROM jobs WHERE project_id=? AND
                (state IN ('running','review','queued','blocked') OR id=?)
            ORDER BY CASE state WHEN 'running' THEN 0 WHEN 'review' THEN 1
                                WHEN 'queued' THEN 2 WHEN 'blocked' THEN 3 ELSE 4 END,
                     created DESC, rowid DESC LIMIT 1""", (row["project_id"], job_id)).fetchone()
        status = active["state"]
        phase = json.loads(active["payload"]).get("phase", "briefed")
        if status in ("review", "done"):
            phase = status
        elif status == "queued":
            phase = "briefed"
        project.update(phase=phase, status=phase if status == "running" else status,
                       current_job_id=active["id"], updated_at=now())
        self.put("project", project, db)

    def job(self, job_id, db=None):
        if db is None:
            with self.connect() as connection:
                return self.job(job_id, connection)
        row = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if not row:
            raise CouncilError("Task not found")
        result = dict(row)
        result["payload"] = json.loads(result["payload"])
        result["result"] = json.loads(result["result"]) if result["result"] else None
        result["calls"] = [dict(r) for r in db.execute("SELECT * FROM calls WHERE job_id=? ORDER BY rowid", (job_id,))]
        result["committed_cost"] = math.fsum(c["actual"] if c["actual"] is not None else c["reserved"] for c in result["calls"])
        payload = result["payload"]
        if payload.get("revision") and not payload.get("cycle_start_attempt"):
            # Older revisions encoded the first cycle's attempt count in the source path.
            parent = Path(payload.get("source") or "").parent.name
            payload["cycle_start_attempt"] = int(parent) if parent.isdecimal() else 0
        cycle_attempts = result["attempts"] - payload.get("cycle_start_attempt", 0)
        result["metrics"] = {"calls":len(result["calls"]),
            "cycle_attempts": cycle_attempts,
            "can_resume": result["state"] in ("blocked", "cancelled") and cycle_attempts < 3
                          and result["committed_cost"] < result["budget"],
            "reported_cost":sum(c["actual"] or 0 for c in result["calls"]),
            "uncertain_reserved_cost":sum(c["reserved"] for c in result["calls"] if c["actual"] is None),
            "model_seconds":sum(json.loads(c["details"]).get("duration_seconds",0) for c in result["calls"]),
            "repairs":(result["result"] or {}).get("repairs"),
            "verified_candidate":result["state"] in ("review","done") and valid_evidence(result["result"]),
            "founder_interventions":db.execute("SELECT COUNT(*) FROM events WHERE entity=? AND kind IN ('accepted','revision_requested','cancelled','resumed')",(job_id,)).fetchone()[0]}
        return result

    def jobs(self):
        with self.connect() as db:
            return [self.job(r[0], db) for r in db.execute("SELECT id FROM jobs ORDER BY created DESC")]

    def claim(self, owner, seconds=45):
        with self.transaction() as db:
            expired = db.execute("SELECT id,attempts,payload,project_id FROM jobs "
                                 "WHERE state='running' AND (lease<=? OR lease IS NULL)", (time.time(),)).fetchall()
            for row in expired:
                cycle_attempts = row["attempts"] - json.loads(row["payload"]).get("cycle_start_attempt", 0)
                state = "queued" if cycle_attempts < 3 else "failed"
                error = "Execution lease retries exhausted" if state == "failed" else "Execution lease expired"
                db.execute("UPDATE jobs SET state=?,owner=NULL,lease=NULL,result=? WHERE id=?",
                           (state, json.dumps({"error": error}), row["id"]))
                self.sync_job(db, row["id"])
                self.event(db, "lease_expired", row["id"], {"state": state})
                if state == "failed":
                    self.put("blocker", dict(id=row["id"], job_id=row["id"], project_id=row["project_id"],
                             status="open", message=error, created_at=now()), db)
            row = db.execute("""SELECT * FROM jobs j WHERE state='queued' AND cancel=0
                AND NOT EXISTS(SELECT 1 FROM jobs r WHERE r.project_id=j.project_id AND r.state='running')
                ORDER BY created LIMIT 1""").fetchone()
            if not row:
                return None
            payload = json.loads(row["payload"])
            payload["phase"] = "briefed"
            payload.pop("repair_pending", None)
            db.execute("UPDATE jobs SET state='running',owner=?,lease=?,attempts=attempts+1,"
                       "result=NULL,payload=? WHERE id=?",
                       (owner, time.time()+seconds, json.dumps(payload), row["id"]))
            self.sync_job(db, row["id"])
            self.event(db, "claimed", row["id"], {"owner": owner})
            return self.job(row["id"], db)

    def heartbeat(self, job_id, owner):
        with self.transaction() as db:
            current = time.time()
            return db.execute("UPDATE jobs SET lease=? WHERE id=? AND owner=? AND state='running' "
                              "AND cancel=0 AND lease>?", (current+45, job_id, owner, current)).rowcount == 1

    def cancel(self, job_id):
        with self.transaction() as db:
            job = self.job(job_id, db)
            if job["state"] in ("done", "failed", "cancelled"):
                return job
            db.execute("UPDATE jobs SET cancel=1,state='cancelled',owner=NULL,lease=NULL WHERE id=?", (job_id,))
            self.sync_job(db, job_id)
            self.event(db, "cancelled", job_id, {})
            approval=self.get("approval",job_id,db)
            if approval and approval.get("status")=="pending":
                approval.update(status="cancelled",at=now())
                self.put("approval",approval,db)
            blocker = self.get("blocker", job_id, db)
            if blocker and blocker.get("status") == "open":
                blocker.update(status="resolved", resolution="Task cancelled", resolved_at=now())
                self.put("blocker", blocker, db)
            return self.job(job_id, db)

    def _running_job(self, db, job_id, owner):
        job = self.job(job_id, db)
        if (job["state"] != "running" or job["owner"] != owner or job["cancel"]
                or not job["lease"] or job["lease"] <= time.time()):
            raise CouncilError("Job lease lost or cancelled")
        return job

    def consume_repair(self, job_id, owner):
        with self.transaction() as db:
            job = self._running_job(db, job_id, owner)
            payload=job["payload"]
            count=payload.get("repair_cycles",0)
            if count>=2:
                raise CouncilError("Two task-wide repair cycles exhausted")
            payload["repair_cycles"]=count+1
            payload["repair_pending"] = True
            db.execute("UPDATE jobs SET payload=? WHERE id=?",(json.dumps(payload),job_id))
            self.event(db,"repair_started",job_id,{"cycle":count+1})
            return count+1

    def progress(self, job_id, owner, phase, checkpoint=None):
        if phase not in RUN_PHASES:
            raise CouncilError("Invalid execution phase")
        with self.transaction() as db:
            job = self._running_job(db, job_id, owner)
            payload = job["payload"]
            previous = payload.get("phase", "briefed")
            if payload.pop("repair_pending", False):
                if phase != "development":
                    raise CouncilError("A repair must restart in development")
            elif RUN_PHASES.index(phase) - RUN_PHASES.index(previous) not in (0, 1):
                raise CouncilError("Illegal phase transition")
            if checkpoint:
                candidate = Path(checkpoint).resolve()
                if not candidate.is_relative_to(self.paths.executions.resolve()):
                    raise CouncilError("Checkpoint escapes execution storage")
                payload["checkpoint"] = str(candidate)
            payload["phase"] = phase
            db.execute("UPDATE jobs SET payload=? WHERE id=?", (json.dumps(payload), job_id))
            project = self.require_project(job["project_id"], db)
            project.update(phase=phase, status=phase, current_job_id=job_id, updated_at=now())
            self.put("project", project, db)
            self.event(db, "phase", job_id, {"phase":phase, "checkpoint":str(checkpoint) if checkpoint else None})

    def finish(self, job_id, owner, status, result):
        if status not in ("review", "failed", "blocked", "queued") or not isinstance(result, dict):
            raise CouncilError("Invalid job outcome")
        with self.transaction() as db:
            job = self._running_job(db, job_id, owner)
            payload = job["payload"]
            if status == "review":
                if not valid_evidence(result) or result.get("mode", "standard") != payload.get("mode", "standard"):
                    raise CouncilError("Passing, artifact-bound evidence is required")
                if payload.get("checkpoint") or payload.get("mode") == "council" or result.get("patch"):
                    from core.deliverables import verify_files
                    if payload.get("repair_pending") or payload.get("phase") != "operations":
                        raise CouncilError("Complete all execution phases before requesting review")
                    candidate, _ = verify_files(self, dict(job, state="review", result=result))
                    if not payload.get("checkpoint") or candidate != Path(payload["checkpoint"]).resolve():
                        raise CouncilError("Review candidate differs from the execution checkpoint")
                else:
                    # Legacy direct submissions can be inspected, but cannot be
                    # accepted, revised or exported without a complete package.
                    from core.execution import artifact_hash
                    candidate = Path(result.get("candidate") or "").resolve()
                    if (not candidate.is_dir() or not candidate.is_relative_to(self.paths.executions.resolve())
                            or artifact_hash(candidate) != result["artifact_hash"]):
                        raise CouncilError("Missing, mismatched or stale review candidate")
            if status == "queued" and job["attempts"] - payload.get("cycle_start_attempt", 0) >= 3:
                status = "failed"
                result = dict(result, error=result.get("error") or "Execution retries exhausted")
            db.execute("UPDATE jobs SET state=?,result=?,owner=NULL,lease=NULL WHERE id=?",
                       (status, json.dumps(result), job_id))
            self.sync_job(db, job_id)
            if status == "review":
                self.put("artifact", dict(id=uid(), project_id=job["project_id"], job_id=job_id,
                         artifact_hash=result["artifact_hash"], candidate=result.get("candidate"),
                         provenance="verified-execution"), db)
                self.put("approval",dict(id=job_id,job_id=job_id,project_id=job["project_id"],status="pending",
                         artifact_hash=result["artifact_hash"],at=now()),db)
                rationale = result["reports"]["judge"].get("rationale")
                if isinstance(rationale, str) and rationale.strip():
                    self.put("lesson", dict(id=uid(), job_id=job_id, project_id=job["project_id"],
                             lesson=rationale[:1500], phase="review", agent="local-judge", accepted=False,
                             provenance="review-rationale", artifact_hash=result["artifact_hash"], timestamp=now()), db)
                blocker=self.get("blocker",job_id,db)
                if blocker and blocker.get("status")=="open":
                    blocker.update(status="resolved",resolution="Execution recovered and produced verified evidence",resolved_at=now())
                    self.put("blocker",blocker,db)
            if status in ("blocked", "failed"):
                self.put("blocker", {"id": job_id, "job_id": job_id, "project_id": job["project_id"],
                         "status": "open", "message": result.get("error", status), "created_at": now()}, db)
            self.put("message", {"id": uid(), "from": "manager", "to": "chief-of-staff", "type": "info-response",
                     "phase": status, "timestamp": now(), "content": {"job_id": job_id, "status": status},
                     "requires_action": status != "queued", "project_id": job["project_id"], "processed": False}, db)
            self.event(db, "finished", job_id, {"status": status})

    def monthly_usage(self, db=None, *, at=None):
        """Count all local calls in the civil month, including unknown charges."""
        if db is None:
            with self.connect() as connection:
                return self.monthly_usage(connection, at=at)
        at = at or local_now()
        # Older settlements replaced the timestamp. Job creation is the only
        # time available for those records, so do not charge them to today.
        rows = db.execute("""
            SELECT COALESCE(json_extract(c.details,'$.at'), j.created) AS stamp,
                   COALESCE(c.actual, c.reserved) AS cost
            FROM calls c JOIN jobs j ON j.id=c.job_id""")
        month = at.strftime("%Y-%m")
        total = math.fsum(row["cost"] for row in rows
                          if local_datetime(row["stamp"]).strftime("%Y-%m") == month)
        return {"month": month, "committed_cost": total, "budget": MONTHLY_BUDGET}

    def reserve(self, job_id, agent, model, amount):
        if not math.isfinite(amount) or amount < 0:
            raise CouncilError("Invalid reservation")
        with self.transaction() as db:
            job = self.job(job_id, db)
            if job["cancel"] or job["state"] not in ("running", "queued", "conversation"):
                raise CouncilError("Task is not executable")
            if job["state"] == "running" and (not job["lease"] or job["lease"] <= time.time()):
                raise CouncilError("Job lease lost or cancelled")
            if job["committed_cost"] + amount > job["budget"]:
                raise CouncilError("Task budget exhausted; progress preserved")
            at = local_now()
            usage = self.monthly_usage(db, at=at)
            if usage["committed_cost"] + amount > usage["budget"]:
                raise CouncilError("Monthly Council budget exhausted; progress preserved")
            call_id = uid()
            db.execute("INSERT INTO calls VALUES(?,?,?,?,?,?,?,?)",
                       (call_id, job_id, agent, model, amount, None, "reserved",
                        json.dumps({"at": at.astimezone(timezone.utc).isoformat()})))
            return call_id

    def settle(self, call_id, actual=None, details=None):
        if actual is not None and (not math.isfinite(actual) or actual < 0):
            raise CouncilError("Invalid billed cost")
        with self.transaction() as db:
            row = db.execute("SELECT state,details FROM calls WHERE id=?", (call_id,)).fetchone()
            if not row or row["state"] == "settled":
                raise CouncilError("Call not found or already settled")
            previous = json.loads(row["details"])
            recorded = {**previous, **(details or {}), "at": previous.get("at")}
            db.execute("UPDATE calls SET actual=?,state=?,details=? WHERE id=?",
                       (actual, "settled" if actual is not None else "uncertain", json.dumps(recorded), call_id))

    def resolve_blocker(self, blocker_id, note):
        if not isinstance(note, str) or not note.strip():
            raise CouncilError("Resolution note required")
        with self.transaction() as db:
            record = self.get("blocker", blocker_id, db)
            if not record:
                raise CouncilError("Blocker not found")
            if record.get("status") != "open":
                raise CouncilError("Blocker already resolved")
            record.update(status="resolved", resolution=note, resolved_at=now())
            self.event(db, "blocker_resolved", blocker_id, {"note": note})
            return self.put("blocker", record, db)


def valid_evidence(result):
    if not isinstance(result, dict) or not result.get("artifact_hash") or result.get("simulated"):
        return False
    reports = result.get("reports", {})
    if not isinstance(reports, dict) or result.get("mode", "standard") not in ("standard", "council"):
        return False
    roles = ("tests", "verification", "qa", "judge")
    if result.get("mode") == "council":
        roles += ("operations", "global_judge")
    return all(isinstance(reports.get(role), dict) and reports[role].get("passed") is True
               and not reports[role].get("simulated")
               and reports[role].get("artifact_hash") == result["artifact_hash"]
               for role in roles)
