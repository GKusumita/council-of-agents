"""
Background workers for the Council of Agents.
Currently provides an inbox poller so the Manager processes queued messages
without manual prompting.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Dict, Tuple

from agents.manager.manager import Manager

_POLLERS: Dict[str, Tuple[threading.Thread, threading.Event]] = {}
_LOCK = threading.Lock()


def start_manager_poller(base_dir: str, config_dir: str, interval: float = 2.0):
    """Start a single daemon thread that continuously drains Manager inbox messages.

    The poller is idempotent per base_dir so the CLI, dashboard, and any other
    entrypoint can safely call it without creating duplicate loops.
    """
    key = str(Path(base_dir).resolve())
    with _LOCK:
        existing = _POLLERS.get(key)
        if existing and existing[0].is_alive():
            return existing[0]

        stop_event = threading.Event()

        def _loop():
            manager = Manager(base_dir, config_dir)
            while not stop_event.is_set():
                try:
                    manager.check_inbox()
                except Exception:
                    # Best-effort background processing: do not crash the app.
                    pass
                stop_event.wait(interval)

        thread = threading.Thread(target=_loop, name=f"manager-inbox-poller[{key}]", daemon=True)
        _POLLERS[key] = (thread, stop_event)
        thread.start()
        return thread


def stop_manager_poller(base_dir: str):
    """Stop the manager poller for a given base dir, if running."""
    key = str(Path(base_dir).resolve())
    with _LOCK:
        entry = _POLLERS.pop(key, None)
        if not entry:
            return False
        _, stop_event = entry
        stop_event.set()
        return True
