"""Workspace-scoped local state and Windows-safe path boundaries."""
import hashlib
import os
import re
from pathlib import Path, PureWindowsPath


class CouncilError(ValueError):
    pass


def identifier(value):
    value = str(value or "")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", value):
        raise CouncilError("Invalid identifier")
    if re.fullmatch(r"(?i:con|prn|aux|nul|com[0-9]|lpt[0-9])", value):
        raise CouncilError("Reserved Windows name")
    return value


def contained(root, relative):
    root = Path(root).resolve()
    raw = str(relative).replace("\\", "/")
    if not raw or PureWindowsPath(raw).drive or raw.startswith("/"):
        raise CouncilError("Relative path required")
    for part in raw.split("/"):
        if part in ("", ".", "..") or part.endswith((".", " ")) or re.search(r'[<>:"|?*\x00-\x1f]', part):
            raise CouncilError("Unsafe path component")
        if re.fullmatch(r"(?i:con|prn|aux|nul|com[0-9]|lpt[0-9])", part.split(".")[0]):
            raise CouncilError("Reserved Windows name")
    path = (root / raw).resolve()
    if path == root or not path.is_relative_to(root):
        raise CouncilError("Path escapes its allowed root")
    return path


class RuntimePaths:
    def __init__(self, source):
        self.source = Path(source).resolve()
        key = hashlib.sha256(os.path.normcase(str(self.source)).encode()).hexdigest()[:16]
        parent = Path(os.environ.get("COUNCIL_STATE_ROOT") or
                      Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local/share")) / "CouncilOfAgents")
        self.root = parent / key
        self.database = self.root / "council.sqlite3"
        self.artifacts = self.root / "artifacts"
        self.executions = self.root / "executions"
        self.logs = self.root / "logs"
        self.backups = self.root / "backups"

    def create(self):
        for path in (self.root, self.artifacts, self.executions, self.logs, self.backups):
            path.mkdir(parents=True, exist_ok=True)
