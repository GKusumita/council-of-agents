"""Idempotent, offline legacy import with retained originals and verified backup."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import sqlite3
import uuid
import zipfile
import yaml
from core.state import State, now, ClosingConnection
from core.runtime_paths import identifier, contained, CouncilError
from core.ownership import RuntimeOwner
from core.execution import snapshot

SECRET = re.compile(r"(?:sk-[A-Za-z0-9_-]{16,}|-----BEGIN .*PRIVATE KEY|(?:api_key|access_token|client_secret)\s*[:=]\s*[\"']?[A-Za-z0-9_-]{16,})", re.I)

def stable(kind, name):
    return uuid.uuid5(uuid.NAMESPACE_URL, "council:" + kind + ":" + name).hex

def migrate(source):
    state = State(source)
    owner = RuntimeOwner(state.paths.root).acquire()
    try:
        with state.connect() as db:
            existing = db.execute("SELECT value FROM meta WHERE key='legacy_import'").fetchone()
        if existing:
            report = json.loads(existing[0])
            return finalize(state, report)
        report = {"at": now(), "imported": {}, "unresolved": [], "excluded": [], "files": {}}
        root = state.paths.source
        candidates = list((root/"projects/master").glob("*/project-overview.yaml"))
        candidates += list((root/"projects/master").glob("kanban.json"))
        candidates += list((root/"projects/master").glob("*/memory/**/*.json"))
        candidates += list((root/"mailboxes").glob("*/*/*.json"))
        candidates += list((root/"memory").glob("*.jsonl"))
        candidates += [p for p in (root/"logs/message-log.json", root/"logs/message_log.json") if p.exists()]
        files = {}
        for p in candidates:
            rel = p.relative_to(root).as_posix()
            contained(root, rel)
            text = p.read_text(encoding="utf-8-sig")
            if SECRET.search(text):
                report["excluded"].append(rel)
                continue
            files[rel] = text
            report["files"][rel] = hashlib.sha256(p.read_bytes()).hexdigest()
        backup = state.paths.backups/("legacy-"+stable("backup", report["at"])+".zip")
        with zipfile.ZipFile(backup, "x", zipfile.ZIP_DEFLATED) as archive:
            for rel, text in files.items():
                archive.writestr(rel, (root/rel).read_bytes())
            archive.writestr("manifest.json", json.dumps(report["files"], indent=2))
        with zipfile.ZipFile(backup) as archive:
            if archive.testzip() is not None:
                raise CouncilError("Legacy backup verification failed")
            for rel, digest in report["files"].items():
                if hashlib.sha256(archive.read(rel)).hexdigest() != digest:
                    raise CouncilError("Legacy backup hash mismatch")
        report["backup"] = str(backup)
        with state.transaction() as db:
            names = {}
            for rel, text in files.items():
                if not rel.endswith("project-overview.yaml"):
                    continue
                p = yaml.safe_load(text)
                try:
                    name = identifier(p["name"])
                except (KeyError, TypeError, CouncilError):
                    report["unresolved"].append({"file": rel, "reason":"Invalid project identity"})
                    continue
                p["id"] = stable("project", name)
                p["legacy_phase"] = p.get("phase")
                # Legacy completion claims are not modern execution evidence.
                p.update(phase="created", status="imported", provenance=rel)
                names[name] = p["id"]
                for kind, key in (("decision","decisions"), ("lesson","lessons_learned")):
                    for index, note in enumerate(p.get(key, [])):
                        state.put(kind, dict(note, id=stable(kind, rel+str(index)), project_id=p["id"],
                                  accepted=False, provenance=rel), db)
                state.put("project", p, db)
            def project_id(record, rel):
                name = record.get("project") or record.get("project_name")
                if not name and rel.startswith("projects/master/"):
                    pieces = rel.split("/")
                    name = pieces[2] if len(pieces)>3 else None
                if name and name not in names:
                    report["unresolved"].append({"file":rel, "reason":"Unresolved project reference", "name":name})
                return names.get(name)
            for rel, text in files.items():
                if rel.endswith("project-overview.yaml"):
                    continue
                try:
                    values = [json.loads(line) for line in text.splitlines() if line.strip()] if rel.endswith(".jsonl") else json.loads(text)
                except (ValueError, TypeError):
                    report["unresolved"].append({"file":rel, "reason":"Malformed record"})
                    continue
                if rel.endswith("/kanban.json"):
                    for column, tasks in values.get("columns", {}).items():
                        if column not in ("to-do", "in-progress", "review", "done"):
                            report["unresolved"].append({"file":rel, "reason":"Unknown task column"})
                            continue
                        for task in tasks:
                            task.update(id=task.get("id") or stable("task", json.dumps(task, sort_keys=True)),
                                        project_id=project_id(task, rel), legacy_project=task.get("project"),
                                        column=column, provenance=rel)
                            if task.get("priority") not in ("low","medium","high","critical"):
                                task["priority"]="medium"
                            state.put("task", task, db)
                elif rel.startswith("mailboxes/") or rel.startswith("logs/"):
                    for m in values if isinstance(values, list) else [values]:
                        if not isinstance(m, dict) or not all(k in m for k in ("id","from","to","type","timestamp","content")):
                            report["unresolved"].append({"file":rel, "reason":"Incomplete message"})
                            continue
                        m.update(project_id=project_id(m.get("content", {}), rel), processed=True,
                                 founder_read="/read/" in rel, provenance=rel, legacy_delivery="not-replayed")
                        old = state.get("message", m["id"], db)
                        if old:
                            m["founder_read"] = old.get("founder_read",False) or m["founder_read"]
                        state.put("message", m, db)
                        if m.get("requires_action") or m["type"] in ("blocker","escalation","rejection"):
                            state.put("blocker", dict(id=m["id"], project_id=m["project_id"], status="open",
                                message="Legacy action requires review; not automatically replayed",
                                message_id=m["id"], created_at=now(), provenance=rel), db)
                elif rel.startswith("memory/"):
                    for index, m in enumerate(values):
                        if isinstance(m, dict) and m.get("ts"):
                            m.update(id=stable("memory",rel+str(index)), project_id=project_id(m,rel),
                                     provenance=rel, accepted=False)
                            state.put("memory", m, db)
                else:
                    state.put("legacy_artifact", dict(id=stable("artifact",rel), project_id=project_id({},rel),
                              provenance=rel, data=values), db)
            for rel, digest in report["files"].items():
                if hashlib.sha256((root/rel).read_bytes()).hexdigest() != digest:
                    raise CouncilError("Legacy state changed during import; stop old writers and retry")
            report["imported"] = {r[0]:r[1] for r in db.execute("SELECT kind,COUNT(*) FROM records GROUP BY kind")}
            db.execute("INSERT INTO meta VALUES('legacy_import',?)", (json.dumps(report),))
        return finalize(state, report)
    finally:
        owner.close()


def finalize(state, report):
        root = state.paths.source
        for p in state.items("project"):
            name, project = p["name"], p["id"]
            original = contained(root/"workspace", name)
            target = contained(state.paths.executions, project)
            if original.exists() and not target.exists():
                snapshot(original, target)
            target.mkdir(exist_ok=True)
            contained(state.paths.artifacts, project).mkdir(exist_ok=True)
        with state.connect() as db:
            if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise CouncilError("Database integrity check failed")
            backup_db = state.paths.backups/"post-migration.sqlite3"
            with sqlite3.connect(backup_db, factory=ClosingConnection) as destination:
                db.backup(destination)
        report["restore_verified"] = verify_restore(backup_db)
        (state.paths.root/"migration-report.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
        with state.transaction() as db:
            db.execute("UPDATE meta SET value=? WHERE key='legacy_import'", (json.dumps(report),))
        return report

def verify_restore(backup):
    import tempfile
    with tempfile.TemporaryDirectory(prefix="council-restore-") as temp:
        restored = Path(temp)/"restored.sqlite3"
        shutil.copy2(backup, restored)
        if hashlib.sha256(restored.read_bytes()).digest() != hashlib.sha256(Path(backup).read_bytes()).digest():
            raise CouncilError("Restored database checksum mismatch")
        with sqlite3.connect(restored, factory=ClosingConnection) as db:
            if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or db.execute("PRAGMA foreign_key_check").fetchall():
                raise CouncilError("Backup restore verification failed")
    return True
