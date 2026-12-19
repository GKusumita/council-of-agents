"""Acceptance tests installed by the controller, never editable through agent tools."""
from pathlib import Path

BASE_TEST = '''
import json
from pathlib import Path
import tempfile
import unittest
from core.kanban import KanbanBoard

class ArchiveAcceptance(unittest.TestCase):
    def test_repeated_archives_preserve_tasks(self):
        with tempfile.TemporaryDirectory() as temp:
            board = KanbanBoard(temp)
            a = board.add_task("first", column="done")
            board.clear_done()
            b = board.add_task("second", column="done")
            board.clear_done()
            saved = []
            for path in (Path(temp)/"archive").glob("*.json"):
                saved.extend(json.loads(path.read_text()))
            self.assertEqual({a["id"], b["id"]}, {t["id"] for t in saved})
            self.assertEqual([], board.get_column("done"))
'''
REVISION_TEST = '''
    def test_empty_archive_leaves_existing_files_unchanged(self):
        with tempfile.TemporaryDirectory() as temp:
            board = KanbanBoard(temp)
            board.add_task("keep", column="done")
            board.clear_done()
            before = {p.name:p.read_bytes() for p in (Path(temp)/"archive").glob("*.json")}
            board.clear_done()
            after = {p.name:p.read_bytes() for p in (Path(temp)/"archive").glob("*.json")}
            self.assertEqual(before, after)
'''

def install_acceptance(candidate, revision=False):
    tests = Path(candidate)/"tests"
    tests.mkdir(exist_ok=True)
    (tests/"test_acceptance_archive.py").write_text(BASE_TEST + (REVISION_TEST if revision else ""), encoding="utf-8")
