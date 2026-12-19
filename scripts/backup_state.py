"""Create a consistent SQLite export; verify restoration before publishing it."""
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
from datetime import datetime, timezone
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.state import State, ClosingConnection
from core.migration import verify_restore

def backup():
    state = State(ROOT)
    target = ROOT/"runtime/backups"/datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    target.mkdir(parents=True)
    path = target/"council.sqlite3"
    with state.connect() as source, sqlite3.connect(path, factory=ClosingConnection) as destination:
        source.backup(destination)
    verify_restore(path)
    result = {"database":str(path), "sha256":hashlib.sha256(path.read_bytes()).hexdigest(),
              "restore_verified":True, "artifact_storage":str(state.paths.executions),
              "scope":"Database export; execution copies and artifacts remain in local state and must be backed up separately."}
    (target/"manifest.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))

if __name__ == "__main__":
    backup()
