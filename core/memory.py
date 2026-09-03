"""
Council of Agents — Memory Module
Persistent conversation memory for the Chief of Agent.

Stores exchanges as JSONL (one JSON object per line) in:
    <base_dir>/memory/YYYY-MM-DD.jsonl

Each entry:
    {"ts": "ISO-8601", "role": "user"|"assistant",
     "message": "...", "intent": "..."|"chat",
     "summary": "one-line summary for quick recall"}

Usage:
    from core.memory import AgentMemory
    mem = AgentMemory("/path/to/base_dir")
    history = mem.load_recent(n=10)
    mem.append(role="user", message="...", summary="...")
"""

import json
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock


class AgentMemory:
    """Thread-safe JSONL-backed conversation memory."""

    def __init__(self, base_dir: str, max_entries_per_file: int = 500):
        self.base_dir = Path(base_dir).resolve()
        self.memory_dir = self.base_dir / "memory"
        self.max_entries = max_entries_per_file
        self._lock = Lock()

        # Ensure directory exists
        self.memory_dir.mkdir(parents=True, exist_ok=True)

    # ── FILE HELPERS ────────────────────────────────────────────

    def _today_path(self) -> Path:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        return self.memory_dir / f"{today}.jsonl"

    def _all_files(self):
        """Return sorted list of existing memory files (oldest first)."""
        if not self.memory_dir.exists():
            return []
        return sorted(self.memory_dir.glob("*.jsonl"), key=lambda p: p.name)

    def _rotate_if_needed(self, path: Path):
        """If a file exceeds max_entries, archive it with a suffix."""
        if not path.exists():
            return
        lines = path.read_text(encoding="utf-8").splitlines()
        if len(lines) >= self.max_entries:
            ts = datetime.now(timezone.utc).strftime("%H%M%S")
            archive = path.with_suffix(f".{ts}.jsonl")
            path.rename(archive)

    # ── PUBLIC API ──────────────────────────────────────────────

    def load_recent(self, n: int = 20, days: int = 3) -> list:
        """
        Load the last N entries across the last `days` days.
        Returns a list of dicts, oldest-first.
        """
        now = datetime.now(timezone.utc)
        cutoff = now.timestamp() - (days * 86400)
        entries = []

        for fpath in self._all_files():
            # Filter by date range using filename
            try:
                file_date = datetime.strptime(fpath.stem, "%Y-%m-%d")
                file_date = file_date.replace(tzinfo=timezone.utc)
                if file_date.timestamp() < cutoff:
                    continue
            except ValueError:
                pass  # archiverd file, include it

            try:
                for line in fpath.read_text(encoding="utf-8").splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    entry = json.loads(line)
                    entry_ts = entry.get("ts", "")
                    if entry_ts:
                        try:
                            e_dt = datetime.fromisoformat(entry_ts)
                            if e_dt.timestamp() < cutoff:
                                continue
                        except (ValueError, TypeError):
                            pass
                    entries.append(entry)
            except (OSError, json.JSONDecodeError):
                continue

        # Return last N, oldest-first
        return entries[-n:] if len(entries) > n else entries

    def load_summary(self, days: int = 7) -> list:
        """
        Load only the one-line summaries from the last N days.
        Returns list of strings for compact context injection.
        """
        entries = self.load_recent(n=100, days=days)
        return [
            f"[{e.get('ts', '')[:10]}] {e.get('role', '?')}: {e.get('summary', '')}"
            for e in entries
            if e.get("summary")
        ]

    def append(self, role: str, message: str,
               intent: str = "chat", summary: str = "",
               extra=None):
        """
        Append a single exchange entry.

        Args:
            role: "user" or "assistant"
            message: the full message text
            intent: the parsed intent name or "chat"
            summary: a concise one-liner for context injection
            extra: any extra dict fields to store
        """
        if not summary:
            # auto-summarise long messages
            summary = message[:120].strip()
            if len(message) > 120:
                summary += "..."

        entry = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "role": role,
            "message": message,
            "intent": intent,
            "summary": summary,
        }
        if extra:
            entry.update(extra)

        path = self._today_path()

        with self._lock:
            self._rotate_if_needed(path)
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def format_context(self, n: int = 10) -> str:
        """
        Return a formatted string of recent memory ready for LLM injection.
        """
        entries = self.load_recent(n=n)
        if not entries:
            return ""

        lines = ["--- RECENT MEMORY ---"]
        for e in entries:
            ts = e.get("ts", "")[:16]  # trim to date+hour:min
            role = e.get("role", "?")
            summary = e.get("summary", e.get("message", "")[:80])
            lines.append(f"  [{ts}] {role}: {summary}")
        lines.append("--- END MEMORY ---")
        return "\n".join(lines)

    # ── MAINTENANCE ─────────────────────────────────────────────

    def count_entries(self, days: int = 30) -> int:
        """Count total entries in the last N days."""
        return len(self.load_recent(n=10000, days=days))

    def prune(self, keep_days: int = 90):
        """Delete memory files older than keep_days."""
        cutoff = datetime.now(timezone.utc).timestamp() - (keep_days * 86400)
        for fpath in self.memory_dir.glob("*.jsonl"):
            try:
                file_date = datetime.strptime(fpath.stem, "%Y-%m-%d")
                file_date = file_date.replace(tzinfo=timezone.utc)
                if file_date.timestamp() < cutoff:
                    fpath.unlink()
            except ValueError:
                pass  # skip archived files


# ── Convenience singleton for CoS ──────────────────────────────

_cos_memory = None


def get_cos_memory(base_dir: str) -> AgentMemory:
    """Get or create the CoS memory singleton."""
    global _cos_memory
    if _cos_memory is None or str(_cos_memory.base_dir) != str(Path(base_dir).resolve()):
        _cos_memory = AgentMemory(base_dir)
    return _cos_memory
